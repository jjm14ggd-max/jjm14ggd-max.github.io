---
title: "온프레미스 DBA가 AWS Aurora·RDS 넘어와서 처음 겪는 장애 패턴 7가지 (Blue/Green · Parameter Group · Replica Lag)"
date: 2026-12-11
series: "연구노트 06 · AWS Aurora/RDS"
tags: [AWS, Aurora, RDS, 장애대응, Replica Lag, Parameter Group]
summary: "관리형 DB의 장애는 엔진이 아니라 그 위의 자동화에서 난다. Parameter Group의 '적용 대기', Blue/Green 전환의 함정, 리더 엔드포인트와 복제 지연 단위(ms vs 초), RDS Proxy pinning, 스토리지 크레딧까지 — 온프레미스 DBA가 Aurora·RDS에서 처음 밟는 7가지 패턴과 진단 순서, 그리고 사전 점검 체크리스트."
cards: [assets/2026-12-11-aurora-rds/01.png, assets/2026-12-11-aurora-rds/02.png, assets/2026-12-11-aurora-rds/03.png, assets/2026-12-11-aurora-rds/04.png, assets/2026-12-11-aurora-rds/05.png]
source: 2026-12-11_aurora-rds-장애대응-게시본.md
---

> **연구노트 06 · Amazon Aurora / RDS 운영**
> 환경: Aurora MySQL 3.08, Aurora PostgreSQL 15.5, RDS for MySQL 8.0.40 — db.r6g.xlarge, 1,200만 건 테이블
> 읽은 것: RDS 파라미터 그룹 문서, Aurora CloudWatch 지표 문서, Blue/Green 전환 가드레일 문서, Aurora Global Database RPO 문서, RDS Proxy pinning 문서
> 결론부터: 클라우드 DB의 장애는 **엔진이 아니라 그 위의 자동화**에서 난다. 같은 증상인데 원인이 다른 경우가 대부분이었다.

---

## 1. 첫 3개월에 밟은 것들

온프레미스 Oracle만 보던 시절에는 장애 대응의 출발점이 늘 같았다. 서버에 붙어서 alert log를 열고, `top`과 `iostat`을 보고, 세션을 본다. 서버 한 대 안에 DB·스토리지·OS가 다 있었으니 "어디가 아픈지"를 물리적으로 좇을 수 있었다.

관리형 DB로 넘어오면 그 좌표계가 세 군데에서 어긋난다.

1. **내가 실행자가 아니다.** 파라미터 하나, 인스턴스 한 대, 스토리지 한 칸이 전부 콘솔·API·자동화를 거친다. "적용"과 "적용됨" 사이에 상태가 생긴다.
2. **인스턴스와 스토리지가 분리된다.** 컴퓨트는 갈아끼울 수 있고, 스토리지는 따라오지 않는다. 캐시도 함께 리셋된다.
3. **자동화가 침묵한다.** Failover, 백업, 스케일링은 알아서 되지만, 알아서 된 일은 로그를 남기지 않는 경우가 많다. 기본값이 "꺼짐"인 감시 기능도 많다.

첫 3개월 동안 밟은 것들을 시간순으로 적어 두면 이렇다.

| 시점 | 증상 | 내 첫 가설 | 실제 원인 | 패턴 |
|---|---|---|---|---|
| 1주차 | 파라미터 변경 후 4분 중단 | "엔진 버그" | static 파라미터 → 재부팅 대기 | 1 |
| 3주차 | Failover 후 40초간 500 에러 | "Aurora가 느리다" | DNS 캐시 + 커넥션 풀 | 2 |
| 5주차 | 리더 조회가 갑자기 오래된 값 | "복제가 깨졌다" | 리더의 page cache lag | 3 |
| 7주차 | 야간 배치가 2배로 느려짐 | "통계 문제" | gp2 burst 크레딧 소진 | 4 |
| 9주차 | `Too many connections` | "커넥션 누수" | Failover 후 재연결 폭주 | 5 |
| 11주차 | Blue/Green 전환이 3분 멈춤 | "무중단인데?" | 긴 DDL + 쓰기 차단 구간 | 6 |
| 13주차 | 장애인데 볼 지표가 없음 | "모니터링 장애" | 로그 export 기본 꺼짐 | 7 |

이 글은 그 일곱 개를 하나씩, **온프레미스에서는 왜 안 겪었는지**와 **클라우드에서는 왜 다르게 터지는지**로 풀어 쓴 것이다. 마지막에 Global Database의 RPO 감시와 첫 90일 체크리스트를 붙였다.

---

## 2. 패턴 1 — 파라미터 하나에 인스턴스가 재부팅된다

### 2.1 온프레미스의 감각

