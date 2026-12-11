---
title: "60초짜리 Failover는 어디서 오나 — PostgreSQL 16.2 스트리밍 복제 RTO·유실을 23번 재봤다"
date: 2026-12-11
series: "연구노트 08 · PostgreSQL HA 실측"
tags: [PostgreSQL, HA, 장애대응, RDS, 실습·강의]
summary: "60초짜리 Failover는 어디서 오나. PostgreSQL 16.2 두 노드를 포트만 다르게 띄우고 부하를 흘리며 primary를 SIGQUIT으로 죽이고 standby를 promote하는 실험을 5개 시나리오 23회 반복했다. RTO는 142~562ms(p50 150~245ms)로 대부분 promote가 차지했고, async는 링크 RTT×TPS 규모로 커밋 0~25건이 유실(0.02~0.12%)된 반면 sync는 8회 전부 0건 — 대신 편도 20ms 링크에서 커밋 p50 47ms·TPS 82로 1/9가 됐다. p50이 감추는 promote 5초 꼬리(wal_retrieve_retry_interval)와 재연결·멱등키 함정, 관리형으로 옮겼을 때 달라지는 것까지 정리했다."
source: "2026-12-11_pg-failover-rto-실측.md"
---

# 60초짜리 Failover는 어디서 오나 — PostgreSQL 16.2 스트리밍 복제 RTO·유실을 23번 재봤다

