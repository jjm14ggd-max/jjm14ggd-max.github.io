---
title: "랜덤 데이터로는 튜닝을 가르칠 수 없다 — 70만 건 편향 더미 DB 랩을 코드로 만든 기록"
date: 2026-12-11
series: "프로젝트 · 실습 랩"
tags: [SQL 튜닝, PostgreSQL, MySQL, 데이터 모델링, 실습·강의]
summary: "실습용 데이터는 '아무 데이터'가 아니라 '일부러 편향된 데이터'여야 한다. MySQL·PostgreSQL 한 파일로 70만 건을 만드는 생성 스크립트를 설계하고, 같은 스크립트가 늘 같은 데이터를 만들도록 해시 시드를 넣고, 390배 개선과 데드락까지 재현되게 만든 과정."
---

SQL 튜닝을 가르치거나 스스로 연습할 때 가장 먼저 막히는 것은 쿼리가 아니라 **데이터**다. 회사 데이터는 쓸 수 없고, `RANDOM()`으로 만든 데이터는 강의실에서 아무 일도 일어나지 않는다. 인덱스가 잘 타고, 실행계획이 예쁘게 나오고, 무엇을 바꿔도 성능이 비슷하다. 그런 데이터로는 "인덱스를 못 타는 8가지 패턴"을 보여줄 수 없다.

그래서 만든 것이 이 실습 랩이다. 목표는 하나였다. **읽는 사람이 자기 노트북에서 명령 두 줄로 같은 문제를 재현할 수 있고, 스크립트가 스스로 채점까지 해 주는 것.** 이 글은 그 설계 과정과 실측 숫자, 그리고 만들면서 배운 것들을 정리한 기록이다.

> **프로젝트 · 실습용 더미 DB 생성 스크립트**
> 대상: MySQL 8.0 / PostgreSQL 13 이상 (한 파일, 두 파트)
> 규모: users 200,000 · orders 500,000 · inventory 5,000 = **705,000행**, 약 200MB
> 검증: PostgreSQL 16.2에서 전 구간 실행(89문장), MySQL은 문법 검사(98문장)까지
> 결론부터: 좋은 실습 데이터의 조건은 "그럴듯함"이 아니라 **재현성과 편향**이었다.

---

## 1. 요구사항 다섯 개를 먼저 적었다

스키마를 짜기 전에 실습 랩이 만족해야 할 조건을 적었다. 이 다섯 개가 이후의 거의 모든 설계 결정을 정했다.

| 번호 | 요구사항 | 이유 |
|---|---|---|
| 1 | **다시 돌리면 같은 데이터** | 화면에 뜬 숫자와 대본의 숫자가 어긋나면 강의가 무너진다 |
| 2 | **MySQL과 PostgreSQL 둘 다** | 수강생이 쓰는 DBMS가 갈린다. 한쪽만 지원하면 절반이 이탈한다 |
| 3 | **편향이 설계되어 있을 것** | 편향이 없으면 인덱스 문제도, 조인 문제도 재현되지 않는다 |
| 4 | **원상복구 경로** | 실습으로 만든 인덱스를 지우지 않으면 3번째 실습부터 숫자가 다르다 |
| 5 | **스스로 검증** | "데이터가 제대로 만들어졌나"를 눈으로 세지 않게, 기대값을 쿼리로 못 박는다 |

특히 1번이 어렵다. `ORDER BY RAND()`나 `RANDOM()`을 쓰면 매번 다른 데이터가 나오고, 그러면 실행계획도 매번 달라진다. 수강생이 "선생님 화면에서는 인덱스를 안 타는데요"라고 말하는 순간 실습은 끝난다.

---

## 2. 재현성: 난수를 '해시'로 바꾼다

해법은 간단했다. **난수 생성기를 쓰지 않고, 행 번호를 해시해서 의사 난수를 만든다.** 같은 행 번호는 언제나 같은 해시를 내므로, 스크립트를 백 번 돌려도 데이터가 같다.

PostgreSQL 쪽은 문자열 하나를 0과 1 사이의 실수로 바꾸는 함수 하나로 시작한다.