Oracle에서 `ALTER SYSTEM SET ... SCOPE=BOTH`는 대부분 즉시 먹는다. 안 먹는 파라미터는 `SCOPE=SPFILE`로 두고 재기동 때 반영한다. "즉시냐, 재기동이냐"를 내가 고르고, 재기동 시점도 내가 정한다.

RDS/Aurora에서는 **파라미터마다 static/dynamic이 정해져 있고, 적용 방식이 그에 묶여 있다.**

- **dynamic**: 저장하면 기본이 `immediate`. 재부팅 없이 적용.
- **static**: 저장해도 `pending-reboot`. **직접 재부팅해야** 적용된다.
- 콘솔은 dynamic에 항상 `immediate`, static에 항상 `pending-reboot`를 쓴다. CLI/API로만 dynamic에 `pending-reboot`를 지정해 미룰 수 있다.

여기서 온프레미스 습관이 그대로 사고가 된다. 콘솔에서 값을 바꾸고 "저장됐다"고 끝내면, 인스턴스는 **예전 값으로 계속 돈다.** 콘솔의 파라미터 그룹 상태가 `pending-reboot`로 남는데, 이 상태는 다음 유지보수 윈도에 자동으로 재부팅해 주지 않는다. 문서에 명시돼 있다. **직접 재부팅하기 전까지 영원히 pending이다.**

### 2.2 새 파라미터 그룹을 붙일 때가 더 위험하다

파라미터 그룹을 새로 만들어 인스턴스에 연결하면, 그 안의 **dynamic 파라미터까지 전부 재부팅 후에 적용**된다. 하나를 바꾸려고 그룹을 갈아끼웠는데, 그룹에 들어 있던 다른 값들까지 한꺼번에 달라지는 것이다.

Aurora는 그룹이 두 층이다.

| 그룹 | 담기는 것 | 예 |
|---|---|---|
| DB cluster parameter group | 클러스터 전체 | `binlog_format`, `time_zone`, `character_set_server` |
| DB instance parameter group | 인스턴스별 | `max_connections`, `innodb_buffer_pool_size` |

"파라미터를 바꿨는데 라이터만 바뀌고 리더는 그대로" 같은 상황은 대개 이 두 층을 헷갈린 탓이다. 리더에도 같은 인스턴스 그룹이 붙어 있는지, 클러스터 그룹은 자동으로 전파되는지를 먼저 확인해야 한다.

### 2.3 메모리 비례 파라미터는 건드리지 않는 게 낫다

`innodb_buffer_pool_size`의 기본값은 `{DBInstanceClassMemory*3/4}` 같은 수식이다. 인스턴스 클래스를 바꾸면 자동으로 따라간다. 이걸 고정값으로 박아 두면, 다음 스케일다운에서 메모리 밖으로 넘쳐 인스턴스가 뜨지 않는다.

실제로 봤던 사례: 32GiB 인스턴스에서 `innodb_buffer_pool_size`를 18,000,000,000바이트로 고정하고, 나중에 16GiB로 내렸더니 기동에 실패했다. 온프레미스에서는 서버 메모리를 내릴 일이 없으니 겪을 수 없는 종류의 사고다.

```bash
# 파라미터 그룹에 남은 pending-reboot 확인
aws rds describe-db-instances \
  --query "DBInstances[].{id:DBInstanceIdentifier,pg:DBParameterGroups[0].ParameterApplyStatus}" \
  --output table

# 실제 엔진에 적용된 값과 파라미터 그룹 값이 다를 수 있다
mysql> SELECT @@max_connections, @@innodb_buffer_pool_size,
              @@slow_query_log, @@long_query_time;
```

> 정리: 파라미터 변경은 **"저장 → 적용 → 확인"** 3단계다. 온프레미스의 "저장 = 적용" 감각을 버려야 한다. static 파라미터 목록을 미리 뽑아 두고, 재부팅이 필요한 변경은 유지보수 윈도에 묶는다.

---

## 3. 패턴 2 — Failover는 자동인데 앱은 40초 죽는다

### 3.1 Aurora의 Failover는 정말 빠르다

Aurora에서 라이터가 죽으면 리더 중 하나를 승격한다. 리플리카가 있으면 보통 30초 안쪽, 없으면 새 인스턴스를 만들어야 해서 분 단위로 늘어난다. 승격 우선순위는 인스턴스의 tier로 정한다. **0이 가장 높고 15가 가장 낮다.** 같은 tier면 크기가 큰 쪽이 먼저다.

여기까지는 DB 쪽 이야기다. 문제는 그다음이다.

### 3.2 앱이 죽는 세 가지 이유

**첫째, DNS 캐시.** 클러스터 엔드포인트는 승격 후 새 라이터의 IP로 바뀐다. AWS 문서 기준 DNS 레코드 갱신은 보통 30초 이내다. 그런데 JVM의 `networkaddress.cache.ttl` 기본값은 상황에 따라 길고, 커넥션 풀은 이미 맺은 소켓을 그대로 들고 있다. DB는 살아났는데 앱은 옛 IP로 계속 접속을 시도한다.

