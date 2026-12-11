---
title: "CDC 계측에서 13배 틀린 숫자를 만든 방법 — 함정 다섯 개"
date: 2026-12-11
series: "연구노트 24 · PostgreSQL CDC 실측"
tags: [PostgreSQL, CDC, 계측, 실측]
summary: "폴링으로 지연을 재면 p50이 63ms로 나온다(실제 4.7ms, 13배). 복제 적용 시 트리거는 발화하지 않는다(session_replication_role=replica). repeat('x',2048)은 TOAST가 압축해 커밋당 WAL을 466B로 만든다(랜덤 2KB는 2,985B). pg_wal 크기는 재활용 링버퍼라 안 움직인다. pg_stat_user_tables는 1초 단위로 갱신된다. 다섯 개 모두 내가 실제로 밟은 함정이다."
---

# CDC 계측에서 13배 틀린 숫자를 만든 방법 — 함정 다섯 개

> **연구노트 24 · PostgreSQL 16.2 · 계측 방법론**
> 원자료: `results/2026-12-11/*.csv` · [cdc-zero-downtime-lab](https://github.com/jjm14ggd-max/cdc-zero-downtime-lab)
> 결론부터: **지연을 재는 코드보다, 무엇을 재고 있는지 확인하는 데 시간이 더 든다.**

---

## 1. 폴링 지연 — 63ms vs 4.7ms

처음 쓴 쿼리다.

```sql
SELECT now() - t_send FROM shop.hb ORDER BY id DESC LIMIT 1;
```

100ms마다 폴링했고 p50이 63ms로 나왔다. "로컬 논리 복제가 63ms?" 이상해서 적용 시각을 직접 찍어봤더니 4.7ms였다. 차이는 **내가 읽은 시각과 적용 시각의 차이**다. 폴링 주기가 지연에 그대로 더해진다.

고친 방법: 구독자에만 있는 컬럼을 apply worker의 트리거가 채운다(§2). 그러면 "적용 시각"이 행에 남고, 나중에 읽어도 값이 변하지 않는다.

**교훈**: 지연을 잴 때 "관측 시각"이 섞이면 안 된다. 지연은 **사건 사이의 시간**이지 "내가 본 시간"이 아니다.

## 2. 복제 적용 시 트리거는 발화하지 않는다

트리거를 달았는데 값이 계속 `NULL`이었다.

```sql
CREATE TRIGGER hb_stamp BEFORE INSERT ON shop.hb
  FOR EACH ROW EXECUTE FUNCTION shop.hb_stamp();
```

원인은 apply worker가 **`session_replication_role = replica`** 로 돈다는 점이다. 이 모드에서는 `ENABLE ALWAYS`/`ENABLE REPLICA` 트리거만 발화한다. 그래서 계측 트리거는 이렇게 달아야 한다.

```sql
ALTER TABLE shop.hb ENABLE REPLICA TRIGGER hb_stamp;
```

이건 계측뿐 아니라 **감사 로그**에도 영향을 준다. 구독자에 "변경 이력 트리거"를 달아놓고 "왜 이력이 없지?" 하는 상황이 여기서 나온다.

**교훈**: 복제 대상 테이블에 트리거를 달았다면, 그 트리거가 적용 시 발화하는지부터 확인한다.

## 3. `repeat('x', 2048)`은 2KB가 아니다

슬롯 적체를 재는데 30초에 20MB밖에 안 쌓였다. 계산상 100MB는 쌓여야 했다. 원인은 TOAST 압축이다.

| 페이로드 | 커밋당 WAL | 30초 보관량 |
|---|---|---|
| `repeat('x', 2048)` | **약 0.47KB** | 20MB |
| 랜덤 base64 2KB | **2.99KB** | 100MB |

같은 "2KB 행"인데 WAL은 6배 차이 난다. 압축률이 좋은 데이터(로그, 반복 문자열)는 실제보다 적게, 이미 압축된 데이터(JSON, 이미지 조각)는 실제보다 많이 나온다.

**교훈**: WAL·복제 벤치마크의 페이로드는 **비압축 난수**로 만들어야 한다. 안 그러면 "2KB 행 기준"이라는 말이 거짓이 된다.

## 4. `pg_wal` 크기는 지표가 아니다

슬롯이 100MB를 붙잡고 있는데 `pg_ls_waldir()` 합계는 537MB에서 **1바이트도 변하지 않았다.** WAL 세그먼트가 재활용되기 때문이다.

봐야 하는 값은 이것이다.

```sql
SELECT pg_wal_lsn_diff(pg_current_wal_insert_lsn(), restart_lsn)   -- 슬롯이 붙잡은 양
FROM pg_replication_slots WHERE slot_name = 'sub1_slot';
```

**교훈**: "디스크가 찬다"는 현상은 `pg_wal` 디렉터리 크기가 아니라 **보관 요구량**으로 판단한다. 디렉터리 크기는 이미 늦은 시점에 움직인다.

## 5. `pg_stat_user_tables`는 초 단위다

적용 처리량을 `n_tup_ins` 증가분으로 쟀다. 20초 구간 평균은 정확했지만, 1초 단위 그래프는 계단처럼 나왔다. PostgreSQL 15+의 누적 통계는 **약 1초 간격으로 공유 메모리에 반영**된다.

**교훈**: 초 단위 정밀도가 필요하면 통계 뷰가 아니라 **데이터 자체(예: `max(id)` 증가, 하트비트 행 수)** 를 봐야 한다. 이 랩은 처리량은 통계로, 지연은 행으로 나눠 쟀다.

## 6. 보너스 — `now()`와 `clock_timestamp()`

`now()`는 **트랜잭션 시작 시각**이다. apply worker가 여러 트랜잭션을 한 번에 처리하면 `now()`가 뭉쳐서 지연이 실제보다 작게 나온다. 계측에는 `clock_timestamp()`를 써야 한다.

## 7. 함정 목록 (복붙용)

- [ ] 지연 = 두 사건의 시각 차. 관측 시각이 섞이지 않았는가
- [ ] 구독자 트리거는 `ENABLE REPLICA TRIGGER`
- [ ] 페이로드는 비압축 난수. `repeat()` 금지
- [ ] 슬롯 보관량은 `restart_lsn` 기준. `pg_wal` 크기 아님
- [ ] 초 단위 처리량은 통계 뷰의 갱신 주기 확인
- [ ] 타임스탬프는 `clock_timestamp()`
- [ ] `pg_current_wal_insert_lsn()`은 **다른 세션의 쓰기도 포함**한다(drain 판정이 늦어질 수 있음)

이 랩의 모든 숫자는 이 일곱 개를 통과한 뒤에 나온 값이다. 그리고 이 목록은 앞으로도 계속 늘어날 것이다 — **계측 코드를 의심하는 습관**이 벤치마크의 절반이다.