```sql
-- r01('문자열') → 0 이상 1 미만의 결정적 난수
CREATE OR REPLACE FUNCTION r01(seed text) RETURNS double precision
LANGUAGE sql IMMUTABLE STRICT PARALLEL SAFE AS $fn$
    SELECT (('x' || substr(md5(seed), 1, 8))::bit(32)::bigint)::double precision / 4294967296.0
$fn$;
```

이 함수 위에 컬럼마다 다른 시드를 준다. `r01('u.city:' || n)`은 도시를, `r01('u.point:' || n)`은 포인트를 정한다. 시드가 다르면 같은 행이라도 값이 독립적으로 흩어지고, 시드가 같으면 영원히 같은 값이 나온다. `IMMUTABLE`을 붙였기 때문에 옵티마이저가 상수로 접거나 병렬 실행에서 중복 계산해도 결과가 흔들리지 않는다.

행을 찍어내는 것은 `generate_series`가 한다. MySQL에는 이 함수가 없으므로 숫자 테이블을 하나 만들어 두고 그것으로 100만 행을 만든다.

```sql
-- MySQL: 1 ~ 1,000,000 숫자 테이블
CREATE TEMPORARY TABLE tmp_nums (n INT PRIMARY KEY);
INSERT INTO tmp_nums (n)
SELECT a.d + b.d*10 + c.d*100 + d.d*1000 + e.d*10000 + f.d*100000 + 1
FROM tmp_digits a, tmp_digits b, tmp_digits c,
     tmp_digits d, tmp_digits e, tmp_digits f;
```

MySQL 쪽 난수는 `CRC32`와 `ELT` 조합으로 만든다. `MOD(CRC32(CONCAT('u.city:', n)), 20)`으로 0~19를 뽑고, 그 값을 문자열 목록의 인덱스로 쓴다. PostgreSQL의 `ARRAY[...]` 인덱싱과 결과가 완전히 같지는 않지만, **행 수와 분포는 같게** 맞췄다. 두 DBMS의 실행계획을 나란히 비교하는 것이 목적이므로 값 자체의 일치는 필요 없다.

---

## 3. 편향은 '일부러' 넣는다

여기가 이 프로젝트의 핵심이다. 균일 분포 데이터에서는 `WHERE status = 'PAID'`가 전체의 1/4을 읽는다. 어떤 인덱스를 걸어도 비슷한 비용이 나오고, 옵티마이저는 늘 옳은 선택을 한다. 배울 것이 없다.

그래서 세 가지 편향을 설계했다. 각각 다른 종류의 실습을 가능하게 한다.

**(1) 시간 편향 — 주문의 42%가 최근 3개월에 몰린다**

`created_at`을 `power(h, 0.8)`로 왜곡해 최근 날짜에 밀도를 높였다. `WHERE created_at >= '2026-09-01'`이 전체의 26%를 넘게 만들기 위해서다. 범위 조건의 선택도가 높은 상황 — 인덱스가 오히려 손해가 되는 구간 — 을 이 하나로 실습할 수 있다.

**(2) 조인 편향 — 회원 1번이 주문 2,032건을 가진다**

`ORDER BY user_id` 상위 5명을 뽑아 보면 1번 회원만 유난히 많다. 회원 이력 조회에서 **한 명은 인덱스로, 다른 한 명은 풀스캔으로** 갈라지는 상황을 보여주기 위한 것이다. "같은 쿼리인데 파라미터에 따라 계획이 달라진다"는 말을 표본 하나로 설명할 수 있다.

**(3) 상태 편향 — DELIVERED 62%, PAID 12%**

저선택도 컬럼에 인덱스를 걸었을 때 옵티마이저가 그 인덱스를 **버리는** 장면이 필요했다. `PAID`(약 6만 건)를 조회할 때는 인덱스가 이득이지만, `DELIVERED`(약 31만 건)에는 풀스캔이 더 싸다. 인덱스를 만들었다고 항상 타는 것이 아니라는 사실을 숫자로 보여준다.