**둘째, 인스턴스 엔드포인트 직접 연결.** 클러스터 엔드포인트는 라이터를 따라가지만, 인스턴스 엔드포인트는 그 인스턴스에 고정이다. 편하다고 인스턴스 엔드포인트를 박아 두면 Failover 때 그 주소는 그냥 죽은 주소가 된다.

**셋째, 재연결 폭주.** Failover가 끝나는 순간 모든 커넥션 풀이 동시에 다시 붙는다. 백오프도 지터도 없으면 `max_connections`에 먼저 부딪힌다. DB는 이중으로 아프다.

### 3.3 그래서 무엇을 바꿨나

| 조치 | 이유 |
|---|---|
| 클러스터 / 리더 엔드포인트만 사용 | 인스턴스 엔드포인트는 Failover를 따라가지 않는다 |
| JVM DNS TTL 1~3초 | 엔드포인트 갱신을 빨리 받는다 |
| `connectTimeout` 2초, `socketTimeout` 60초 | 죽은 노드에 오래 매달리지 않는다 |
| TCP keepalive | 끊긴 소켓을 빨리 감지한다 |
| 재연결 지터 + 백오프 | 커넥션 스톰을 분산한다 |
| 읽기 쿼리는 리더 엔드포인트로 분리 | 승격 후에도 읽기 경로가 살아 있다 |

여기에 선택지가 둘 더 있다.

- **RDS Proxy**: 클러스터 메타데이터를 보고 새 라이터로 라우팅한다. DNS 전파를 기다리지 않고, 기존 커넥션을 유지한다. 다만 프록시 자체가 병목이 될 수 있고, 세션 상태에 따라 **pinning**이 걸린다(패턴 5에서 더 다룬다).
- **AWS JDBC Driver / Wrapper**: 클러스터 토폴로지를 직접 캐시해서 DNS를 우회한다. AWS 문서 표현으로 Failover가 오픈소스 드라이버의 수십 초에서 **한 자리 수 초**로 줄어든다.

> 정리: "Aurora Failover는 30초"는 DB 기준이다. 앱까지 포함한 RTO는 드라이버·DNS·풀 설정이 결정한다. 장애 대응 문서에 **DB RTO와 서비스 RTO를 따로** 적어 두는 게 좋다.

---

## 4. 패턴 3 — Replica Lag의 뜻이 다르다

### 4.1 온프레미스의 `Seconds_Behind_Master`

MySQL 복제라면 `SHOW SLAVE STATUS`의 `Seconds_Behind_Master`를 본다. 이 값은 **SQL 스레드가 릴레이 로그를 얼마나 못 따라갔는지**를 초 단위로 보여준다. 값이 0이면 "따라잡았다"는 뜻이고, 크면 "밀렸다"는 뜻이다.

RDS for MySQL Read Replica도 같은 개념이다. MySQL 8.0.23부터는 `SHOW REPLICA STATUS`의 `Seconds_Behind_Source`로 이름이 바뀌었다. 다만 이 값의 한계도 그대로다. **SQL 스레드가 지금 아무것도 안 하고 있으면 0으로 보인다.** 대기 중인 릴레이 로그가 쌓여 있어도 그렇다. `Relay_Log_Space`, `Replica_SQL_Running_State`, `Exec_Master_Log_Pos`를 같이 봐야 하는 이유다.

### 4.2 Aurora에는 그 값이 없다

Aurora 리더는 binlog 복제를 하지 않는다. 스토리지를 공유하고, 각 인스턴스가 **페이지 캐시를 얼마나 못 따라갔는지**를 본다. 그래서 지표도 단위도 다르다.

| 지표 | 대상 | 단위 | 의미 |
|---|---|---|---|
| `AuroraReplicaLag` | 리더 인스턴스별 | **밀리초** | 리더의 page cache가 라이터보다 얼마나 뒤졌나 |
| `AuroraReplicaLagMaximum` | 라이터 | 밀리초 | 클러스터 내 최대 리더 지연 |
| `AuroraReplicaLagMinimum` | 라이터 | 밀리초 | 클러스터 내 최소 리더 지연 |
| `AuroraBinlogReplicaLag` | binlog 복제 클러스터 | 초 | 다른 클러스터/binlog 원본을 따라가는 지연 |
| `AuroraGlobalDBReplicationLag` | 보조 리전 | 밀리초 | 리전 간 복제 지연 |

주의할 점이 몇 가지 있다.