> **연구노트 08 · PostgreSQL 16.2 · 스트리밍 복제 / Failover / RTO·RPO 실측**
> 환경: PostgreSQL 16.2 두 노드(같은 호스트, 포트만 다른 15432 / 15433) · 워커 4 × 트랜잭션당 INSERT 1건 × 12초 부하 · 5개 시나리오 23회 반복
> 읽은 것: PostgreSQL 16 문서(Log-Shipping Standby Servers, `pg_stat_replication`, `pg_ctl promote`, `synchronous_commit` 단계), `postgresql.auto.conf`·`standby.signal` 동작
> 코드·원자료: [github.com/jjm14ggd-max/ha-failover-lab](https://github.com/jjm14ggd-max/ha-failover-lab) — 하네스·Terraform·23회 실행 로그 (MIT)
> 결론부터: **RTO는 promote가 지배한다(112~546ms). async 유실은 링크 RTT × 커밋 레이트 규모(0~25건)이고, sync는 8회 전부 0건 — 대신 커밋 지연이 12.5배가 된다.**

---

## 1. 문서의 RTO와 내 RTO는 다른 숫자다

"Multi-AZ면 60초, 스트리밍 복제 promote면 1초" 같은 문장을 어디서든 읽을 수 있다. 그런데 그 숫자를 우리 서비스에 그대로 쓸 수 있는가? 못 쓴다. 이유는 세 가지다.

1. **"복구"의 정의가 다르다.** `pg_ctl promote`가 끝난 시각은 "DB가 쓰기를 받을 수 있다"일 뿐이다. 앱은 그 사실을 모르고, 커넥션은 이미 끊겼고, 커넥션 풀은 죽은 노드를 가리키고 있다. 서비스가 복구된 시각은 **앱이 다시 커밋을 성공한 시각**이다.
2. **누가 장애를 아는지가 다르다.** 내가 손으로 promote하는 랩과, Patroni/클러스터 매니저가 ttl 지나서 promote하는 운영은 앞단에 "검지"라는 단계가 하나 더 붙는다.
3. **데이터를 얼마나 잃는지는 모드 이름이 아니라 그 순간의 WAL 위치가 결정한다.** `async`라는 단어는 "잃을 수 있다"만 말해 주지 "몇 건"을 말해 주지 않는다.

그래서 랩을 만들었다. 두 노드를 실제로 띄우고, 부하를 흘리면서 primary를 죽이고, standby를 promote하고, 앱이 첫 커밋을 받을 때까지를 쟀다. 23회 돌렸다.

---

## 2. 실험대

```
        ┌──────────────┐   WAL stream    ┌──────────────┐
  load  │  primary     │ ───────────────▶│  standby     │
  4 x   │  :15432      │  async / sync   │  :15433      │
  INSERT│  wal_level=replica              │  hot_standby │
        └──────┬───────┘                 └──────┬───────┘
               │ ① SIGQUIT (crash)              │ ② pg_ctl promote -w
               ▼                                ▼
          죽은 primary                    새 primary (read-write)
               └──────── ③ 앱 재연결 후 첫 커밋 ───────┘
```

굳이 노드를 두 대의 서버로 나누지 않고 **같은 호스트에 포트만 다르게** 띄웠다. 네트워크 변수를 빼고 "복제·승격" 자체의 비용만 보려는 선택이고, 대신 링크 조건은 별도 시나리오로 주입했다(§5의 편도 20ms 릴레이).

| 항목 | 값 |
|---|---|
| 엔진 | PostgreSQL 16.2 (initdb / pg_basebackup / pg_ctl / postgres) |
| 복제 | 물리 스트리밍 복제, replication slot(`standby1`), `wal_keep_size=512MB` |
| 인증 | scram-sha-256 (앱·복제 모두) |
| 테이블 | `lab_orders(id bigserial, worker int, amount numeric, payload text 200B, created_at)` |
| 부하 | psycopg3 워커 4개, autocommit, 트랜잭션당 INSERT 1건, 12초 |
| 크래시 | postmaster에 `SIGQUIT` 직행 (immediate shutdown, 체크포인트 없음) |
| 승격 | `pg_ctl promote -w -t 60` → `pg_is_in_recovery() = false` 5ms 폴링 |

### 크래시를 `pg_ctl -m immediate stop`으로 하지 않은 이유

`pg_ctl -m immediate stop`도 같은 즉시 종료지만, 이 명령은 **종료가 끝날 때까지 기다린다**. 그 대기(~100ms)가 RTO에 섞이면 "크래시 시각"이 흐려진다. 그래서 postmaster에 직접 시그널을 보내고 시각을 찍었다. 이때 primary 로그 마지막 두 줄은 이렇게 남는다.

```
LOG:  received immediate shutdown request
LOG:  database system is shut down
```

(다음에 그 데이터 디렉터리로 다시 기동하면 `database system was not properly shut down; automatic recovery in progress`가 남는다 — 즉 체크포인트 없이 죽었다는 증거다.)

원자료는 `results/2026-12-11/*/logs/primary.log`에 있다.

### 유실은 "커밋 성공 응답 기준"으로 센다

이 부분이 이 랩에서 가장 공들인 곳이다. 각 워커는 `COMMIT`이 성공한 **뒤에** 자기 파일에 `행 id / 워커 / 커밋시각(ns) / 소요(ns)`를 한 줄씩 남긴다(line buffered, 프로세스가 죽어도 OS까지는 내려간다). failover 뒤 새 primary에서 `SELECT id FROM lab_orders`로 실제 id 집합을 받아 **차집합**을 구한다.

```python
committed_ids = {커밋 성공 로그의 id}
present_ids   = {새 primary의 id}
lost          = committed_ids - present_ids      # 앱이 "저장됐다"고 믿은 데이터 중 사라진 것
```

"primary에 몇 건 있었나"를 세는 방식은 쓸 수 없다. primary는 이미 죽었고, 세려고 붙으면 그 자체가 primary를 살리는 일이 된다.

---

## 3. RTO를 세 조각으로 쪼갰다

| 조각 | 시작 → 끝 | 실측 범위 (23회) |
|---|---|---|
| 검지 | 크래시 → 앱이 받은 첫 오류 | 13.7 ~ 349.1ms |
| promote | 크래시 → `pg_is_in_recovery()=false` | 111.9 ~ 545.8ms |
| 재연결 | read-write 확인 → 첫 커밋 성공 | 0.2 ~ 42.6ms |
| **RTO** | **크래시 → 첫 커밋 성공** | **142.1 ~ 561.8ms, p50 150~245ms** (별도 1회 5,165ms — §5) |

이 세 조각을 나눠 놓으면 "RTO 개선"이 어디를 고치는 일인지가 바로 보인다. 예를 들어 커넥션 풀 튜닝(재연결)으로 줄일 수 있는 건 최대 40ms 남짓이다. RTO를 초 단위로 줄이려면 promote 앞단을 손봐야 한다.

---

## 4. 결과: 5개 시나리오 × 23회

| 시나리오 | n | RTO p50 (min~max) ms | 검지 p50 | promote p50 | 재연결 p50 | 유실 커밋 p50 (min~max) | 유실률 | flush gap p50 | 커밋 p50 / p95 ms | TPS p50 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `async-local` (같은 호스트) | 5 | 227.9 (149.8~256.7) | 28.3 | 212.3 | 4.3 | 3 (0~5) | 0.02% | 1.8 KB | 3.75 / 7.37 | 765 |
| `async-wan` (편도 20ms) | 5 | 152.2 (145.1~433.5) | 16.6 | 114.9 | 13.6 | 15 (4~24) | 0.09% | 20.3 KB | 3.64 / 6.99 | 847 |
| `async-wan-drop` (+전송중 WAL 폐기) | 5 | 151.5 (142.1~328.8) | 17.7 | 116.7 | 11.5 | 22 (6~25) | 0.12% | 20.8 KB | 3.56 / 7.67 | 737 |
| `sync-local` | 5 | 245.3 (142.5~428.5) | 14.0 | 213.5 | 1.1 | 0 (0~0) | 0.00% | 1.0 KB | 5.54 / 10.61 | 504 |
| `sync-wan` | 3 | 149.0 (147.8~561.8) | 19.8 | 119.1 | 12.1 | 0 (0~0) | 0.00% | 1.8 KB | **46.98** / 51.72 | **82** |

합계: async 15회에서 커밋 221,212건 중 **171건(0.077%) 유실**, sync 8회에서 66,547건 중 **0건**.

같은 스크립트·같은 데이터·같은 호스트인데도 RTO가 142ms에서 561ms까지 벌어졌다. 표본이 5회(일부 3회)뿐이라 p50과 min~max까지만 말할 수 있고, 소수점 비교는 의미가 없다.

{{diagram:assets/diagrams/08-failover-rto.svg|그림 1. RTO를 검지·promote·재연결로 쪼갠 타임라인과, 5개 시나리오 23회의 분포.}}

---

## 5. promote는 안에서 무엇을 하는가 (그리고 왜 112ms와 213ms로 갈렸나)

`pg_ctl promote`는 standby에 `pg_promote()`를 호출하게 만든다. 서버가 하는 일은 대략 이 순서다.

1. **복구(recovery)를 끝낸다.** 스트리밍으로 받은 WAL을 가능한 데까지 재생하고, 마지막으로 재생한 지점에서 복구를 종료한다. 이때 archive나 `restore_command`가 있으면 남은 WAL을 끌어온다(이 랩에는 없다).
2. **timeline을 올린다.** 새 timeline ID를 만들고 `pg_wal`에 `.history` 파일을 남긴다. 같은 WAL 지점에서 갈라진 두 primary를 나중에 구분하기 위한 장치다.
3. **체크포인트를 찍고 쓰기를 연다.** 여기까지 끝나면 `pg_is_in_recovery()`가 `false`가 되고, 그때부터 INSERT가 된다.

실측 promote 시간은 **112~124ms 군**과 **212~245ms 군**으로 갈렸고, 예외로 313ms·546ms가 있었다. 같은 조건에서 왜 두 갈래인지는 이 실험만으로 특정하지 못했다. 추정컨대 승격 순간 **재생해야 할 WAL 잔량과 그 직전 체크포인트 상태**(`checkpoint_timeout`이 아니라 승격 시 강제로 하는 체크포인트의 dirty page 양)가 갈림을 만든다. 이건 다음에 조건을 고정해 다시 재야 할 지점이다 — **원인을 모르는 숫자를 원인처럼 쓰지 않는다.**

한 가지는 확실하다. **RTO의 대부분은 promote다.** 검지와 재연결을 0으로 만들어도 RTO는 112ms 아래로 내려가지 않는다.

### promote의 5초 꼬리 — p50만 보면 놓치는 것

같은 조건(편도 20ms + 크래시 순간 전송 중 바이트 폐기) 11회 중 1회, promote가 **5,119ms**였다. standby 로그가 이유를 그대로 보여준다.

```
02:32:48.548 [94] FATAL:  could not send data to WAL stream: server closed the connection unexpectedly
02:32:48.548 [53] LOG:  invalid record length at 0/33EC908: expected at least 24, got 0
02:32:48.549 [53] LOG:  received promote request
02:32:48.549 [53] LOG:  waiting for WAL to become available at 0/33EC920
02:32:53.549 [53] LOG:  redo done at 0/33EC8E0 ... elapsed: 20.37 s
02:32:53.556 [53] LOG:  selected new timeline ID: 2
02:32:53.630 [53] LOG:  archive recovery complete
```

promote 요청은 `48.549`에 이미 받았다. 그런데 startup 프로세스는 마지막 레코드가 잘린 지점(`0/33EC908`)에서 다음 WAL(`0/33EC920`)을 기다리기 시작했고, **정확히 5.000초 뒤**에야 복구를 끝냈다. 5.000초는 `wal_retrieve_retry_interval`의 기본값이다.

즉 **WAL 스트림 끝이 잘린 상태에서 promote가 오면 "더 받을 WAL이 없다"를 확인하는 데 그 간격이 붙을 수 있다.** 이건 p50을 150ms로 만들어 놓고도 p99를 5초로 만드는 종류의 비용이다. 장애 조치 SLO를 p99로 잡는다면 반드시 넣어야 하는 항목이고, 조정할 손잡이(`wal_retrieve_retry_interval`)도 명확하다.

물론 이건 **11회 중 1회**다. 재확인 5회에서는 재현되지 않았고, 인과를 확정하려면 이 파라미터를 500ms로 낮춰 같은 조건에서 꼬리가 사라지는지 봐야 한다. 원자료는 `results/2026-12-11/tail-check/`에 그대로 남겼다. **한 번 본 것을 법칙으로 쓰지 않는다.**

---

## 6. 유실은 어디서 생기나 — "모드"가 아니라 "flush 못 한 구간"

async 복제에서 primary는 WAL을 standby로 보내 놓고 응답을 기다리지 않는다. 그래서 크래시 순간에 두 가지가 남는다.

1. primary 안에 아직 **소켓으로 못 넘긴** WAL
2. 소켓을 넘어 standby에 도착했지만 **standby가 디스크에 못 내린(flush 못 한)** WAL

promote는 standby가 **받은** WAL까지만 재생한다. 2번이 유실이 되는 지점이다. 그래서 크래시 직전 `pg_current_wal_lsn`(primary) − `flush_lsn`(standby)을 쟀다.

```sql
-- 크래시 직전, primary에서
SELECT application_name, sync_state,
       pg_wal_lsn_diff(pg_current_wal_lsn(), sent_lsn)  AS sent_gap_bytes,
       pg_wal_lsn_diff(pg_current_wal_lsn(), flush_lsn) AS flush_gap_bytes,
       write_lag, flush_lag, replay_lag
FROM   pg_stat_replication
WHERE  application_name = 'standby1';
```

| 링크 | flush gap p50 | 유실 커밋 (min~max) | 커밋 레이트 |
|---|---:|---:|---:|
| 같은 호스트 (왕복 <1ms) | 0 ~ 3.8 KB | 0 ~ 5 | ≈ 765/s |
| 편도 20ms (왕복 40ms) | 16~26 KB | 4 ~ 25 | ≈ 800/s |

방향은 명확하다. **flush gap이 5~10배 커지면 유실 건수도 그만큼 커진다.** 자릿수는 `RTT × 커밋 레이트`로 어림된다 — 40ms × 800/s ≈ 32건이 상한, 실측 p50 15건. 즉 **RPO를 링크 RTT와 TPS로 미리 어림할 수 있다.** 같은 리전 안(왕복 1ms 이하)이라면 async 유실은 "0~5건" 수준이고, 리전 간(왕복 40ms)이면 "수십 건"이 기본값이 된다.

### "전송 중 바이트를 폐기하는 크래시"를 따로 재본 이유

프로세스만 죽이는 크래시(이 랩의 기본)에서는 **커널 소켓 버퍼에 남은 바이트가 여전히 전달된다**. 기계가 죽거나 링크가 끊기는 크래시는 그 바이트까지 사라진다. 이걸 흉내 내려고 복제 경로에 지연 릴레이를 넣고, 크래시 순간 릴레이를 `SIGKILL`해서 큐에 남은 WAL을 버리는 시나리오(`async-wan-drop`)를 추가했다.

결과: **결론이 바뀌지 않았다**(p50 15건 → 22건, 범위 6~25). 이미 wal sender가 소켓에 다 넘긴 뒤였고, 유실은 standby가 flush하지 못한 구간에서 났기 때문이다. "전송 중 바이트를 버리는 모델"을 넣어도 자릿수는 그대로라는 것 — 이게 오히려 실무적으로 중요하다. **크래시 모델을 정교하게 만드는 것보다 링크 RTT를 줄이는 게 RPO에 직접 듣는다.**

---

## 7. sync의 값: 유실 0건, 대신 커밋 지연 12.5배

`synchronous_commit`은 어디까지 기다릴지를 정한다.

| 설정 | primary가 기다리는 것 | 유실 가능성 |
|---|---|---|
| `off` | 아무것도 안 기다림(로컬 flush도 나중) | primary 크래시에도 유실 |
| `local` | 로컬 WAL flush | async 복제면 standby 지연만큼 유실 |
| `on` (기본) | 로컬 flush + **standby flush** | standby가 받은 것까지는 안전 |
| `remote_write` | standby가 **쓰기만** (flush 전) | standby OS 캐시 손실 시 유실 가능 |
| `remote_apply` | standby가 **재생까지** | 읽기 일관성까지 확보, 가장 느림 |

이 랩의 `sync` 시나리오는 `synchronous_standby_names='*'` + `synchronous_commit=on`이다. 결과는 8회 전부 유실 0건.

| | 커밋 p50 | 커밋 p95 | TPS | 유실 |
|---|---:|---:|---:|---:|
| async (같은 호스트) | 3.75ms | 7.37ms | 765 | 0~5건 |
| sync (같은 호스트) | 5.54ms | 10.61ms | 504 | 0건 |
| async (편도 20ms) | 3.64ms | 6.99ms | 847 | 4~25건 |
| **sync (편도 20ms)** | **46.98ms** | **51.72ms** | **82** | **0건** |

같은 호스트에서는 sync가 커밋당 1.8ms만 더 든다(로컬 왕복). 링크가 20ms 편도가 되는 순간 **커밋 지연이 12.5배, 처리량이 1/9**이 된다. 이건 "sync를 켤까"의 문제가 아니라 **"이 트랜잭션이 47ms를 기다려도 되는가"**의 문제다.

실무 판단은 보통 이렇게 갈린다.

- **돈이 걸린 쓰기**(주문 확정, 결제 승인, 잔액 변경): sync 또는 `remote_apply`. 47ms는 사람이 못 느낀다.
- **대량 로그·이벤트 적재**: async. 재처리 가능하고, 몇 건 유실은 복구 스크립트로 메운다.
- **한 트랜잭션 안에 둘을 섞으면** 가장 느린 쪽이 전체를 지배한다. 그래서 "테이블 단위 sync"가 아니라 **트랜잭션 성격 단위로 경로를 나눈다.**

---

## 8. 앱 쪽에서 본 failover: 재연결은 0.2~43ms, 함정은 그다음이다

재연결 자체는 빨랐다. promote가 끝나 read-write가 확인된 뒤 첫 커밋까지 0.2~43ms. 워커가 50ms 간격으로 재시도하고 있었기 때문이다. 여기서 배운 것 세 가지.

1. **재시도 간격이 곧 RTO다.** 1초 간격으로 재시도하는 앱은 promote가 150ms에 끝나도 RTO가 1.1초가 된다. 백오프 상한을 짧게(50~200ms) 두고, failover 직후 몇 초는 하한을 낮추는 게 낫다.
2. **idle 커넥션은 죽은 노드에 붙어 있다.** 풀에 남아 있던 커넥션은 죽은 primary를 가리키고, 다음 요청이 그걸 잡으면 또 한 번 실패한다. failover 후 **풀 전체를 비우는 훅**(예: `pg_is_in_recovery` 확인 후 pool reset)이 없으면 RTO가 몇 배가 된다.
3. **"커밋 성공 응답을 못 받은" 트랜잭션은 존재가 불명확하다.** 앱이 타임아웃으로 실패 처리했는데 실제로는 커밋된 경우가 있다. 이 랩에서도 클라이언트 원장에 없는 행이 새 primary에 남아 있었다(sync 8회 중 5회에서 1~2행). **재시도 로직은 반드시 멱등키**를 써야 한다. 이건 RTO/RPO보다 훨씬 자주 사고를 낸다.

---

## 9. 관리형으로 옮기면 무엇이 달라지나 (RDS Multi-AZ / Read Replica)

랩에서 손으로 한 promote는 관리형에서 **내가 하지 않는 일**이 된다. 대신 다른 것을 재야 한다.

| | 직접 복제(이 랩) | RDS Multi-AZ | RDS Read Replica |
|---|---|---|---|
| 방식 | 물리 스트리밍 복제 | 스토리지 동기 미러 | 비동기 복제 |
| standby 접근 | 가능(:15433) | **불가(주소 없음)** | 가능(별도 엔드포인트) |
| failover 주체 | 내가 `pg_ctl promote` | RDS 자동 + DNS 전환 | 자동 아님(`promote-read-replica`) |
| 내가 재는 것 | RTO·유실 | `failover-db-instance` 소요, DNS 반영, 앱 재연결 | 승격 후 데이터 시점, 승격 소요 |

Terraform 40줄로 같은 구조를 코드로 남겨 뒀다(`terraform/rds-aurora-minimal/`).

```hcl
resource "aws_db_instance" "primary" {
  identifier                  = "${local.name}-primary"
  engine                      = "postgres"
  engine_version              = var.engine_version      # "16" — 마이너는 RDS가 고른다
  instance_class              = var.instance_class
  allocated_storage           = 20
  storage_type                = "gp3"
  db_name                     = "lab"
  username                    = var.db_username
  manage_master_user_password = true                    # 평문 비밀번호 없음
  multi_az                    = true                    # 다른 AZ에 동기 미러 + DNS 전환
  ...
}

resource "aws_db_instance" "replica" {
  identifier          = "${local.name}-replica"
  replicate_source_db = aws_db_instance.primary.identifier   # 비동기, 자동 승격 아님
  ...
}
```

```bash
terraform fmt -check -recursive   # clean
terraform init -backend=false
terraform validate                # Success! The configuration is valid.
```

주의할 점 세 가지.

- **Multi-AZ standby는 주소가 없다.** "standby에 붙어서 뭔가 해보기"가 불가능하다. 그래서 이 랩처럼 유실을 직접 세려면 **Read Replica**를 따로 두고 그쪽에서 재야 한다.
- **DNS가 RTO에 들어간다.** 앱이 DNS를 캐시하면 TTL만큼 더 기다린다.
- **`multi_az = true`는 비용이 2배다.** 랩이 끝나면 `terraform destroy`. 그리고 Multi-AZ와 Read Replica를 동시에 켜면 인스턴스가 3개가 된다(primary+미러+replica).

---

## 10. 재현하는 법

```bash
# A) Docker — 두 노드만
docker compose up -d
pip install -r requirements.txt
LAB_MODE=docker ./scripts/test_failover.sh --mode async --link local
LAB_MODE=docker ./scripts/test_failover.sh --mode sync  --link local

# B) 네이티브 PostgreSQL 16.2 (이 글의 숫자를 만든 방법)
export PG_BIN=/path/to/postgresql-16/bin
./scripts/setup_cluster.sh                 # initdb → pg_basebackup -R → 스트리밍 확인
./scripts/run_matrix.sh async-local 5      # 회차마다 새 클러스터
./scripts/run_matrix.sh async-wan 5
./scripts/run_matrix.sh async-wan-drop 5
./scripts/run_matrix.sh sync-local 5
./scripts/run_matrix.sh sync-wan 3
python3 scripts/summary.py results/2026-12-11/runs.csv
```

`test_failover.sh` 한 번의 흐름: 부하 시작 → 12초 → 5회 복제 상태 샘플(마지막은 크래시 직전) → 크래시 → promote → read-write 확인 → 3초 더 쓰기 → 워커 정지 → `analyze.py`가 RTO·유실 차집합 계산.

---

## 11. 이 실험이 못 잰 것

1. **단일 호스트** — 같은 커널, 같은 디스크. 디스크 장애·네트워크 단절의 특성이 빠졌다. 링크는 편도 20ms 지연으로만 흉내 냈고 대역폭 제한은 없다.
2. **승격 결정 시간 0** — 장애를 이미 아는 상태에서 promote를 시작했다. 운영 RTO = 검지 + 승격 결정 + promote + 재연결.
3. **VIP/DNS 스위치 없음** — 앱이 포트를 바꿔 즉시 찾아간다. DNS TTL 5~60초면 그만큼 늘어난다.
4. **부하가 단순** — 커넥션 4개, 트랜잭션당 1행. 롱트랜잭션·배치·풀 크기가 섞이면 promote 시간과 유실 단위가 달라진다.
5. **RDS/Aurora는 프로비저닝만** — 관리형 failover 시간은 이 랩에서 재지 않았다. 같은 하네스를 RDS에 붙이는 게 다음 단계다.
6. **표본 5회** — p50과 min~max만 신뢰한다. promote가 112ms 군과 213ms 군으로 갈린 원인은 미확정이다.
7. **fsync 가정** — `fsync=on`이지만 스토리지 캐시 손실(전원 장애)은 모델링하지 않았다.

---

## 12. 장애 조치 런북으로 남기는 체크리스트

**미리 재둬야 하는 것**

- [ ] 우리 링크의 왕복 RTT (async RPO ≈ RTT × TPS)
- [ ] 우리 TPS에서 `pg_ctl promote` 소요(112~546ms 범위가 나왔다)
- [ ] 앱 재시도 간격과 풀 리셋 방식 → 여기서 RTO가 결정된다
- [ ] `synchronous_commit` 단계별 커밋 p50 (sync는 12.5배가 됐다)

**장애 중 확인 순서**

1. standby가 `pg_is_in_recovery() = true`이고 `pg_stat_replication`에 `streaming`인지 (아니면 promote하면 데이터가 더 날아간다)
2. `pg_last_wal_replay_lsn()`과 마지막 커밋 시각
3. promote → `pg_is_in_recovery() = false` 확인
4. 앱 커넥션 풀 리셋, DNS/VIP 전환
5. **유실 판정**: 앱이 커밋 성공으로 기록한 id 집합 − 새 primary의 id 집합

**하지 말 것**

- [ ] 옛 primary를 그냥 다시 켜서 쓰기 받기 (timeline이 갈라진 두 primary가 된다 → `pg_rewind` 또는 재구축)
- [ ] promote 전에 standby를 재시작하기 (받은 WAL을 다시 재생하는 시간이 RTO에 더해진다)
- [ ] sync를 켜 놓고 링크 RTT를 안 재기 (커밋 지연이 12.5배가 된 사례)

---

## 13. 다음 노트 예고

- `pg_rewind`로 **옛 primary를 replica로 되돌리는** 절차와 소요 시간(이번엔 회차마다 클러스터를 새로 만들었다).
- Patroni + etcd로 **검지·승격 결정까지 포함한 RTO**.
- RDS에서 같은 하네스로 `failover-db-instance` 시간과 DNS 반영 시간 측정.
- `remote_write` / `remote_apply`로 sync의 세 단계를 각각 재기.

*원자료와 코드: [github.com/jjm14ggd-max/ha-failover-lab](https://github.com/jjm14ggd-max/ha-failover-lab) — `results/2026-12-11/`(runs.csv, 23개 실행 폴더), `scripts/`, `terraform/rds-aurora-minimal/`*
