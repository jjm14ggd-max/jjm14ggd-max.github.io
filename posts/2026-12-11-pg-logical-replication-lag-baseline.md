---
title: "논리 복제 지연은 왜 5ms에 붙어 있나 — 하트비트로 재본 CDC의 바닥값"
date: 2026-12-11
series: "연구노트 13 · PostgreSQL CDC 실측"
tags: [PostgreSQL, CDC, 복제, 실측]
summary: "PostgreSQL 16.2 논리 복제를 3노드로 띄우고 커밋→적용 지연을 하트비트로 쟀다. 200 TPS에서 p50 4.6ms, 1,050 TPS에서도 p50 5.5ms — 지연의 바닥은 처리량이 아니라 왕복 한 번의 비용이다. 계측에서 폴링 오차를 없애는 방법(적용 시각을 apply worker 트리거로 찍기)과, 지연(ms)과 슬롯 잔량(bytes)을 함께 봐야 하는 이유까지."
---

# 논리 복제 지연은 왜 5ms에 붙어 있나 — 하트비트로 재본 CDC의 바닥값

> **연구노트 13 · PostgreSQL 16.2 · Logical Replication / CDC 지연 실측**
> 환경: 같은 호스트에 게시자(:15432) + 구독자 2대(:15433, :15434) · `wal_level=logical` · 2KB 비압축 페이로드 · 워커 2~16개
> 코드·원자료: [github.com/jjm14ggd-max/cdc-zero-downtime-lab](https://github.com/jjm14ggd-max/cdc-zero-downtime-lab) (MIT)
> 결론부터: **지연 p50은 4.6~5.5ms로 처리량과 거의 무관하고, p95만 큐 적체를 따라 벌어진다(9ms → 672ms).**

---

## 1. "CDC 지연"이라는 말이 가리키는 네 가지

같은 단어를 쓰지만 재는 지점이 다르면 숫자가 두 자릿수 배로 갈린다.

1. **커밋 → 디코딩**: 게시자가 WAL을 쓰고, walsender가 `pgoutput`으로 바꿔 보내기까지.
2. **전송**: 네트워크를 건너는 시간. 같은 호스트면 0에 가깝다.
3. **수신 → 적용**: apply worker가 트랜잭션을 풀어 구독자에 INSERT 하기까지.
4. **적용 → 내가 읽음**: 여기서부터는 **내가 언제 조회했는지**가 섞인다.

문서에 흔히 나오는 "초 단위 지연"은 대개 1~3에 다른 요소(배치, 커밋 크기, 락)가 붙은 값이다. 이 랩은 1~3을 합친 **커밋 시각 → 적용 시각**만 잰다.

## 2. 랩 구성

{{diagram:assets/diagrams/13-cdc-arch.svg|그림 1. 게시자 1대, 구독자 2대, 하트비트와 계측 지점.}}

테이블은 `shop` 스키마 6개다. 주문 20만 건, 이벤트 20만 건으로 시작하고 모든 테이블에 PK를 둔다(`REPLICA IDENTITY DEFAULT`). 부하는 짧은 트랜잭션 세 종류를 80/15/5로 섞었다.

| 트랜잭션 | 비중 | 내용 |
|---|---|---|
| 이벤트 적재 | 80% | `INSERT order_events` 1건 |
| 주문 생성 | 15% | `INSERT orders` + `UPDATE orders` |
| 세션 | 5% | `INSERT sessions` + `DELETE sessions` |

INSERT만 넣으면 UPDATE·DELETE 경로의 비용을 못 본다. 실제 서비스의 쓰기는 지우고 고치는 일이 섞여 있고, 논리 복제는 그 세 가지를 모두 디코딩해야 한다.

## 3. 지연을 잘못 재는 방법 — 그리고 고친 방법

처음엔 구독자에서 이렇게 쟀다.

```sql
SELECT now() - t_send AS lag FROM shop.hb ORDER BY id DESC LIMIT 1;
```

이 값은 **커밋 → 내가 조회한 시각**이다. 100ms마다 폴링하면 지연에 최대 100ms가 얹힌다. 실제로 이 방식으로는 p50이 63ms로 나왔다. 같은 조건에서 실제 값은 4.7ms였다. **13배 부풀려진 숫자**다.

두 가지로 고쳤다.

**(1) 적용 시각을 행에 찍는다.** 구독자에만 있는 컬럼을 `BEFORE INSERT` 트리거가 채운다.

```sql
ALTER TABLE shop.hb ADD COLUMN t_applied timestamptz;   -- 구독자에만
CREATE FUNCTION shop.hb_stamp() RETURNS trigger AS $$
BEGIN NEW.t_applied := clock_timestamp(); RETURN NEW; END $$ LANGUAGE plpgsql;
CREATE TRIGGER hb_stamp BEFORE INSERT ON shop.hb
  FOR EACH ROW EXECUTE FUNCTION shop.hb_stamp();
ALTER TABLE shop.hb ENABLE REPLICA TRIGGER hb_stamp;
```

마지막 줄이 핵심이다. **apply worker는 `session_replication_role = replica`로 돌기 때문에 일반 트리거는 발화하지 않는다.** `ENABLE REPLICA TRIGGER`로 그 문맥에서만 발화시켜야 계측이 된다(이 함정은 연구노트 24에서 따로 다룬다).

**(2) 큐 적체는 바이트로 따로 본다.**

```sql
SELECT pg_wal_lsn_diff(pg_current_wal_insert_lsn(), confirmed_flush_lsn) AS behind_bytes
FROM pg_replication_slots WHERE slot_name = 'sub1_slot';
```

지연(ms)은 "지금 흐르는 물이 얼마나 늦었나", 잔량(bytes)은 "쌓인 물이 얼마나 되나"다. 이 둘은 다른 것을 말해 주고, 실무에서 먼저 움직이는 건 잔량이다.

## 4. 결과 — 바닥값 5ms

20초씩, 시나리오마다 2회. 게시자 TPS는 생성기가 직접 세고, 구독자 적용량은 `pg_stat_user_tables.n_tup_ins` 증가분으로 쟀다.

| 시나리오 | 실측 TPS | 적용/게시 | 지연 p50 | 지연 p95 | 슬롯 잔량 p95 |
|---|---|---|---|---|---|
| 요청 200 (2워커) | 184–200 | 1.00 | **4.6–4.8ms** | 8.8–11.0ms | 33–53KB |
| 요청 500 (4워커) | 482–500 | 1.00 | **4.7–5.4ms** | 9.1–9.5ms | 65–75KB |
| 요청 1,200 (8워커) | 1,027–1,082 | 1.00 | **5.4–5.6ms** | 9.6–11.3ms | 147–173KB |
| 무제한 (16워커) | 814–987 | 0.90–1.01 | **6.8–8.9ms** | 121–672ms | 184–228KB |

읽는 법:

- **p50은 처리량을 따라 오르지 않는다.** 200 TPS와 1,050 TPS의 p50이 4.6ms와 5.5ms다. 이 바닥은 대략 "커밋 1회가 walsender를 깨우고, apply worker가 트랜잭션을 풀어 로컬에 쓰는" 고정 비용이다.
- **p95는 처리량이 문턱을 넘을 때 나타난다.** 200~1,200 TPS에서는 p95가 9~11ms로 p50과 크게 다르지 않다. 무제한(1,000 TPS 근처)에서 121~672ms로 벌어진다. 다만 그 스파이크가 슬롯 잔량과 겹치지는 않았다(연구노트 14 §4) — 큐가 자란 것인지 호스트가 멈춘 것인지는 이 실험만으로 단정하지 않는다. p50만 보면 "우리 CDC는 5ms"라고 말하게 되고, 그 말은 피크에서 틀린 말이 된다.
- **적용/게시 1.00은 "따라간다"는 뜻**이지 여유가 있다는 뜻이 아니다. 이 랩의 적용 워커는 초당 1,000~1,100건 근처에서 벽을 만났다(연구노트 15).

## 5. 이 숫자를 그대로 인용하면 안 되는 이유

- **같은 호스트**다. 실제 구간에서는 왕복 지연이 커밋 레이트만큼 쌓인다. 편도 20ms 링크에서 커밋 800/s면 커밋당 40ms가 기본으로 붙는다(연구노트 08의 sync 실험이 그 예).
- **4 vCPU 공유 호스트**다. 커밋 p99가 100ms 단위로 튀는 구간이 있었고, 무제한 시나리오가 가장 재현성이 낮았다. 표의 범위가 그 흔적이다.
- **적용 워커 1개**다. 테이블이 6개뿐이라 병렬 적용 이득이 없었다.

그래도 이 랩에서 얻은 문장은 하나다. **"CDC 지연의 p50은 링크와 고정 비용이 정하고, p95는 처리량이 문턱을 넘는 순간 나타난다."** 앞의 것은 링크를 줄여야 하고, 뒤의 것은 적용 쪽 여유를 확인해야 한다. 다음 글에서 그 경계를 처리량으로 밀어붙여 확인한다.