- `AuroraReplicaLag`는 **리더에만** 기록된다. 라이터에서 보려면 `AuroraReplicaLagMaximum`을 봐야 한다.
- 단위가 밀리초라 0에 가까운 값이 정상이다. 온프레미스 감각으로 "30초"를 임계값에 넣으면 사실상 알람이 안 걸린다.
- Aurora는 지연이 크게 벌어지면 **리더를 재시작**시키는 동작이 있다. 지연이 곧 장애로 이어질 수 있다는 뜻이다.
- RDS **Multi-AZ (인스턴스)** 의 standby는 읽기 복제본이 아니다. 동기 복제라 lag 개념이 없고, 접근도 안 된다. "Multi-AZ니까 리더로 읽으면 되겠지"는 함정이다. 읽기 가능한 Multi-AZ는 **Multi-AZ DB 클러스터**다.

### 4.3 지금 값 확인하는 SQL

```sql
-- Aurora MySQL: 인스턴스별 지연(ms)과 마지막 갱신 시각
SELECT server_id,
       CASE WHEN session_id = 'MASTER_SESSION_ID' THEN 'writer' ELSE 'reader' END AS role,
       replica_lag_in_milliseconds AS lag_ms,
       last_update_timestamp
FROM   information_schema.replica_host_status
ORDER  BY replica_lag_in_milliseconds DESC;
```

```sql
-- Aurora PostgreSQL: 같은 정보를 함수로
SELECT server_id,
       CASE WHEN 'MASTER_SESSION_ID' = session_id THEN 'writer' ELSE 'reader' END AS instance_role,
       replica_lag_in_msec AS replica_lag_ms,
       round(extract(epoch FROM (SELECT age(clock_timestamp(), last_update_timestamp))) * 1000) AS last_update_age_ms
FROM   aurora_replica_status()
ORDER  BY replica_lag_in_msec DESC NULLS LAST;
```

```sql
-- RDS for MySQL Read Replica
SHOW REPLICA STATUS\G
-- Seconds_Behind_Source, Relay_Log_Space, Replica_SQL_Running_State,
-- Exec_Source_Log_Pos, Retrieved_Gtid_Set / Executed_Gtid_Set 를 함께 본다
```

> 정리: "복제 지연"이라는 같은 말이 Aurora에서는 **페이지 캐시 지연(ms)**, RDS MySQL 복제에서는 **SQL 스레드 지연(초)** 을 뜻한다. 대시보드에 두 지표를 같은 패널에 올리면 판단을 못 한다.

---

## 5. 패턴 4 — IOPS와 버퍼 캐시가 인스턴스 밖에 있다

### 5.1 스토리지가 분리되면 캐시도 분리된다

Aurora는 스토리지가 클러스터 공용이고, 인스턴스는 컴퓨트만 담당한다. 이 구조가 주는 이점이 있다. **Failover로 리더가 승격될 때, 그 리더는 이미 데워진 페이지 캐시를 들고 있다.** 콜드 스타트가 아니다. 온프레미스에서 DB를 재기동하면 버퍼 캐시가 비어 한동안 느린 것과 정반대다.

반대로, 인스턴스를 재부팅하거나 새 인스턴스로 교체하면 그 인스턴스의 캐시는 비어 있다. "같은 클러스터인데 왜 이 리더만 느리지"의 답이 여기 있는 경우가 많다.

RDS PostgreSQL이라면 재기동 후 `pg_prewarm`으로 주요 테이블을 미리 읽게 할 수 있다. Aurora PostgreSQL은 공유 스토리지라 승격 시 캐시가 이미 있는 쪽이 낫다. 오히려 **읽기 부하를 리더 한 대에 몰아넣는 것**이 캐시 미스의 주원인이다.

### 5.2 gp2의 burst 크레딧은 조용히 고갈된다

RDS의 범용 SSD는 두 세대가 있다.

| 항목 | gp2 | gp3 |
|---|---|---|
| 기준 성능 | 용량에 비례 (3 IOPS/GB) | 용량과 무관하게 3,000 IOPS / 125MB/s |
| 버스트 | 크레딧이 남을 때 최대 3,000 (RDS는 400GiB 이상에서 스트라이프로 12,000) | 없음 (기준 성능 고정) |
| 추가 프로비저닝 | 불가 | IOPS·처리량 따로 증설 |
| 관련 지표 | `BurstBalance` | 해당 없음 |

gp2는 작은 볼륨에서 burst로 버티다가, 크레딧이 바닥나면 **기준 성능(3 IOPS/GB)으로 곤두박질친다.** 야간 배치가 평소 20분이던 것이 45분이 되고, 다음 날 아침에는 다시 정상으로 돌아온다. 지표를 안 보면 "그날만 그랬다"로 넘어가기 딱 좋다.