```sql
-- 도시 분포도 편향해서 '상위 도시만 느린 GROUP BY'를 만든다
CASE WHEN h_city < 0.38 THEN '서울' WHEN h_city < 0.64 THEN '경기'
     WHEN h_city < 0.72 THEN '인천' WHEN h_city < 0.79 THEN '부산'
     WHEN h_city < 0.84 THEN '대구' WHEN h_city < 0.87 THEN '광주'
     WHEN h_city < 0.90 THEN '대전' WHEN h_city < 0.91 THEN '세종'
     ELSE '기타' END
```

---

## 4. 스키마는 '개선 전' 상태로 시작한다

실습 랩의 스키마는 좋은 설계가 아니라 **나쁜 설계**를 재현해야 한다. 그래서 인덱스를 최소한만 걸었다. 기본키와 유니크 키, 그리고 외래 키 하나뿐이다.

```sql
CREATE TABLE orders (
    order_id        bigint      PRIMARY KEY,
    user_id         bigint      NOT NULL REFERENCES users (user_id),
    order_no        varchar(20) NOT NULL,
    status          varchar(12) NOT NULL,
    channel         varchar(12) NOT NULL,
    total_amount    integer     NOT NULL,
    discount_amount integer     NOT NULL DEFAULT 0,
    payment_method  varchar(12) NOT NULL,
    coupon_code     varchar(20),
    note            varchar(200),
    created_at      timestamp   NOT NULL,
    paid_at         timestamp,
    shipped_at      timestamp,
    delivered_at    timestamp,
    canceled_at     timestamp
);
CREATE INDEX ix_orders_user_id ON orders (user_id);
```

컬럼 구성도 실습을 염두에 두고 정했다. `total_amount - discount_amount` 같은 **식 인덱스** 실습용 컬럼, `coupon_code`처럼 **앞 와일드카드 LIKE** 실습용 컬럼, `payment_method`처럼 **선택도 낮은 조건** 실습용 컬럼을 각각 넣었다. 데드락 실습을 위해 `inventory`에는 `stock_qty`와 `reserved_qty`, `version`을 두었다.

`order_no`에 유니크 인덱스를 걸어 둔 것도 의도다. 33MB짜리 인덱스가 테이블의 절반 크기를 차지하게 만들어, "인덱스는 공짜가 아니다"를 `\di+` 한 줄로 보여줄 수 있다.

---

## 5. 스크립트가 스스로 채점하게 만든다

데이터를 만든 뒤 `SELECT COUNT(*)` 세 개만 찍어 주면, 수강생은 그 숫자가 맞는지 확인할 방법이 없다. 그래서 기대값을 주석과 쿼리로 함께 못 박았다.

```sql
-- §4. 검증 (아래 숫자가 나오면 정상)
--   users 200,000 / orders 500,000 / inventory 5,000
--   DELIVERED 약 310,000 · PAID 약 60,000
--   최근 3개월(2026-09 ~ 11) 주문 약 130,000
--   fk_broken 0

SELECT 'users' AS t, COUNT(*) AS cnt FROM users
UNION ALL SELECT 'orders',     COUNT(*) FROM orders
UNION ALL SELECT 'inventory',  COUNT(*) FROM inventory;

SELECT status, COUNT(*) AS cnt FROM orders GROUP BY status ORDER BY cnt DESC;

SELECT COUNT(*) AS fk_broken
FROM orders o LEFT JOIN users u ON u.user_id = o.user_id
WHERE u.user_id IS NULL;
```

`fk_broken`이 0이 아니면 적재 중 외래 키 검사가 꺼진 채로 뭔가 어긋났다는 뜻이다. 대량 적재를 위해 `foreign_key_checks = 0`(MySQL)을 쓰기 때문에, 이 확인은 선택이 아니라 필수다.

---

## 6. 실측: 390배는 어떻게 나왔나

이 랩에서 가장 중요한 실습은 복합 인덱스다. 주인공 쿼리는 관리자 화면의 "최근 결제 50건"이다.

```sql
EXPLAIN (ANALYZE, BUFFERS, COSTS OFF)
SELECT order_id, order_no, total_amount, created_at
FROM orders
WHERE status = 'PAID'
  AND created_at >= '2026-09-01'
ORDER BY created_at DESC
LIMIT 50;
```

