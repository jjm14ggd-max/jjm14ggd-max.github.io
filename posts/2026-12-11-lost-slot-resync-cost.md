---
title: "잃은 슬롯은 복구가 아니라 재동기화다 — 167만 행 28초의 의미"
date: 2026-12-11
series: "연구노트 19 · PostgreSQL CDC 실측"
tags: [PostgreSQL, CDC, 복제슬롯, 재동기화]
summary: "슬롯이 lost가 되면 apply worker는 'could not start WAL streaming'으로 죽고, 그 슬롯으로는 어떤 LSN에서도 재개할 수 없다. 남은 방법은 DROP 후 스키마부터 다시 받는 것 — 이 랩에서 167만 행에 28초가 걸렸다. 로컬 28초가 실제 구간에서 무엇으로 늘어나는지(링크·초기 COPY의 단일 스레드·인덱스)와, 재동기화를 전제로 운영할 때 필요한 절차를 정리했다."
---

# 잃은 슬롯은 복구가 아니라 재동기화다 — 167만 행 28초의 의미

> **연구노트 19 · PostgreSQL 16.2 · 슬롯 상실 후 복구 비용**
> 조건: 슬롯 `lost` 상태 · `pg_dump --schema-only` + `CREATE SUBSCRIPTION (copy_data=true)` · 같은 호스트
> 원자료: `results/2026-12-11/b_summary.json` (`b6_resync_s`) · [cdc-zero-downtime-lab](https://github.com/jjm14ggd-max/cdc-zero-downtime-lab)
> 결론부터: **`lost`는 복구 지점이 없다는 뜻이다. 재동기화 시간이 곧 RTO이고, 그 시간은 데이터양과 링크가 정한다.**

---

## 1. `lost`가 되면 무엇이 사라지나

슬롯은 `restart_lsn` 하나로 "여기서부터 다시 보내면 된다"를 기억한다. `lost`는 그 값이 사라진 상태다. 서버가 할 수 있는 일은 없다.

```
구독자 로그:
ERROR:  could not start WAL streaming:
        ERROR:  replication slot "sub1_slot" has been invalidated
```

`ALTER SUBSCRIPTION ... ENABLE`을 해도 apply worker는 즉시 죽는다. `pg_stat_subscription.pid`가 `NULL`이 되고, 구독은 "켜져 있지만 아무것도 안 하는" 상태로 남는다. **이 상태를 모니터링이 놓치기 쉽다.** 구독이 enabled이고 에러 로그만 남기 때문이다.

## 2. 재동기화 절차 (스크립트가 하는 일)

```sql
-- 1) 구독자: 깨진 구독 정리
ALTER SUBSCRIPTION sub1 DISABLE;
ALTER SUBSCRIPTION sub1 SET (slot_name = NONE);
DROP SUBSCRIPTION sub1;

-- 2) 게시자: 죽은 슬롯 제거
SELECT pg_drop_replication_slot('sub1_slot');

-- 3) 구독자: 스키마부터 다시 (pg_dump --schema-only)
--    시퀀스는 이때 1부터 시작한다 → 컷오버 전이라면 시퀀스 동기화 필수 (연구노트 22)

-- 4) 다시 구독 (초기 복사 포함)
CREATE SUBSCRIPTION sub1 CONNECTION '...' PUBLICATION pub_shop
  WITH (copy_data = true, create_slot = true, slot_name = 'sub1_slot');
```

## 3. 실측 — 167만 행, 28초

| 항목 | 실측 |
|---|---|
| 재동기화 대상 | `order_events` 1,666,966행 + 주문 23만 행 (6테이블) |
| 소요 | **28.3초** |
| 방식 | `pg_dump --schema-only` + `CREATE SUBSCRIPTION (copy_data=true)` |
| 환경 | 같은 호스트, 로컬 디스크 |

초기 복사는 테이블마다 sync worker가 붙는다(`max_sync_workers_per_subscription=2`). 6개 테이블 중 큰 두 개가 순서대로(또는 2개씩) 복사되므로, **가장 큰 테이블 하나의 복사 시간이 하한**이다.

## 4. 로컬 28초가 실무에서 무엇이 되나

네 가지가 곱해진다.

| 요소 | 영향 |
|---|---|
| 링크 대역폭 | 167만 행 × 약 2KB ≈ 3.3GB. 1Gbps에서 이론 26초, 100Mbps에서 4분 반 |
| 초기 COPY의 형태 | `COPY` 스트림은 빠르지만 **테이블 단위**다. 큰 테이블이 있으면 그 하나가 병목 |
| 인덱스 | 구독자에 인덱스가 있으면 COPY 중 인덱스 유지 비용이 붙는다. 이 랩은 4개 인덱스로 28초 |
| 그동안의 변경 | 재동기화 중에도 게시자는 계속 변한다. 초기 복사 뒤 따라잡기 구간이 따로 필요 |

**"재동기화 30분"이 곧 "복제 지연 30분"** 이고, 읽기 트래픽을 그 복제로 돌리고 있었다면 그 30분은 서비스 장애다.

## 5. 그래서 재동기화를 전제로 운영할 때 필요한 것

1. **복제를 읽기 전용으로만 쓰는지 확인한다.** 컷오버 대상이면 재동기화 시간이 곧 컷오버 불가 시간이다.
2. **재동기화 리허설을 한다.** 이 랩의 `rebuild_subscriber.py`가 그 도구다. 실제 데이터 크기에서 한 번 돌려보면 "30분"이 자기 숫자가 된다.
3. **구독 상태를 능동적으로 확인한다.** `pg_stat_subscription.pid IS NULL`이면 apply worker가 없다는 뜻이다. enabled만 보면 놓친다.

```sql
SELECT subname, pid IS NULL AS worker_dead, received_lsn, latest_end_lsn
FROM pg_stat_subscription;
```

4. **재동기화 중에는 읽기 트래픽을 다른 곳으로 돌린다.** 초기 복사는 구독자에 쓰기 부하를 준다(인덱스 유지). 같은 구독자로 서빙 중이면 느려진다.
5. **가드 값과 재동기화 시간을 함께 문서화한다.** "가드 1GB = 구독자 5분 중단까지 허용, 그 이상은 30분 재동기화"처럼 **두 숫자를 한 줄로** 적어둔다.

## 6. 이 실험이 말해주지 않는 것

- **링크가 있을 때의 재동기화 시간**은 재지 않았다. 같은 호스트 28초는 하한이다.
- **재동기화 중 게시자 부하**도 재지 않았다. 초기 복사는 게시자에서 `COPY TO`를 돌리므로 읽기 부하가 생긴다.
- **부분 재동기화**(테이블 하나만 다시 받기)는 이 랩에서 다루지 않았다. 실제로는 큰 테이블 하나만 초기 복사하는 편이 나을 때가 많다.

다음 글부터는 컷오버다. 여기까지가 "복제가 밀릴 때 무슨 일이 나는가"였고, 이제 "밀리지 않게 전환하는 절차"를 잰다.