`BurstBalance`가 0으로 내려가는지, `ReadIOPS`/`WriteIOPS`가 기준선에 붙어 있는지를 같이 봐야 한다. gp3로 옮기면 버스트 개념 자체가 없어져 이 문제는 사라진다. 대신 기준선을 넘는 IOPS가 필요하면 **프로비저닝을 따로 해야** 한다. 용량이 400GiB를 넘으면 RDS가 4개 볼륨으로 스트라이프해서 기준선이 12,000 IOPS / 500MB/s로 올라가고, 그 위로 최대 64,000까지 증설할 수 있다.

### 5.3 스토리지 자동 확장의 함정

RDS의 스토리지 자동 확장은 `MaxAllocatedStorage`를 설정해야 동작한다. 상한을 안 정해 두면 확장은 되지만 비용도 같이 늘고, 상한에 닿으면 **storage-full 상태로 인스턴스가 멈춘다.** 온프레미스에서 파일시스템이 차면 DB가 멈추는 것과 같지만, 클라우드에서는 "자동 확장이 있으니 괜찮다"는 착각이 먼저 온다.

Aurora는 스토리지가 자동으로 늘어나 상한 관리가 필요 없다. 대신 I/O 비용 모델이 다르다. 표준 모드는 I/O 요청마다 과금되고, I/O-Optimized는 I/O 요금이 없는 대신 인스턴스 시간당 요금이 높다. **I/O 비중이 큰 워크로드**에서만 후자가 유리하다. 이건 장애가 아니라 비용 사고인데, 청구서를 보고 나서야 아는 경우가 많다.

> 정리: 클라우드에서 성능 문제를 볼 때는 **컴퓨트(인스턴스) / 스토리지(볼륨) / 캐시(인스턴스 메모리)** 를 분리해서 본다. 온프레미스처럼 "디스크가 느리다" 한 줄로 뭉뚱그리면 원인을 못 찾는다.

---

## 6. 패턴 5 — 커넥션이 먼저 고갈된다

### 6.1 `max_connections`는 공식이다

Aurora MySQL의 기본값은 인스턴스 메모리로 계산된다.

```
GREATEST(
  {log2(DBInstanceClassMemory / 805306368) * 45},
  {log2(DBInstanceClassMemory / 8187281408) * 1000}
)
```

db.r6g.xlarge(32GiB)면 2,000, db.r6g.large(16GiB)면 1,000이다. T 계열은 개발·테스트용이라 45~135 수준으로 매우 낮다. **인스턴스를 내리면 커넥션 상한도 같이 내려간다.** 스케일다운을 계획할 때 이걸 빼먹으면, 장애가 아니라 정상 배포에서 `Too many connections`가 터진다.

Aurora MySQL의 상한은 버전에 따라 16,000(8.4.10 미만) 또는 50,000(8.4.10 이상)이다. 상한을 올리기보다 **인스턴스를 키우거나 풀을 줄이는 쪽**이 문서 권장이다. 커넥션은 유휴 상태에서도 메모리와 CPU를 먹는다.

### 6.2 커넥션 스톰은 장애를 두 배로 만든다

Failover나 재부팅 직후, 모든 애플리케이션 인스턴스의 풀이 동시에 연결을 시도한다. 풀 크기가 50인 앱이 40대면 2,000 커넥션이 한꺼번에 온다. 여기에 재시도까지 겹치면 상한을 넘고, 넘긴 커넥션은 에러를 받고 다시 재시도한다.

대응은 세 가지다.

1. **풀 크기 × 앱 인스턴스 수 ≤ max_connections × 0.8** 을 배포 전에 계산한다.
2. 재연결에 **지터(0~3초)** 와 지수 백오프를 넣는다.
3. RDS Proxy로 커넥션을 다중화한다. 단, pinning을 이해해야 한다.

### 6.3 RDS Proxy의 pinning

프록시는 트랜잭션 단위로 커넥션을 재사용(multiplexing)한다. 그런데 세션 상태가 바뀌면 그 세션을 특정 DB 커넥션에 **고정(pinning)** 해 버린다. 고정된 커넥션은 세션이 끝날 때까지 다른 클라이언트가 못 쓴다. 앱 대부분이 pinning되면 프록시를 두는 의미가 사라진다.

pinning을 부르는 것들(엔진별로 다르지만 공통적인 것):

- 세션 변수 변경 (`SET`, PostgreSQL은 `set_config`)
- prepared statement (프로토콜 레벨 포함)
- 임시 테이블, 커서
- `LOCK TABLE`, `GET_LOCK`, advisory lock
- **16KB를 넘는 SQL 텍스트**

```sql
-- pinning 비율 확인 (CloudWatch)
-- DatabaseConnectionsCurrentlySessionPinned / DatabaseConnections
```