인덱스가 `ix_orders_user_id` 하나뿐인 상태에서는 정렬을 위해 결국 전체를 읽는다. `Rows Removed by Filter`가 **474,837**, 돌려준 행은 50. 걸린 시간 50.1ms다. 여기에 `(status, created_at)` 복합 인덱스를 만들면 같은 쿼리가 **0.129ms**가 된다. 약 390배다.

| 실습 | 읽은 행 | 돌려준 행 | 개선 전 | 개선 후 | 배수 |
|---|---|---|---|---|---|
| 관리자 목록 (복합 인덱스) | 474,837 버림 | 50 | 50.1ms | 0.129ms | **약 390배** |
| 조인 + 컬럼 함수 | 497,081 버림 | 2,919 | 51.8ms | 3.0ms | 17배 |
| 앞 와일드카드 LIKE | 190,047 버림 | 9,953 | 20.1ms | 5.4ms | 3.7배 |
| OR 조건 | 448,300 버림 | 51,700 | 42.6ms | 15.3ms | 2.8배 |
| 부정 조건 | 449,927 | 449,927 | 65.5ms | 14.4ms | 4.5배 |
| 콜레이션 불일치 | 200,000 버림 | 0 | 13.5ms | 0.019ms | 700배 |

측정 환경은 PostgreSQL 16.2, `work_mem` 32MB, 병렬 실행 끔, 캐시 웜 상태다. MySQL 8.0은 병렬 실행이 없어서 같은 쿼리가 더 느리게 나오는 경향이 있으니, 숫자보다 **읽은 행 수**를 기준으로 설명하는 편이 안전하다.

여기서 반드시 같이 보여줘야 하는 숫자가 하나 더 있다. 같은 랩에서 주문 2만 건을 넣어 보면, 인덱스가 없을 때 29ms이던 적재가 인덱스 4개를 건 뒤 **138ms**가 된다. 4.7배 느려진 것이다. 인덱스는 읽기를 사고 쓰기를 파는 거래라는 사실을, 이 랩은 두 숫자로 동시에 보여준다.

{{diagram:assets/diagrams/04-index-before-after.svg|그림 1. 6개 실습의 실행 시간(세로축 로그 눈금)과, 인덱스가 공짜가 아니라는 두 숫자.}}

---

## 7. 데드락은 '말로' 설명할 수 없다

락 대기와 데드락은 그림으로 설명하면 다들 고개를 끄덕이지만, 두 터미널을 나란히 열어 놓고 실제로 멈추는 것을 보면 반응이 다르다. 그래서 두 세션 스크립트를 주석으로 나란히 적어 두었다.

```sql
-- [세션 A]                                [세션 B] (1초 뒤)
BEGIN;                                     BEGIN;
UPDATE inventory SET stock_qty = stock_qty - 1
  WHERE item_id = 1;                       UPDATE inventory SET stock_qty = stock_qty - 1
                                             WHERE item_id = 2;
SELECT pg_sleep(3);
UPDATE inventory SET stock_qty = stock_qty - 1
  WHERE item_id = 2;                       UPDATE inventory SET stock_qty = stock_qty - 1
COMMIT;                                      WHERE item_id = 1;
                                           COMMIT;   -- ← 여기서 한쪽이 죽는다
```

두 트랜잭션이 재고를 **반대 순서로** 잡으면 교착이 생긴다. PostgreSQL은 `ERROR: deadlock detected`와 함께 `DETAIL: Process ... waits for ShareLock on transaction ...; blocked by process ...`를 남기고 한쪽을 희생시킨다. MySQL은 `ERROR 1213 (40001): Deadlock found when trying to get lock`이다.

관측은 각 DBMS의 뷰로 한다. MySQL은 `performance_schema.data_lock_waits`와 `sys.innodb_lock_waits`, PostgreSQL은 `pg_locks`와 `pg_stat_activity`다. 원인을 본 뒤에는 반드시 원복한다.

```sql
UPDATE inventory SET stock_qty = stock_qty + 1 WHERE item_id IN (1, 2);
```

