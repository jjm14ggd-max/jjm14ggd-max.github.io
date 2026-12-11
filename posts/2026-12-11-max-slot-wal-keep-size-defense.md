---
title: "max_slot_wal_keep_size는 디스크를 지키고 슬롯을 잃는다 — reserved·unreserved·lost를 실측으로"
date: 2026-12-11
series: "연구노트 18 · PostgreSQL CDC 실측"
tags: [PostgreSQL, CDC, 복제슬롯, 장애대응]
summary: "슬롯 가드를 64MB로 걸면 29.4초에 reserved→unreserved가 되고 보관량은 78.9MB에서 멈춘다. 16MB로 걸고 WAL 제거 압력을 만들면 11.5초에 lost가 되고 apply worker가 죽는다. 두 경우 모두 게시자는 쓰기 오류 0건으로 계속 살아 있었다. 가드가 무엇을 보장하고 무엇을 포기하는지, unreserved와 lost를 왜 구분해야 하는지 정리했다."
---

# max_slot_wal_keep_size는 디스크를 지키고 슬롯을 잃는다 — reserved·unreserved·lost를 실측으로

> **연구노트 18 · PostgreSQL 16.2 · `max_slot_wal_keep_size` 방어 검증**
> 조건: 구독자 비활성 · 2KB 행 · 12워커 · 가드 64MB(`max_wal_size=128MB`) / 16MB(`max_wal_size=64MB`)
> 원자료: `results/2026-12-11/b_slot.csv`, `b_invalidate.csv` · [cdc-zero-downtime-lab](https://github.com/jjm14ggd-max/cdc-zero-downtime-lab)
> 결론부터: **가드는 게시자를 살리고 구독자를 죽인다. 그리고 두 죽음(`unreserved`, `lost`)은 다르다.**

---

## 1. 가드의 정체

`max_slot_wal_keep_size`는 "이 슬롯 때문에 보관할 수 있는 WAL의 최대치"다. 기본값은 `-1`(무제한)이다. 즉 **설정하지 않으면 게시자는 디스크가 찰 때까지 보관한다.**

이 값을 넘기면 무슨 일이 일어나는가? 문서는 세 상태를 말한다.

{{diagram:assets/diagrams/18-slot-states.svg|그림 1. wal_status의 세 상태와 전이 조건.}}

- **reserved**: 보관량이 한도 이내. 구독자 재개가 보장된다.
- **unreserved**: 한도를 넘었다. 게시자는 이제 WAL을 지울 수 있고, 지워지면 구독자는 그 지점부터 못 따라온다.
- **lost**: 실제로 지워졌다. `restart_lsn`이 사라졌고, 이 슬롯으로는 재개할 수 없다.

## 2. 실측 A — 64MB 가드: 29.4초에 `unreserved`

| 항목 | 실측 |
|---|---|
| 가드 | 64MB (`max_wal_size=128MB`) |
| 상태 변화 | **29.45초에 reserved → unreserved** |
| 그때 보관량 | **78.9MB** |
| `safe_wal_size` | **−0.3MB** (음수 = 여유 없음) |
| 게시자 TPS | 787 |
| 쓰기 오류 | **0건** |
| 게시자 쓰기 가능 | 예 |

한도 64MB인데 78.9MB까지 보관했다. 이건 **가드가 "즉시 자르는" 스위치가 아니기** 때문이다. 가드는 체크포인트가 WAL을 제거하려 할 때 판단 기준으로 쓰인다. 그래서 한도를 조금 넘긴 상태(`unreserved`)로 머무를 수 있고, 실제 제거가 일어나야 `lost`가 된다.

## 3. 실측 B — 16MB 가드 + 제거 압력: 11.5초에 `lost`

64MB 실험에서는 WAL이 아직 남아 있어서 `lost`까지 가지 않았다. 그래서 일부러 제거가 일어나게 만들었다. `max_wal_size=64MB`로 낮추고, 2초마다 `CHECKPOINT`를 찍으면서 16MB 가드를 걸었다.

| 항목 | 실측 |
|---|---|
| 가드 | 16MB (`max_wal_size=64MB`) |
| `lost` 도달 | **11.48초** |
| 게시자 TPS | 1,146 |
| 쓰기 오류 | **0건** |
| apply worker | **죽음**(`pg_stat_subscription.pid IS NULL`) |

구독자 로그가 이유를 그대로 남긴다.

```
DETAIL:  This slot has been invalidated because it exceeded the maximum reserved size.
```

**게시자는 1,146 TPS로 계속 썼다.** 슬롯이 죽는 동안에도, 죽은 뒤에도. 이게 가드의 목적이다. 디스크가 차서 게시자가 죽는 대신, 슬롯 하나를 포기한다.

## 4. `unreserved`에서 재개하면 어떻게 되나

64MB 실험에서 `unreserved`가 된 뒤 구독자를 다시 켰다.

| 항목 | 실측 |
|---|---|
| 재개 | **성공** |
| 따라잡기 | **0.1초** (잔량 56바이트) |
| 슬롯 상태 | unreserved → reserved |

WAL이 아직 지워지지 않았기 때문이다. 즉 **`unreserved`는 "죽었다"가 아니라 "언제든 죽을 수 있다"** 이다.

16MB 실험(`lost`)에서는 재개가 불가능했다. apply worker는 즉시 죽고, 슬롯은 `restart_lsn`이 없어 어떤 LSN에서 다시 시작해야 할지 알 수 없다. 방법은 하나, **재동기화**다(연구노트 19).

## 5. 그래서 가드 값을 어떻게 정하나

정하는 식은 세 개의 숫자에서 나온다.

```
가드 ≥ (피크 WAL 발생률) × (구독자 최대 허용 중단 시간)
그리고
가드 ≤ (디스크 여유) − (다른 용도로 필요한 공간)
```

이 랩의 숫자로 예를 들면:

- 피크 3.34MB/s(2KB × 1,000 TPS)
- "구독자가 5분 안에 돌아온다"고 가정 → 3.34 × 300 = **1GB**
- 디스크 여유가 200GB면 상한은 문제되지 않는다 → 가드 1GB

반대로 "구독자가 몇 시간 죽어 있어도 된다"면 가드를 작게 잡고 **재동기화를 전제로 운영**해야 한다. 어느 쪽이든 **명시적으로 정해야 한다.** 기본값 `-1`은 "디스크가 찰 때까지 기다리겠다"는 선언과 같다.

## 6. 오해 정리

| 오해 | 실제 |
|---|---|
| 가드를 넘기면 슬롯이 바로 죽는다 | `unreserved`로 먼저 간다. 실제 WAL 제거가 일어나야 `lost` |
| `unreserved`면 이미 데이터를 잃었다 | 아직 아니다. WAL이 남아 있으면 재개된다(이 랩: 0.1초) |
| 가드를 켜면 게시자가 쓰기를 멈춘다 | 멈추지 않는다. 이 랩에서 계속 1,146 TPS |
| `pg_wal` 크기로 알 수 있다 | 재활용 링버퍼라 안 보인다. `restart_lsn`과의 차이를 봐야 한다 |
| `lost`면 복구 스크립트로 살릴 수 있다 | 없다. 재동기화가 유일한 길 |

## 7. 남은 질문

이 실험은 **로컬 디스크**에서 했다. 실제로는 두 가지가 더 붙는다.

- **아카이브**: `archive_command`가 실패하면 WAL 제거가 막혀 `lost`가 늦어지거나, 반대로 아카이브가 밀려 다른 문제가 생긴다.
- **슬롯 종류**: 이 랩은 논리 슬롯만 봤다. 물리 슬롯(스트리밍 복제)은 같은 가드를 쓰지만 실패 양상이 달라서 따로 재야 한다.

이 두 가지는 다음에 같은 하네스로 이어서 잴 목록이다.