줄이는 방법은 애플리케이션 쪽에 있다. 초기화 `SET`은 프록시의 initialization query로 옮기고, 트랜잭션 안에서는 `SET LOCAL`을 쓴다. PostgreSQL에서 `SET`은 무조건 pinning이고, `SET LOCAL`은 트랜잭션 블록 안에서만 예외다.

> 정리: 커넥션 문제는 DB에서 시작되지 않는다. **풀 설정, 재시도 정책, 프록시 pinning**이 원인인 경우가 더 많다. `Threads_connected`만 보지 말고 `Aborted_connects`, `ConnectionAttempts`, `DatabaseConnectionsCurrentlySessionPinned`를 같이 본다.

---

## 7. 패턴 6 — Blue/Green은 "무중단"이 아니라 "짧은 중단"이다

### 7.1 구조

Blue/Green 배포는 운영 환경(blue)을 복제한 스테이징(green)을 만든다. Green에서 엔진 버전을 올리거나 파라미터를 바꾸고, 검증한 뒤 **switchover**로 green을 새 운영으로 바꾼다. 애플리케이션은 엔드포인트를 그대로 쓰기 때문에 설정을 바꿀 필요가 없다.

Aurora는 MySQL·PostgreSQL 모두 지원하고, Aurora Global Database도 지원한다. 전환 시 primary와 모든 보조 리전이 함께 넘어간다.

### 7.2 전환 순간에 실제로 일어나는 일

문서에 적힌 순서를 그대로 옮기면 이렇다.

1. 가드레일 검사 (복제 상태, 복제 지연, green에 활성 쓰기 없음, blue에 긴 쓰기·DDL 없음)
2. **양쪽 환경 모두 새 쓰기 차단**
3. **양쪽 인스턴스의 커넥션을 끊고 새 연결도 막음**
4. green 복제가 따라잡을 때까지 대기
5. 이름·엔드포인트를 교체하고 연결·쓰기 허용

즉 **"무중단"이 아니라 "짧은 중단"** 이다. 보통 1분 이내지만, 워크로드에 따라 더 길어질 수 있다. 긴 트랜잭션과 긴 DDL이 있으면 그만큼 늘어난다. 전환 전에 커넥션 수를 줄이는 것도 권장 사항이다.

전환 타임아웃은 30초~3,600초, 기본 300초다. 타임아웃 안에 끝나지 않으면 **양쪽 환경에 아무 변경도 없이 롤백**된다. 이건 안전장치이지, "전환 후 되돌리기" 버튼이 아니다.

### 7.3 Blue/Green이 조용히 깨지는 조건

| 엔진 | 조건 | 결과 |
|---|---|---|
| RDS PostgreSQL | blue에 DDL/DCL 수행 | `Replication degraded`, 전환 불가 |
| RDS PostgreSQL | PK 없는 테이블에 UPDATE/DELETE | 복제 불가 (REPLICA IDENTITY FULL 필요) |
| RDS PostgreSQL | unlogged 테이블, large object 생성·수정 | green에 반영 안 됨 |
| RDS MySQL | blue가 외부 binlog replica | 전환 가드레일에 막힘 |
| 공통 | 긴 트랜잭션·긴 DDL | 전환 시간 증가 |

PostgreSQL의 논리 복제는 **apply가 단일 스레드**다. 쓰기가 많은 시스템에서는 green이 못 따라가 지연이 쌓인다. 그래서 "green을 만들었다"가 끝이 아니라, **전환 전에 replication lag가 0에 가까운지**를 확인해야 한다. Aurora MySQL은 `AuroraBinlogReplicaLag`, Aurora PostgreSQL은 `OldestReplicationSlotLag`를 본다.

또 하나. 전환 후에도 이전 blue 환경은 남는다. 하지만 그 사이 양쪽에 쓰기가 생기면 데이터가 갈라진다. 이전 환경은 **읽기 전용 스냅샷**으로만 다루고, 되돌리기가 필요하면 새 Blue/Green을 만드는 쪽으로 생각해야 한다.

> 정리: Blue/Green은 "버전 업그레이드를 안전하게 하는 도구"이지 "중단 없는 배포 도구"가 아니다. 전환 창에 **쓰기 차단 + 커넥션 끊김**이 있다는 전제로 애플리케이션 재연결 로직과 공지 계획을 세워야 한다.

---

## 8. 패턴 7 — 장애 순간에 볼 것이 없다

### 8.1 기본값은 "꺼짐"이다

온프레미스에서는 alert log, AWR/ASH, OS 로그가 상시 남는다. 클라우드에서는 대부분 **켜야** 남는다.