데드락은 "재시도하면 되는 에러"로만 배우면 절반이다. 랩에서는 **죽은 쪽이 어느 세션인지, 로그에 무엇이 남는지, 애플리케이션이 어떻게 재시도해야 하는지**까지 이어서 다룬다.

---

## 8. 검증한 것과, 아직 못 한 것

이 키트에서 가장 신경 쓴 부분은 "됐다"고 말하는 범위를 정확히 지키는 것이다.

- **PostgreSQL 16.2**: Docker로 실제 서버를 띄워 PART 2의 89문장을 전부 실행했다. 의도된 2건(형변환 에러 데모, 이 환경에 `pg_stat_statements` 확장이 없는 것)을 빼고 오류 0건. 데드락도 두 세션으로 실제 재현해 로그까지 확인했다.
- **MySQL 8.0**: 이 환경에는 서버가 없어 **실행 검증을 하지 못했다.** 대신 파서로 98문장의 문법 검사만 통과시켰고, 스크립트 헤더에도 "촬영·수강 전에 본인 환경에서 §1~§4를 한 번 돌려 숫자를 확인하세요"라고 적어 두었다.

이 구분을 흐리면 안 된다. "테스트했습니다"라고 써 놓고 실제로는 문법만 확인한 스크립트는, 수강생의 첫날을 망치는 스크립트다.

---

## 9. 만들면서 배운 것

**랜덤 데이터는 튜닝 실습이 안 된다.** 편향이 없으면 옵티마이저가 늘 정답을 고르고, 학생은 "인덱스가 중요하다"는 말을 듣고도 왜 중요한지 못 느낀다. 실습 데이터의 품질은 행 수가 아니라 **선택도의 분포**로 결정된다.

**초기화 경로가 없는 랩은 세 번째 실습에서 무너진다.** 실습 중에 만든 인덱스를 지우지 않으면, 그다음 강의의 "개선 전" 숫자가 달라진다. 그래서 §5-7에 원상복구 블록을 두고, 스크립트를 다시 실행하면 인덱스까지 깨끗해지도록 만들었다.

**시간보다 읽은 행 수를 봐야 한다.** 캐시가 따뜻한지에 따라 같은 쿼리가 3배까지 차이 난다. 반면 `Rows Removed by Filter`는 거의 변하지 않는다. 실습생이 숫자에 혼란을 겪지 않으려면 처음부터 "읽은 행"을 기준으로 말해야 한다.

**스크립트는 한 파일이어야 한다.** 두 파일로 나누는 순간 절반은 첫 파일만 실행하고 질문한다. 헤더의 `sed` 명령 한 줄로 필요한 PART만 잘라 쓰게 만든 이유다.

```bash
sed -n '/^-- ## PART 2 START/,/^-- ## PART 2 END/p' 00_실습용_더미DB_생성스크립트.sql \
  | docker exec -i tuning-pg psql -U postgres -d tuning_lab
```

---

## 10. 다음에 붙일 것

- **100만 건 프로파일**: `SET @ORDERS = 1000000` 한 줄로 커진다. 대량 삭제와 요약 테이블 실습은 이 규모에서 해야 의미가 있다.
- **파티셔닝 실습**: `orders`를 월 단위로 나누고 프루닝이 계획에 어떻게 나타나는지 비교.
- **MySQL 실행 검증 자동화**: Docker Compose에 두 DBMS를 띄우고 같은 스크립트를 돌려 결과 행 수를 비교하는 CI를 붙이면, "문법만 통과"라는 단서를 지울 수 있다.

재현 가능한 랩을 만들어 두면, 재현 가능한 진단이 따라온다. 장애 대응을 가르칠 때 필요한 것은 멋진 사례가 아니라 **같은 상황을 다시 만드는 능력**이다.

---

*이 랩의 실습 SQL은 장애 대응과 인덱스 설계 순서를 함께 묶어 정리해 두었습니다. 질문이나 "우리 시스템은 이렇게 다르다"는 사례가 있으면 알려 주세요. 다음 실습에 반영하겠습니다.*