| 기능 | 기본 | 보존 | 켜는 방법 |
|---|---|---|---|
| CloudWatch 기본 지표 | 켜짐 | 1분 해상도 | 기본 |
| Enhanced Monitoring | 인스턴스별 선택 (비운영은 꺼짐) | CloudWatch Logs 보존 설정 따름 | 인스턴스 수정 → 모니터링 |
| Performance Insights / Database Insights | 선택 | 상세 7일 무료, 최대 24개월 | 인스턴스 수정 |
| error log export | **꺼짐** | CloudWatch Logs | 로그 내보내기 설정 |
| slow query log | **꺼짐** (`slow_query_log=0`) | CloudWatch Logs | 파라미터 + export |
| audit log | **꺼짐** | CloudWatch Logs | 옵션 그룹 / `pgaudit` |

월요일 아침에 금요일 장애를 조사하려는데 Performance Insights의 7일 보존이 지나 있었다면, 그때부터는 `pg_stat_statements`나 CloudWatch 지표의 누적값으로 역추적해야 한다. **상세 데이터는 짧고, 누적 통계는 길다**는 걸 미리 알고 있어야 한다.

### 8.2 `pg_stat_statements`를 켜는 순간 패턴 1을 만난다

PostgreSQL에서 `pg_stat_statements`를 쓰려면 `shared_preload_libraries`에 넣어야 한다. 이건 **static 파라미터**다. 즉 재부팅이 필요하다. "지금 장애가 났으니 쿼리 통계부터 켜자"는 선택이 즉시 안 된다.

그래서 운영 표준으로 미리 넣어 두는 게 맞다. MySQL이라면 `performance_schema`가 기본 켜져 있으니 `events_statements_summary_by_digest`를 쓰면 된다.

### 8.3 장애 때 보는 순서

```sql
-- MySQL: 지금 오래 도는 쿼리
SELECT id, user, host, db, command, time, state,
       LEFT(info, 200) AS sql_head
FROM   information_schema.processlist
WHERE  command <> 'Sleep'
ORDER  BY time DESC
LIMIT  20;

-- MySQL: 락 대기
SELECT * FROM sys.innodb_lock_waits\G
```

```sql
-- PostgreSQL: 오래 도는 쿼리와 그 쿼리를 막고 있는 세션
SELECT pid, usename, state,
       now() - query_start AS running,
       wait_event_type, wait_event,
       LEFT(query, 200) AS sql_head
FROM   pg_stat_activity
WHERE  state <> 'idle'
AND    now() - query_start > interval '30 seconds'
ORDER  BY running DESC;

SELECT pid, pg_blocking_pids(pid) AS blockers
FROM   pg_stat_activity
WHERE  cardinality(pg_blocking_pids(pid)) > 0;
```

```bash
# 최근 24시간 RDS 이벤트 (Failover, 재부팅, 파라미터 변경)
aws rds describe-events \
  --source-type db-instance \
  --duration 1440 \
  --query "Events[].{time:Date,src:SourceIdentifier,msg:Message}" \
  --output table
```

> 정리: 장애 대응의 첫 단계는 **"무엇이 자동으로 일어났는지"** 를 확인하는 것이다. Failover·재부팅·파라미터 변경은 RDS 이벤트에 남는다. 그다음 지표, 그다음 쿼리 순서다.

---

## 9. 부록 — Global DB의 RPO는 설정이 아니라 측정이다

### 9.1 숫자의 의미

Aurora Global Database는 리전 간 비동기 복제다. 문서 기준으로 이렇게 정리된다.

| 시나리오 | RPO | RTO |
|---|---|---|
| 계획된 switchover | **0** (동기화 후 전환) | 최신 버전에서 보통 30초 이내, 일반적으로 1분 이내 |
| 비계획 failover | **수 초** (복제 지연만큼 손실) | 분 단위 |

즉 "RPO 1초"는 보장값이 아니라 **일반적인 값**이다. 실제 손실량은 장애 순간의 복제 지연이 결정한다. 그래서 RPO는 설정이 아니라 **감시 대상**이다.

Aurora PostgreSQL에는 `rds.global_db_rpo` 파라미터가 있다. 설정하면 보조 클러스터의 지연이 목표 RPO를 넘는 동안 **프라이머리의 커밋을 차단**한다. 내구성을 얻는 대신 가용성을 내주는 선택이다. 리전이 둘뿐일 때는 기본값을 유지하라는 권고가 있으니, 켜기 전에 영향도를 계산해야 한다.

### 9.2 감시 SQL과 알람

```sql
-- 보조 리전의 Aurora PostgreSQL: 리전 간 복제 지연(ms)
SELECT now(),
       replica_lag_in_msec
FROM   aurora_replica_status()
WHERE  session_id <> 'MASTER_SESSION_ID';
```

```bash
# 보조 리전에서 AuroraGlobalDBReplicationLag 알람 (예: 1,000ms 초과)
aws cloudwatch put-metric-alarm \
  --alarm-name aurora-gdb-repl-lag-high \
  --namespace AWS/RDS \
  --metric-name AuroraGlobalDBReplicationLag \
  --statistic Average \
  --period 60 \
  --evaluation-periods 3 \
  --threshold 1000 \
  --comparison-operator GreaterThanThreshold \
  --region ap-northeast-2
```

`AuroraGlobalDBReplicationLag`는 **보조 리전에서만** 발행된다. 프라이머리 리전 대시보드만 보면 이 지표는 비어 있다.

> 정리: Global DB를 쓰면 "RPO 1초"를 광고 문구가 아니라 **알람이 걸리는 숫자**로 만들어야 한다. 분기마다 switchover를 실제로 돌려 RTO를 재는 것도 함께 해야 한다. 안 돌려 본 Failover는 Failover가 아니다.

---

## 10. 첫 90일 체크리스트

### 10.1 구성

- [ ] 인스턴스별 static/dynamic 파라미터 목록을 뽑아 두었다
- [ ] `pending-reboot` 상태를 감시하는 알람이 있다
- [ ] `{DBInstanceClassMemory...}` 수식 파라미터를 고정값으로 덮지 않았다
- [ ] 클러스터 / 인스턴스 파라미터 그룹의 역할을 구분해 문서화했다
- [ ] 스토리지 타입(gp2/gp3)과 `MaxAllocatedStorage`를 확인했다
- [ ] Aurora라면 I/O 모델(Standard / I/O-Optimized)의 비용 구조를 이해했다

### 10.2 가용성

- [ ] 애플리케이션은 클러스터·리더 엔드포인트만 쓴다
- [ ] DNS TTL, connect/socket timeout, keepalive가 설정돼 있다
- [ ] 재연결에 지터와 백오프가 있다
- [ ] Failover 우선순위(tier)를 의도대로 배치했다
- [ ] `max_connections` ≥ (풀 크기 × 앱 인스턴스 수) × 1.25
- [ ] RDS Proxy를 쓴다면 pinning 비율을 본다
- [ ] Global DB라면 `AuroraGlobalDBReplicationLag` 알람과 연 1회 switchover 훈련이 있다

### 10.3 관측

- [ ] Enhanced Monitoring 1초 / Performance Insights(또는 Database Insights) 켜짐
- [ ] error log, slow query log export 켜짐
- [ ] `pg_stat_statements`(또는 `performance_schema`) 상시 수집
- [ ] RDS 이벤트를 수집·보관한다
- [ ] 복제 지연 지표를 엔진별 올바른 단위로 본다 (ms vs 초)

### 10.4 배포

- [ ] Blue/Green 전환 창에 쓰기 차단·커넥션 끊김이 있음을 공지한다
- [ ] 전환 전 복제 지연 0 확인, 긴 DDL·트랜잭션 정리
- [ ] PostgreSQL이면 PK 없는 테이블, unlogged 테이블, DDL/DCL 금지 시간대를 정했다
- [ ] 전환 타임아웃(기본 300초)을 워크로드에 맞게 조정했다
- [ ] 전환 후 이전 환경을 읽기 전용으로만 다룬다

---

## 11. 정리 — 클라우드 DB 장애의 공통 뿌리

일곱 패턴을 다시 묶으면 세 줄이 된다.

1. **"적용됨"을 확인하지 않는다.** 파라미터는 저장과 적용이 다르고, 전환은 요청과 완료가 다르다.
2. **DB 밖의 계층을 안 본다.** DNS, 커넥션 풀, 프록시 pinning, 스토리지 크레딧은 DB 지표에 안 나온다.
3. **자동화의 침묵을 모른다.** Failover도, 백업도, 로그도 기본값이 있다.

온프레미스에서 몸에 익은 "서버에 붙어서 본다"는 습관은 여전히 유효하다. 다만 클라우드에서는 **붙기 전에 콘솔과 이벤트를 먼저 보는 순서**가 하나 더 앞에 붙는다.

### 남은 질문 (다음 노트 예고)

- Aurora Serverless v2의 ACU 스케일링이 커넥션과 Failover에 어떤 영향을 주는가. `ServerlessDatabaseCapacity`와 `AuroraReplicaLag`의 상관관계를 재 보고 싶다.
- RDS Proxy와 PgBouncer를 같은 조건에서 비교하면 pinning과 지연이 어떻게 갈리는가.
- Aurora Global Database의 write forwarding을 켜면 보조 리전 쓰기 지연이 RPO 감시에 어떻게 잡히는가.
- Blue/Green 전환을 자동화할 때, 가드레일 실패를 사전에 감지하는 체크 스크립트를 어떻게 만들 것인가.

읽으면서 정리한 것 중 확실한 것만 적었다. 틀린 부분이나 "우리 시스템은 이렇게 다르다"는 사례가 있으면 알려 주세요. 다음 노트에 반영하겠습니다.
