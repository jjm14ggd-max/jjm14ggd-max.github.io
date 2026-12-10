---
title: "MySQL InnoDB REPEATABLE READ에서 왜 없는 행에도 락이 걸릴까 — Gap Lock · Next-Key Lock과 데드락 로그 4단 해부"
date: 2026-12-11
series: "연구노트 10 · MySQL InnoDB 실측"
tags: [MySQL, InnoDB, 락, 데드락, DBA]
summary: "행이 3개뿐인 테이블에서 데드락이 났다. MySQL 8.0.43에서 세션 2~3개를 교차 실행해 performance_schema.data_locks의 행을 직접 세어, 없는 행 조회가 왜 다음 레코드 앞 갭을 잠그는지, 갭 락이 서로 호환되면서 Insert Intention과는 충돌해 '조회 0건 데드락'을 만드는 이유를 재현했다. ON DUPLICATE KEY UPDATE·FK 부모-자식·인덱스 없는 조건의 데드락 3종 실제 로그와 4단 해부법, 락 4,009개를 20개로 줄인 인덱스 실측, READ COMMITTED 전환의 조건(binlog_format=ROW)과 대가까지."
cards: [assets/2026-12-11-innodb-lock/01.png, assets/2026-12-11-innodb-lock/02.png, assets/2026-12-11-innodb-lock/03.png, assets/2026-12-11-innodb-lock/04.png, assets/2026-12-11-innodb-lock/05.png]
source: "2026-12-11_innodb-gap-lock-데드락-게시본.md"
---

> **연구노트 10 · MySQL 8.0 InnoDB · 락과 동시성**
> 환경: MySQL **8.0.43** Community, 단일 인스턴스 (InnoDB 전용, `innodb_buffer_pool_size=256M`, page 16KB, `innodb_autoinc_lock_mode=2`, `log_bin=ON`·`binlog_format=ROW`, 기본 격리수준 REPEATABLE READ)
> 실측: 세션 2~3개를 파이썬(pymysql) 스레드로 교차 실행해 `performance_schema.data_locks`·`data_lock_waits`의 **행 수를 직접 세었고**, 발생한 데드락은 `SHOW ENGINE INNODB STATUS`의 `LATEST DETECTED DEADLOCK` 원문을 그대로 옮겼다
> 읽은 것: MySQL 8.0 Reference Manual — InnoDB Locking, Transaction Isolation Levels, InnoDB Deadlocks, FOREIGN KEY Constraints, `performance_schema` 락 테이블, `sys.innodb_lock_waits` 정의
> 결론부터: InnoDB의 락은 **행이 아니라 인덱스 레코드와 그 사이의 갭**에 걸린다. 그래서 없는 행을 조회해도 다음 레코드 앞의 갭이 잠기고, 그 갭을 서로 잡은 두 트랜잭션이 각자 INSERT를 시도하면 **조회 결과가 0건인데도 데드락**이 난다.

---

## 0. 이 글의 실측 범위

| 구분 | 이 글에서 |
|---|---|
| MySQL 8.0.43 동작·락 개수 | **직접 측정.** 로컬 단일 인스턴스, 테이블 4,000행 / 200,000행 규모 |
| 데드락 로그 | **실제 발생 로그 발췌** (시각·트랜잭션 id까지 그대로) |
| 5.7 이하의 동작 차이 | **문서 기준**으로만 서술 |
| 운영 규모(수천만 행)의 락 수·지연 | 이 환경에서 측정하지 않았다. 락 개수가 **스캔한 행 수에 비례**한다는 구조만 설명한다 |
| 성능 개선 수치(ms) | 이 글에는 없다. 락의 **개수와 범위**만 다룬다 |

측정값을 지어내면 면접 첫 질문에서 무너진다. "내가 잰 것"과 "문서에 있는 것"을 끝까지 구분해서 쓴다.

---

## 1. 사건 — 재고 행이 없는데 UPDATE가 멈췄다

금요일 저녁, 재고 동기화 배치와 관리자 화면이 같은 테이블을 동시에 건드렸다. 배치는 외부 채널에서 받은 재고를 `INSERT ... ON DUPLICATE KEY UPDATE`로 밀어 넣고, 관리자는 특정 SKU 재고를 손으로 고친다.

증상은 세 가지였다.

1. 관리자 화면 저장이 **50초 뒤** `Lock wait timeout exceeded`(1205)로 실패
2. 배치 로그에 **`Deadlock found when trying to get lock; try restarting transaction`**(1213)이 산발적으로 섞임
3. 그런데 `SHOW ENGINE INNODB STATUS`의 데드락 로그에 찍힌 테이블은 **행이 3개뿐**인 설정 테이블

세 번째가 이상했다. 행이 3개인 테이블에서 교착이 날 만큼 트래픽이 없었다. 그리고 더 이상한 것: 관리자 화면이 저장하려던 SKU는 **아직 테이블에 없는 신규 SKU**였다. 없는 행을 UPDATE하는데 락 대기가 걸린다는 뜻이다.

원인은 InnoDB가 락을 **행에 걸지 않는다**는 데 있었다. InnoDB는 인덱스의 **레코드**와, 레코드와 레코드 **사이의 공간(갭)** 에 락을 건다. 없는 행을 찾는 조회는 "없음"을 확인한 위치, 즉 **다음 레코드 바로 앞의 갭**을 잠근다. 그리고 그 갭은 다른 트랜잭션이 INSERT하려는 자리와 정확히 겹친다.

이 글은 그 메커니즘을 순서대로 해부한다.

1. 락 4종이 각각 무엇을 잠그는가
2. 없는 행에 락이 걸리는 것을 `data_locks`로 확인하는 법
3. 실무에서 가장 자주 터지는 3가지 데드락을 **직접 재현**한 기록
4. `LATEST DETECTED DEADLOCK`을 4단으로 읽는 법
5. READ COMMITTED로 바꿀 때의 조건과, 애플리케이션 쪽 재시도·락 순서 체크리스트

---

## 2. 락 4종 — 무엇을 잠그는가

| 락 | 잠그는 대상 | 걸리는 시점 | `data_locks` 표기 예 | 핵심 성질 |
|---|---|---|---|---|
| Record Lock | 인덱스 레코드 1개 | 유니크 인덱스 **동등 조건**으로 존재하는 행을 잠글 때 | `X,REC_NOT_GAP` | 갭은 잠그지 않는다 |
| Gap Lock | 두 레코드 **사이** (또는 첫/마지막 레코드 바깥) | 범위 조건, 존재하지 않는 행 조회, 보조 인덱스 스캔 | `X,GAP` | **락 자체는 서로 호환된다** (아래) |
| Next-Key Lock | 레코드 + 그 **앞 갭** | REPEATABLE READ의 기본 범위 락 | `X` (모드에 GAP 표기가 없음) | Record + Gap 의 합성 |
| Insert Intention | INSERT가 들어갈 **갭의 의사 표시** | INSERT 직전 | `X,GAP,INSERT_INTENTION` | **갭 락과 충돌한다** |

### 2.1 호환성 — "갭 락끼리는 싸우지 않는다"

| 요청 \ 보유 | Record X | Gap X | Insert Intention |
|---|---|---|---|
| Record X | 충돌 | 충돌 | 충돌 |
| Gap X | 충돌 | **호환** | **충돌** |
| Insert Intention | 충돌 | **충돌** | 호환 |

이 표의 두 줄이 이 글 전체의 원인이다.

- **갭 락끼리는 호환**이다. 두 트랜잭션이 같은 갭을 동시에 잠글 수 있다. (실측: 같은 갭에 `X,GAP` 두 개가 동시에 `GRANTED`로 붙었다 — 7절)
- 그런데 **갭 락과 Insert Intention은 충돌**한다. 그래서 갭을 잡은 트랜잭션이 커밋하기 전에는 그 갭에 INSERT가 들어가지 못한다.
- 두 트랜잭션이 **같은 갭을 나눠 잡고 각자 그 갭에 INSERT를 시도**하면, 서로의 Insert Intention이 상대의 갭 락에 막힌다. 행이 하나도 없어도 사이클이 완성된다.

### 2.2 어디서 갭 락이 켜지고 꺼지나

| 조건 | Record | Gap |
|---|---|---|
| REPEATABLE READ / SERIALIZABLE | O | **O** |
| READ COMMITTED / READ UNCOMMITTED | O | X (단, FK 검사와 중복키 검사는 예외적으로 사용) |
| 유니크 인덱스 **동등 조건**, 행 존재 | O | X |
| 유니크 인덱스 **동등 조건**, 행 없음 | X | **O** |
| 보조 인덱스 범위 조건 | O | **O** (Next-Key) |
| **일반 `SELECT` (비잠금 읽기)** | X | X — MVCC 스냅샷으로 읽는다 |

마지막 줄이 중요하다. 평범한 `SELECT`는 락을 잡지 않는다. 갭 락은 `SELECT ... FOR UPDATE`, `FOR SHARE`, 그리고 DML(UPDATE/DELETE)에서만 등장한다. "SELECT는 안 잠기는데 왜 UPDATE는 잠기나"의 답이 여기 있다.

---

## 3. 실측 1 — 없는 행을 조회했더니 갭이 잠겼다

```sql
CREATE TABLE t_gap (
  id INT PRIMARY KEY,
  k  INT NOT NULL,
  v  INT,
  KEY idx_v (v)
) ENGINE=InnoDB;

INSERT INTO t_gap VALUES (1,1,10),(5,1,50),(10,1,100);
```

여기서 `id=3`은 없다. 없는 행을 잠금 조회한다.

```sql
-- 세션 A
BEGIN;
SELECT * FROM t_gap WHERE id=3 FOR UPDATE;   -- 0 rows
```

`performance_schema.data_locks`를 보면 이렇다.

| ENGINE_TRANSACTION_ID | INDEX_NAME | LOCK_TYPE | LOCK_MODE | LOCK_STATUS | LOCK_DATA |
|---|---|---|---|---|---|
| 5926 | NULL | TABLE | IX | GRANTED | NULL |
| 5926 | PRIMARY | RECORD | **X,GAP** | GRANTED | **5** |

읽는 법은 이렇다.

- `LOCK_DATA = 5` — 잠긴 것은 5번 행이 아니라, **5번 레코드 앞의 갭**이다. `LOCK_MODE`에 `REC_NOT_GAP`이 없고 `GAP`만 있으니 레코드 자체는 잠기지 않았다.
- 그래서 5번 행은 여전히 다른 트랜잭션이 읽고 쓸 수 있다. 잠긴 것은 "id가 1과 5 사이인 아무 값"이다.
- 3번이라는 값은 그 갭 안에 있으므로, 3번을 INSERT하려는 시도는 이 락에 걸린다.

실제로 걸리는지 확인했다. 세션 B가 `INSERT INTO t_gap VALUES (3,1,30)`을 실행하면,

| ENGINE_TRANSACTION_ID | INDEX_NAME | LOCK_MODE | LOCK_STATUS | LOCK_DATA |
|---|---|---|---|---|
| 5926 | PRIMARY | X,GAP | GRANTED | 5 |
| 5927 | PRIMARY | **X,GAP,INSERT_INTENTION** | **WAITING** | 5 |

`data_lock_waits`에도 대기 1건이 잡힌다(요청 5927 → 차단 5926). 세션 A가 커밋하자 INSERT는 통과했고, 커밋 직후 `data_locks`는 **0행**이 됐다. `data_locks`는 현재 유효한 락만 보여 준다. 지나간 락의 이력은 없다.

### 3.1 범위 조회는 다음 레코드까지 잡는다

```sql
-- 세션 A
SELECT * FROM t_gap WHERE v BETWEEN 10 AND 50 FOR UPDATE;   -- 2 rows
```

| INDEX_NAME | LOCK_MODE | LOCK_DATA | 해석 |
|---|---|---|---|
| PRIMARY | X,REC_NOT_GAP | 1 | v=10 행 |
| PRIMARY | X,REC_NOT_GAP | 5 | v=50 행 |
| idx_v | X | 10, 1 | 보조 인덱스 첫 레코드 + 앞 갭 |
| idx_v | X | 50, 5 | 보조 인덱스 두 번째 레코드 + 앞 갭 |
| idx_v | X | **100, 10** | **조건 밖 레코드** — 50 뒤 갭을 닫기 위해 |

2행을 조회했는데 보조 인덱스 레코드는 **3개**가 잠겼다. 세 번째(100)는 조건에 맞지 않지만, "50 다음 갭"을 닫으려면 다음 레코드까지 가야 하기 때문이다. 이게 Next-Key Lock의 실체다.

같은 이유로 **최대값보다 큰 빈 범위**를 조회하면:

```sql
SELECT * FROM t_gap WHERE id BETWEEN 20 AND 30 FOR UPDATE;   -- 0 rows (최대 id는 10)
```

| INDEX_NAME | LOCK_MODE | LOCK_DATA |
|---|---|---|
| PRIMARY | X | **supremum pseudo-record** |

`supremum`은 인덱스의 마지막 레코드 뒤를 뜻하는 가상 레코드다. 즉 **그 테이블의 최대 id보다 큰 모든 값**이 잠긴다. "없는 번호 하나 확인하려고 `SELECT` 했는데, 그 뒤로 들어오는 신규 INSERT가 전부 막히는" 상황이 이렇게 만들어진다.

범위가 최대값 **아래**에 있으면 그 앞 레코드의 갭만 잠긴다.

```sql
SELECT * FROM t_gap WHERE id BETWEEN 6 AND 9 FOR UPDATE;   -- 0 rows
-- PRIMARY | X,GAP | 10      ← 10번 레코드 앞 갭만
```

같은 0행 조회라도 **범위가 어디에 있느냐에 따라 잠기는 공간이 supremum(사실상 끝까지)과 갭 하나로 갈린다.** 신규 키가 계속 커지는 테이블(주문번호·로그 id)에서 "최대값보다 큰 값"을 조회하는 코드가 특히 위험한 이유다.

참고로 **평범한 `SELECT`는 이 모든 것과 무관**하다. 같은 테이블에서 `SELECT * FROM t_gap WHERE id=3`, `SELECT * FROM t_gap WHERE v BETWEEN 10 AND 50`을 실행한 뒤 `data_locks`를 세어 보니 **0건**이었다. 락은 `FOR UPDATE`·`FOR SHARE`·DML에서만 생긴다.

### 3.2 READ COMMITTED에서는 갭이 사라진다

| 격리수준 | `WHERE id=3 FOR UPDATE` (0 rows) | `WHERE v BETWEEN 10 AND 50` (2 rows) |
|---|---|---|
| REPEATABLE READ | `X,GAP` 1건 (+테이블 IX) | `idx_v` 3건 + PK 2건 |
| READ COMMITTED | **레코드 락 없음** (+테이블 IX) | `idx_v` **2건** + PK 2건 (`REC_NOT_GAP`) |

READ COMMITTED에서는 갭 락이 꺼지므로 없는 행 조회는 아무것도 잠그지 않고, 범위 조회도 조건에 맞는 레코드만 잠근다(10, 50 두 건).

---

## 4. 실측 2 — 데드락 1: `INSERT ... ON DUPLICATE KEY UPDATE`

### 4.1 준비

```sql
CREATE TABLE t_ilm (
  id INT PRIMARY KEY,
  uk INT NOT NULL,
  v  INT NOT NULL,
  UNIQUE KEY uq_uk (uk)
) ENGINE=InnoDB;

INSERT INTO t_ilm VALUES (1,1,0),(5,5,0),(9,9,0);
```

`uk`가 보조 유니크 인덱스다. 이 한 줄이 함정이다.

### 4.2 재현

| 시각 | 세션 A | 세션 B |
|---|---|---|
| T0 | `BEGIN;` | |
| T1 | `INSERT INTO t_ilm VALUES (3,1,0) ON DUPLICATE KEY UPDATE v=v+1;` — 성공 | |
| T2 | | `INSERT INTO t_ilm VALUES (7,1,0) ON DUPLICATE KEY UPDATE v=v+1;` — **대기** |
| T3 | `INSERT INTO t_ilm VALUES (7,4,0) ON DUPLICATE KEY UPDATE v=v+1;` — **대기** | |
| T4 | | **1213 데드락, B 롤백** |

T1 시점의 락 상태를 데이터로 보면 메커니즘이 보인다.

| 트랜잭션 | INDEX_NAME | LOCK_MODE | LOCK_STATUS | LOCK_DATA |
|---|---|---|---|---|
| A (6950) | PRIMARY | X,REC_NOT_GAP | GRANTED | 1 |
| A (6950) | **uq_uk** | **X** | GRANTED | **1, 1** |
| A (6950) | PRIMARY | X,GAP | GRANTED | 5 |
| B (6951) | uq_uk | X | **WAITING** | 1, 1 |

이렇게 읽힌다.

1. A가 `(3,1,0)`을 넣으려다 `uk=1`이 이미 있어 **중복키 경로**로 갔다. InnoDB는 먼저 PK 3을 넣었다가 되돌리고, 중복을 확인한 **기존 행(PK 1)** 에 X 락과, `uq_uk(1)` 엔트리에 X 락을 잡았다. 되돌린 PK 3 자리의 갭(= PK 5 앞)도 락이 남았다.
2. B는 `(7,1,0)`을 넣으려다 같은 `uk=1`을 만났다. B는 **자기 PK 7은 이미 잡은 상태**로, 중복 확인을 하려고 `uq_uk(1)`에 락을 요청하며 대기한다.
3. A가 `(7,4,0)`을 넣으려는데 PK 7은 B가 잡고 있다. A는 B를 기다리고, B는 A를 기다린다. **사이클 완성.**

### 4.3 실제 로그

발생한 로그를 그대로 옮긴다. `lab`은 재현용 로컬 스키마 이름이다(일부 빈 줄만 정리).

```
LATEST DETECTED DEADLOCK
------------------------
2026-12-11 02:13:49 139871196780224
*** (1) TRANSACTION:
TRANSACTION 6951, ACTIVE 1 sec inserting
mysql tables in use 1, locked 1
LOCK WAIT 3 lock struct(s), heap size 1128, 2 row lock(s), undo log entries 1
MySQL thread id 14, OS thread handle 139872389658304, query id 24 localhost root update
INSERT INTO t_ilm VALUES (7,1,0) ON DUPLICATE KEY UPDATE v=v+1

*** (1) HOLDS THE LOCK(S):
RECORD LOCKS space id 5 page no 4 n bits 72 index PRIMARY of table `lab`.`t_ilm` trx id 6951 lock_mode X locks rec but not gap
Record lock, heap no 5 PHYSICAL RECORD: n_fields 5; compact format; info bits 0
 0: len 4; hex 80000007; asc     ;;
 1: len 6; hex 000000001b27; asc      ';;
 2: len 7; hex 810000010f0110; asc        ;;
 3: len 4; hex 80000001; asc     ;;
 4: len 4; hex 80000000; asc     ;;

*** (1) WAITING FOR THIS LOCK TO BE GRANTED:
RECORD LOCKS space id 5 page no 5 n bits 72 index uq_uk of table `lab`.`t_ilm` trx id 6951 lock_mode X waiting
Record lock, heap no 2 PHYSICAL RECORD: n_fields 2; compact format; info bits 0
 0: len 4; hex 80000001; asc     ;;
 1: len 4; hex 80000001; asc     ;;

*** (2) TRANSACTION:
TRANSACTION 6950, ACTIVE 1 sec inserting
mysql tables in use 1, locked 1
LOCK WAIT 5 lock struct(s), heap size 1128, 4 row lock(s), undo log entries 1
MySQL thread id 13, OS thread handle 139872390715072, query id 31 localhost root update
INSERT INTO t_ilm VALUES (7,4,0) ON DUPLICATE KEY UPDATE v=v+1

*** (2) HOLDS THE LOCK(S):
RECORD LOCKS space id 5 page no 5 n bits 72 index uq_uk of table `lab`.`t_ilm` trx id 6950 lock_mode X
Record lock, heap no 2 PHYSICAL RECORD: n_fields 2; compact format; info bits 0
 0: len 4; hex 80000001; asc     ;;
 1: len 4; hex 80000001; asc     ;;

*** (2) WAITING FOR THIS LOCK TO BE GRANTED:
RECORD LOCKS space id 5 page no 4 n bits 72 index PRIMARY of table `lab`.`t_ilm` trx id 6950 lock_mode X locks rec but not gap waiting
Record lock, heap no 5 PHYSICAL RECORD: n_fields 5; compact format; info bits 0
 0: len 4; hex 80000007; asc     ;;
 1: len 6; hex 000000001b27; asc      ';;
 2: len 7; hex 810000010f0110; asc        ;;
 3: len 4; hex 80000001; asc     ;;
 4: len 4; hex 80000000; asc     ;;

*** WE ROLL BACK TRANSACTION (1)
```

헥스값을 값으로 옮기면 이렇다. InnoDB는 정수를 **부호 비트를 뒤집어** 저장하므로, 앞 바이트 `80`은 "양수"를 뜻하고 나머지 바이트가 값이다.

| 레코드 | 필드 | hex | 실제 값 |
|---|---|---|---|
| PK 레코드 | 0 (PK) | `80000007` | **7** |
| PK 레코드 | 3 | `80000001` | **1** (uk) |
| PK 레코드 | 4 | `80000000` | **0** (v) |
| uq_uk 레코드 | 0, 1 | `80000001`, `80000001` | **uk=1, PK=1** |

즉 (1)은 **PK 7**을 쥐고 **uk 1**을 기다리고, (2)는 **uk 1**을 쥐고 **PK 7**을 기다린다.

### 4.4 왜 이 패턴이 위험한가

`ON DUPLICATE KEY UPDATE`는 **한 문장 안에서** 세 가지를 한다.

1. PK에 INSERT 시도 (X 락)
2. 유니크 인덱스마다 중복 확인 (S/X 락)
3. 중복이면 기존 행 UPDATE (X 락)

즉 한 문장이 **여러 인덱스에 락을 순서대로** 잡는다. 두 세션이 같은 유니크 키 집합을 다른 순서로 만나면 2절의 호환성 표에 따라 사이클이 만들어진다. 애플리케이션 코드에는 "한 줄 upsert"로 보이지만, InnoDB 안에서는 다중 인덱스 락 시퀀스다.

### 4.5 대응

| 방법 | 내용 | 주의 |
|---|---|---|
| 유니크 키 단일화 | 업무상 정말 유일해야 하는 키만 남긴다 | 스키마 변경 필요, 대개 가장 효과적 |
| 같은 순서로 처리 | 배치에서 유니크 키 기준으로 **정렬 후** 순차 처리 | 병렬 워커를 쓰면 무의미해진다 |
| 업무 단위 분할 | 같은 키 집합을 만지는 작업을 **한 워커**에 모은다 | 처리량은 큐로 확보 |
| 문장 분리 | `INSERT ... ON DUPLICATE` 대신 `UPDATE` 먼저 → 없으면 `INSERT` | 2문장이 되므로 재시도 설계 필요 |
| 재시도 | 1213은 **정상 종료 코드**로 취급하고 지수 백오프로 재시도 | 11절 |

---

## 5. 실측 3 — 데드락 2: 부모-자식 FK가 만드는 교착

### 5.1 자식 INSERT는 부모 행에 S 락을 잡는다

```sql
CREATE TABLE parent (id INT PRIMARY KEY, name VARCHAR(16)) ENGINE=InnoDB;
CREATE TABLE child (
  id INT AUTO_INCREMENT PRIMARY KEY,
  parent_id INT NOT NULL,
  memo VARCHAR(16),
  CONSTRAINT fk_child_parent FOREIGN KEY (parent_id) REFERENCES parent(id)
) ENGINE=InnoDB;
```

세션 A가 자식을 하나 넣으면,

| OBJECT_NAME | INDEX_NAME | LOCK_TYPE | LOCK_MODE | LOCK_DATA |
|---|---|---|---|---|
| child | NULL | TABLE | IX | NULL |
| **parent** | NULL | TABLE | **IS** | NULL |
| **parent** | PRIMARY | RECORD | **S,REC_NOT_GAP** | **1** |

자식 행을 넣었을 뿐인데 **부모 행에 S 락**이 붙는다. FK 무결성을 확인하려면 부모 행이 사라지지 않는다는 것을 보장해야 하기 때문이다. 그 상태에서 다른 세션이 `UPDATE parent SET name='zz' WHERE id=1`을 실행하면,

- `data_lock_waits`에 대기 1건 (요청 → 차단)
- 부모 UPDATE는 자식 트랜잭션이 **커밋할 때까지** 기다린다

즉 "자식 INSERT 후 커밋을 미루는 트랜잭션"은 **부모 테이블의 그 행을 인질로 잡는다.** 실무에서 부모 테이블(코드/설정 테이블)이 이유 없이 잠기는 전형적인 모양이다.

### 5.2 교차하면 데드락

| 시각 | 세션 A | 세션 B |
|---|---|---|
| T0 | `BEGIN;` | `BEGIN;` |
| T1 | `INSERT INTO child (parent_id,memo) VALUES (1,'p1');` → parent 1에 S | |
| T2 | | `INSERT INTO child (parent_id,memo) VALUES (2,'p2');` → parent 2에 S |
| T3 | `UPDATE parent SET name='a2' WHERE id=2;` → **대기** | |
| T4 | | `UPDATE parent SET name='b2' WHERE id=1;` → **1213, B 롤백** |

실제 로그의 핵심부를 그대로 옮긴다(일부 빈 줄만 정리).

```
LATEST DETECTED DEADLOCK
------------------------
2026-12-11 02:14:18 140337745995456
*** (1) TRANSACTION:
TRANSACTION 8057, ACTIVE 1 sec starting index read
mysql tables in use 1, locked 1
LOCK WAIT 5 lock struct(s), heap size 1128, 2 row lock(s), undo log entries 1
MySQL thread id 47, OS thread handle 140338934888128, query id 127 localhost root updating
UPDATE parent SET name='a2' WHERE id=2

*** (1) HOLDS THE LOCK(S):
RECORD LOCKS space id 9 page no 4 n bits 72 index PRIMARY of table `lab`.`parent` trx id 8057 lock mode S locks rec but not gap
Record lock, heap no 5 PHYSICAL RECORD: n_fields 4; compact format; info bits 0
 0: len 4; hex 80000001; asc     ;;
 1: len 6; hex 000000001f58; asc      X;;
 2: len 7; hex 82000000920110; asc        ;;
 3: len 1; hex 61; asc a;;

*** (1) WAITING FOR THIS LOCK TO BE GRANTED:
RECORD LOCKS space id 9 page no 4 n bits 72 index PRIMARY of table `lab`.`parent` trx id 8057 lock_mode X locks rec but not gap waiting
Record lock, heap no 3 PHYSICAL RECORD: n_fields 4; compact format; info bits 0
 0: len 4; hex 80000002; asc     ;;
 1: len 6; hex 000000001f58; asc      X;;
 2: len 7; hex 8200000092011d; asc        ;;
 3: len 1; hex 62; asc b;;

*** (2) TRANSACTION:
TRANSACTION 8058, ACTIVE 1 sec starting index read
mysql tables in use 1, locked 1
LOCK WAIT 5 lock struct(s), heap size 1128, 2 row lock(s), undo log entries 1
MySQL thread id 48, OS thread handle 140338933831360, query id 128 localhost root updating
UPDATE parent SET name='b2' WHERE id=1

*** (2) HOLDS THE LOCK(S):
RECORD LOCKS space id 9 page no 4 n bits 72 index PRIMARY of table `lab`.`parent` trx id 8058 lock mode S locks rec but not gap
Record lock, heap no 3 PHYSICAL RECORD: n_fields 4; compact format; info bits 0
 0: len 4; hex 80000002; asc     ;;
 1: len 6; hex 000000001f58; asc      X;;
 2: len 7; hex 8200000092011d; asc        ;;
 3: len 1; hex 62; asc b;;

*** (2) WAITING FOR THIS LOCK TO BE GRANTED:
RECORD LOCKS space id 9 page no 4 n bits 72 index PRIMARY of table `lab`.`parent` trx id 8058 lock_mode X locks rec but not gap waiting
Record lock, heap no 5 PHYSICAL RECORD: n_fields 4; compact format; info bits 0
 0: len 4; hex 80000001; asc     ;;
 1: len 6; hex 000000001f58; asc      X;;
 2: len 7; hex 82000000920110; asc        ;;
 3: len 1; hex 61; asc a;;

*** WE ROLL BACK TRANSACTION (2)
```

두 트랜잭션 모두 **S 락은 이미 갖고 있고 X 락만 기다리는** 모양이다.

| | HOLDS | WAITING |
|---|---|---|
| (1) `UPDATE ... id=2` | parent 1에 **S** (`hex 80000001`) | parent 2에 **X** (`hex 80000002`) |
| (2) `UPDATE ... id=1` | parent 2에 **S** (`hex 80000002`) | parent 1에 **X** (`hex 80000001`) |

S 락은 자식 INSERT가 남긴 FK 검사 흔적이다. 그 위에 X 락 승격이 서로를 향해 일어나면 그 자리에서 교착이다. 자식 INSERT와 부모 UPDATE를 같은 트랜잭션에서 섞는 코드(예: "자식 추가 후 부모 카운트 갱신")가 이 모양을 자주 만든다.

### 5.3 "FK 인덱스 누락" — 8.0에서는 자동 생성되고, 지울 수도 없다 (확인함)

교과서에는 "자식 테이블의 FK 컬럼에 인덱스가 없으면 부모 DELETE가 자식 전체를 스캔하며 락을 잡는다"고 나온다. 그런데 MySQL 8.0.43에서 **네 가지 경로로 직접 시도해 본 결과**, 인덱스가 없는 상태를 만들 수 없었다.

| 시도 | 결과 |
|---|---|
| `CREATE TABLE` 안에 `CONSTRAINT ... FOREIGN KEY`를 함께 정의 | `fk_child_parent` 인덱스 **자동 생성** |
| 인덱스 없이 만든 테이블에 `ALTER TABLE ... ADD CONSTRAINT` (`FOREIGN_KEY_CHECKS=0` 상태) | `fk_child_parent` **자동 생성** |
| 자식 컬럼이 `(memo, parent_id)`처럼 **복합 인덱스의 두 번째**로만 존재하는 상태에서 제약 추가 | 그 인덱스를 쓰지 않고 단일 컬럼 `fk_child_parent`를 **또 만든다** |
| 자동 생성된 인덱스를 `DROP INDEX` | **거부** — `ERROR 1553: Cannot drop index 'fk_child_parent': needed in a foreign key constraint` |

즉 8.0에서는 **FK를 만들면 쓸 수 있는 인덱스가 반드시 존재하고, 그 인덱스는 제약을 풀지 않고는 지울 수 없다.** 200,000행 자식 테이블에서 부모 행 하나를 지울 때 자식 쪽에 잡힌 락도 **2건**(테이블 IS + FK 인덱스 레코드 1건)뿐이었다. "부모 DELETE가 자식 전체를 잠근다"는 이 버전에서는 재현되지 않았다.

그래서 이 항목은 문장을 바꿔야 한다. 8.0에서 실제로 문제가 되는 것은 **인덱스가 없는 것**이 아니라 아래 세 가지다.

| 실제 문제 | 왜 |
|---|---|
| 자동 인덱스는 `(parent_id)` **단일 컬럼** | `WHERE parent_id=? AND created_at>?` 같은 조건에는 별도 복합 인덱스가 필요하다. 그러면 `parent_id`로 시작하는 인덱스가 **2개** 생긴다 |
| 중복 인덱스가 남는다 | 두 인덱스 모두 자식 INSERT마다 갱신된다. 쓰기 증폭만 늘고 읽기 이득은 없다 |
| 제약이 빠진 자식 테이블 | 덤프 복원·임시 적재로 FK 없이 돌리는 구간에는 제약도 인덱스도 없다. 그 구간에 부모 DELETE를 돌리면 스캔한다 |

게다가 8.0.43은 FK에 쓸 인덱스를 **하나로 유지**한다. 단일 컬럼 인덱스가 자동으로 생긴 뒤에 `(parent_id, created_at)` 복합 인덱스를 추가하면, **자동 인덱스가 알아서 사라진다.**

| 시점 | 자식 테이블 인덱스 |
|---|---|
| 제약 추가 직후 | `fk_child_parent(parent_id)`, `PRIMARY(id)` |
| `ADD INDEX idx_pid_created (parent_id, created_at)` 후 | `idx_pid_created(parent_id, created_at)`, `PRIMARY(id)` — **`fk_child_parent` 자동 제거** |

그래서 8.0에서 "FK 인덱스 누락"이나 "중복 FK 인덱스"를 스키마에서 찾기는 어렵다. 대신 실제로 확인할 것은 두 가지다.

1. **제약이 빠진 구간** — 덤프 복원·대량 적재로 FK 없이 돌리는 시간에 부모 DELETE/UPDATE를 돌리면 그때는 스캔한다.
2. **5.7에서 올린 스키마** — 버전을 올리며 인덱스가 어떻게 남았는지 한 번은 눈으로 본다.

아래 쿼리로 FK마다 **어떤 인덱스가 실제로 쓰이는지** 확인한다.

```sql
SELECT k.TABLE_NAME, k.CONSTRAINT_NAME, k.COLUMN_NAME,
       (SELECT GROUP_CONCAT(s.INDEX_NAME ORDER BY s.INDEX_NAME)
          FROM information_schema.STATISTICS s
         WHERE s.TABLE_SCHEMA = k.TABLE_SCHEMA
           AND s.TABLE_NAME   = k.TABLE_NAME
           AND s.COLUMN_NAME  = k.COLUMN_NAME
           AND s.SEQ_IN_INDEX = 1) AS usable_index
FROM information_schema.KEY_COLUMN_USAGE k
WHERE k.TABLE_SCHEMA = DATABASE()
  AND k.REFERENCED_TABLE_NAME IS NOT NULL;
```

이 환경에서의 실행 결과:

| TABLE_NAME | CONSTRAINT_NAME | COLUMN_NAME | usable_index |
|---|---|---|---|
| child | fk_child_parent | parent_id | `fk_child_parent` |

복합 인덱스를 추가한 뒤 같은 쿼리를 다시 돌리면 `usable_index`가 `idx_pid_created`로 바뀐다. **FK에 쓸 인덱스는 항상 정확히 하나**라는 것이 이 버전의 동작이다.

정리하면, **MySQL 8.0에서 "FK 인덱스 누락"은 재현되지 않는 교과서 항이다.** 이 버전에서 FK가 만드는 진짜 위험은 5.1·5.2절의 **부모 행 S 락과 교착**이다.

---

## 6. 실측 4 — 데드락 3: 인덱스 없는 조건의 UPDATE는 테이블을 잠근다

### 6.1 9행을 바꾸는데 4,008개 락

```sql
CREATE TABLE t_scan (
  id INT AUTO_INCREMENT PRIMARY KEY,
  st CHAR(1) NOT NULL,     -- 'Y' 9행, 'N' 3,991행
  v  INT NOT NULL,
  KEY idx_v (v)            -- st에는 인덱스 없음
) ENGINE=InnoDB;
-- 4,000행 적재 후
UPDATE t_scan SET v=v+1 WHERE st='Y';
```

| INDEX_NAME | LOCK_TYPE | LOCK_MODE | 락 개수 |
|---|---|---|---|
| PRIMARY | RECORD | X | **4,008** |
| NULL | TABLE | IX | 1 |
| **합계** | | | **4,009** |

4,000행 테이블에서 **9행을 바꾸는 UPDATE가 4,008개 레코드 락**을 잡았다(4,000행 전부와 슈프리멈이 잠혀 실제 락 레코드는 4,008건). 인덱스가 없으니 풀스캔했고, **스캔한 모든 행에 X 락**이 붙은 것이다. RR이므로 갭까지 붙어 사실상 테이블 전체가 잠긴다.

같은 UPDATE에 인덱스만 붙이면:

```sql
ALTER TABLE t_scan ADD INDEX idx_st (st);
UPDATE t_scan SET v=v+1 WHERE st='Y';
```

| INDEX_NAME | LOCK_MODE | 락 개수 |
|---|---|---|
| idx_st | X | 10 |
| PRIMARY | X,REC_NOT_GAP | 9 |
| NULL | IX | 1 |
| **합계** | | **20** |

**4,009 → 20.** 같은 결과를 내는 문장인데 잡는 락이 200분의 1로 줄었다. "인덱스는 조회를 빠르게 한다"는 말의 진짜 절반은 이쪽이다. **인덱스는 락의 범위를 줄인다.**

### 6.2 그 사이 다른 세션은 줄을 선다

A가 위 UPDATE를 커밋하지 않은 상태에서 B가 `UPDATE t_scan SET v=v+1 WHERE id=1`을 실행하면, `data_lock_waits`에 대기 1건이 잡힌다. B가 건드리는 행(id=1)은 `st='N'`이라 A의 조건(`st='Y'`)에 맞지도 않는데 말이다. **인덱스 없는 조건 하나가 무관한 행의 갱신까지 막는다.**

### 6.3 RR과 RC의 차이는 "몇 개"가 아니라 "어디까지"

| 격리수준 | idx_st | PRIMARY | 합계 |
|---|---|---|---|
| REPEATABLE READ | `X` 10건 | `X,REC_NOT_GAP` 9건 | **20** |
| READ COMMITTED | `X,REC_NOT_GAP` 9건 | `X,REC_NOT_GAP` 9건 | **19** |

인덱스가 있는 경우 차이는 1건(갭 1개)뿐이다. **RC로 바꿔도 인덱스 없는 풀스캔은 그대로 4,000행을 잠근다.** 격리수준을 바꾸는 것으로 성능 문제를 덮으려 하면 안 되는 이유다. 먼저 인덱스를 봐야 한다.

---

## 7. 실측 5 — "있나 확인하고 없으면 INSERT"가 만드는 교착

가장 흔한 코드 패턴이다.

```sql
-- 세션 A, B 동시에
BEGIN;
SELECT * FROM t_chk WHERE id=3 FOR UPDATE;   -- 없음 확인 (0 rows)
INSERT INTO t_chk VALUES (3,30);
COMMIT;
```

`SELECT ... FOR UPDATE`가 0행을 반환했으므로 "없으니 내가 넣으면 된다"고 판단한다. 하지만 3절에서 봤듯 그 조회는 **갭 락**을 잡았다. 측정 결과:

| 격리수준 | A의 `SELECT` 락 | B의 `SELECT` 락 | 결과 |
|---|---|---|---|
| REPEATABLE READ | `X,GAP` (lock_data 5) | `X,GAP` (lock_data 5) **동시 GRANTED** | A 성공 / B **1213 데드락** |
| READ COMMITTED | 레코드 락 없음 | 레코드 락 없음 | A 성공 / B **1062 중복키** (`Duplicate entry '3' for key 't_chk.PRIMARY'`) |

두 갭 락이 **호환**이라 둘 다 조회는 통과한다. 그다음 둘 다 INSERT를 시도하는 순간, 각자의 Insert Intention이 상대의 갭 락과 충돌해 사이클이 된다. 실제 로그에서 두 트랜잭션의 락 모드는 이랬다.

| 트랜잭션 | HOLDS | WAITING |
|---|---|---|
| (1) `INSERT INTO t_chk VALUES (3,30)` | `lock_mode X locks gap before rec` | `lock_mode X locks gap before rec insert intention waiting` |
| (2) 같은 INSERT | `lock_mode X locks gap before rec` | `lock_mode X locks gap before rec insert intention waiting` |

보유도 대기도 **모두 갭**이다. 레코드 락은 하나도 없는데 교착이 난 것이다.

### 7.1 RC로 바꾸면 데드락이 사라지는가 — 아니다, 에러가 바뀐다

| | RR | RC |
|---|---|---|
| 실패한 쪽이 받는 오류 | **1213** Deadlock found | **1062** Duplicate entry |
| 애플리케이션이 해야 할 일 | 트랜잭션 전체 재시도 | **중복키를 정상 흐름으로 처리** |

RC는 갭 락을 없애 교착을 줄이지만, "확인 후 삽입"의 경쟁 자체를 없애지는 않는다. 실패의 이름이 바뀔 뿐이다. **1062를 처리하지 않는 코드라면 RC 전환은 에러 메시지만 바꿔 놓는다.** 이 실측이 RC 전환 검토에서 가장 먼저 확인해야 할 지점이다.

---

## 8. `LATEST DETECTED DEADLOCK` 4단 해부

`SHOW ENGINE INNODB STATUS`의 데드락 섹션은 **네 덩어리**다. 순서대로 읽으면 "누가 무엇을 쥐고 무엇을 기다렸는가"가 바로 나온다.

### 8.1 네 덩어리

| 단 | 블록 | 읽는 것 | 판단 |
|---|---|---|---|
| **1단** | 헤더 `2026-12-11 02:13:49 139871196780224` | 발생 시각, 마지막 숫자는 내부 스레드 id | 다른 로그(애플리케이션·슬로우쿼리)와 시각으로 맞춘다 |
| **2단** | `*** (1) TRANSACTION:` ~ `query id ...` | 트랜잭션 id, 상태(`ACTIVE 1 sec inserting`), **잡은 락 수·undo 양**, **진행 중이던 SQL 원문** | 어떤 요청이 범인인지 여기서 정해진다. `inserting`/`updating`/`starting index read`가 단서 |
| **3단** | `HOLDS THE LOCK(S)` / `WAITING FOR THIS LOCK TO BE GRANTED` | 인덱스 이름, `lock_mode`, **`hex` 값** | 두 트랜잭션의 HOLDS와 WAITING을 이어 붙여 **사이클**을 그린다 |
| **4단** | `*** WE ROLL BACK TRANSACTION (n)` | 누가 죽었는지 | InnoDB는 **undo가 적은(작은) 트랜잭션**을 희생시킨다. 애플리케이션은 이걸 예측할 수 없다고 가정해야 한다 |

### 8.2 4단으로 읽는 예 (4절 로그)

1. **1단**: 02:13:49 발생.
2. **2단**: (1)은 `inserting` — `INSERT INTO t_ilm VALUES (7,1,0) ON DUPLICATE KEY UPDATE ...`. (2)는 같은 테이블 `(7,4,0)`.
3. **3단**: (1) HOLDS = `PRIMARY lock_mode X locks rec but not gap`, hex `80000007` = **PK 7**. (1) WAITING = `uq_uk ... X waiting`, hex `80000001` = **uk 1**.
   (2) HOLDS = `uq_uk X`, hex `80000001` = **uk 1**. (2) WAITING = `PRIMARY X ... waiting`, hex `80000007` = **PK 7**.
   → **B(1번)는 PK 7을 쥐고 uk 1을 기다린다. A(2번)는 uk 1을 쥐고 PK 7을 기다린다.** 완전한 사이클.
4. **4단**: `WE ROLL BACK TRANSACTION (1)` — **B**가 죽었다. B의 클라이언트가 1213을 받는다.

hex 해석은 4.3절 표를 참고한다. `n_fields 5`짜리 PK 레코드는 **필드 0이 PK, 필드 1·2가 트랜잭션 id(6바이트)와 롤포인터(7바이트), 필드 3부터가 나머지 사용자 컴럼**이다.

### 8.3 로그를 읽을 때의 함정 5개

| 함정 | 실체 | 대응 |
|---|---|---|
| `LATEST` 하나뿐이다 | 새 데드락이 나면 덮어쓴다 | `SET GLOBAL innodb_print_all_deadlocks=ON`으로 **에러 로그에 전부** 남긴다 |
| `hex`가 사람 값이 아니다 | 정수 7 → `80000007` | `80000000`을 빼고 읽거나, `data_locks`의 `LOCK_DATA`(사람이 읽는 값)와 대조 |
| 보조 인덱스 이름을 놓친다 | `index PRIMARY`만 보면 원인을 반씩 놓친다 | HOLDS/WAITING 양쪽의 **`index` 이름**을 반드시 같이 본다 |
| `TRANSACTION id`와 커넥션을 혼동 | 로그의 id는 InnoDB 트랜잭션 id | `performance_schema.data_locks.ENGINE_TRANSACTION_ID`로 조인해 `PROCESSLIST_ID`를 찾는다 |
| 발생 시점 이후 상태로 판단 | 로그는 **그 순간의 스냅샷** | 지금 상태는 `data_locks`·`INNODB_TRX`로 따로 본다 |

`innodb_print_all_deadlocks`는 기본 OFF였다(실측 `0`). 켜 두면 데드락이 에러 로그에 누적되어, "하루에 몇 번, 어느 SQL끼리"를 셀 수 있다.

---

## 9. 진단 SQL — 이 환경에서 실행해 확인한 것

### 9.1 지금 누가 누구를 기다리는가 (조인 한 번)

```sql
SELECT w.REQUESTING_ENGINE_TRANSACTION_ID AS waiter_trx,
       rt.PROCESSLIST_ID                  AS waiter_conn,
       rt.PROCESSLIST_INFO                AS waiter_sql,
       r.LOCK_MODE                        AS waiter_asks,
       w.BLOCKING_ENGINE_TRANSACTION_ID   AS blocker_trx,
       bt.PROCESSLIST_ID                  AS blocker_conn,
       bt.PROCESSLIST_INFO                AS blocker_sql
FROM   performance_schema.data_lock_waits w
JOIN   performance_schema.threads rt ON rt.THREAD_ID = w.REQUESTING_THREAD_ID
JOIN   performance_schema.threads bt ON bt.THREAD_ID = w.BLOCKING_THREAD_ID
LEFT JOIN performance_schema.data_locks r ON r.ENGINE_LOCK_ID = w.REQUESTING_ENGINE_LOCK_ID;
```

실행 결과(한 줄이 한 대기):

| waiter_trx | waiter_conn | waiter_sql | asks | blocker_trx | blocker_conn | blocker_sql |
|---|---|---|---|---|---|---|
| 12061 | 14 | `UPDATE t_q SET v=v+10 WHERE id=1` | `X,REC_NOT_GAP` | 12060 | 13 | (NULL: 유휴) |

`blocker_sql`이 NULL인 경우가 실무에서 가장 고약하다. **SQL을 이미 끝냈는데 커밋을 안 한 커넥션**이다. 이런 대기는 SQL을 아무리 튜닝해도 사라지지 않는다.

### 9.2 같은 정보를 `sys` 뷰로

```sql
SELECT wait_started, wait_age, locked_table, locked_index, locked_type,
       waiting_trx_id, waiting_query, blocking_trx_id, blocking_query
FROM   sys.innodb_lock_waits;
```

| wait_started | wait_age | locked_table | locked_index | waiting_query |
|---|---|---|---|---|
| 2026-12-11 02:16:19 | 0:00:01 | `lab`.`t_q` | PRIMARY | `UPDATE t_q SET v=v+10 WHERE id=1` |

`wait_age`가 곧 "이 커넥션이 몇 초째 남을 막고 있는가"다. 30초가 넘는 행이 보이면 그 즉시 봐야 한다.

### 9.3 테이블별로 어떤 락이 몇 개 붙었는가

```sql
SELECT OBJECT_NAME, INDEX_NAME, LOCK_TYPE, LOCK_MODE, COUNT(*) AS locks
FROM   performance_schema.data_locks
GROUP  BY 1,2,3,4
ORDER  BY locks DESC;
```

| OBJECT_NAME | INDEX_NAME | LOCK_TYPE | LOCK_MODE | locks |
|---|---|---|---|---|
| t_q | NULL | TABLE | IX | 2 |
| t_q | PRIMARY | RECORD | X,REC_NOT_GAP | 2 |

한 UPDATE가 수천 개 락을 잡고 있으면 `locks` 값이 그대로 드러난다. 6절의 재현 테이블에서 같은 쿼리를 돌리면 `4,008`이 찍힌다.

### 9.4 오래 열린 트랜잭션 찾기

```sql
SELECT t.trx_id, t.trx_state, t.trx_started,
       TIMESTAMPDIFF(SECOND, t.trx_started, NOW()) AS age_s,
       t.trx_rows_locked, t.trx_rows_modified,
       COUNT(l.ENGINE_LOCK_ID) AS locks
FROM   information_schema.INNODB_TRX t
LEFT JOIN performance_schema.data_locks l ON l.ENGINE_TRANSACTION_ID = t.trx_id
GROUP  BY 1,2,3,4,5,6
ORDER  BY age_s DESC;
```

`age_s`가 크고 `locks`가 큰 트랜잭션은 "일을 안 하면서 자리만 지키는" 쪽이다. 락 대기의 절반은 여기서 나온다.

### 9.5 갭 락만 골라 보기

```sql
SELECT INDEX_NAME, LOCK_MODE, LOCK_DATA
FROM   performance_schema.data_locks
WHERE  OBJECT_NAME = 't_gap'
  AND  LOCK_TYPE  = 'RECORD'
  AND  LOCK_MODE LIKE '%GAP%'
ORDER  BY LOCK_DATA;
```

`REC_NOT_GAP`이 없는 `GAP` 행, 또는 `lock_data`가 `supremum pseudo-record`인 행이 "없는 행/끝 구간"을 잠근 흔적이다.

### 9.6 데드락·타임아웃 횟수 누적

```sql
SELECT NAME, SUBSYSTEM, COUNT
FROM   information_schema.INNODB_METRICS
WHERE  NAME IN ('lock_deadlocks','lock_deadlock_rounds','lock_timeouts');
```

| NAME | SUBSYSTEM | COUNT |
|---|---|---|
| lock_deadlocks | lock | 0 |
| lock_deadlock_rounds | lock | 0 |
| lock_timeouts | lock | 0 |

인스턴스를 재시작하면 0으로 돌아간다(실측). 모니터링에 이 값을 넣으면 "데드락이 0인 줄 알았는데 로그만 안 봤던" 상황을 피할 수 있다.

---

## 10. READ COMMITTED로 바꿀 때 — 조건과 대가

### 10.1 가장 먼저 걸리는 벽: 바이너리 로그

RC로 바꾸면 binlog가 **ROW 형식이어야** 한다. `binlog_format=STATEMENT`로 두고 RC에서 DML을 실행하면 실측 결과는 이랬다.

```
ERROR 1665 (HY000): Cannot execute statement: impossible to write to binary log since BINLOG_FORMAT = STATEMENT and at least one table uses a storage engine limited to row-based logging. InnoDB is limited to row-logging when transaction isolation level is READ COMMITTED or READ UNCOMMITTED.
```

`binlog_format`을 ROW로 되돌리자 같은 INSERT가 통과했다. 즉 **RC 전환 체크리스트의 첫 줄은 `binlog_format`** 이다. (8.0 기본값은 ROW이지만, 5.7에서 올린 인스턴스나 레거시 설정에는 STATEMENT가 남아 있을 수 있다.)

### 10.2 전환 전에 확인할 것

| 확인 항목 | 왜 | 확인 방법 |
|---|---|---|
| `binlog_format = ROW` | STATEMENT면 1665로 DML이 실패 | `SELECT @@global.binlog_format;` |
| 문장 간 일관성을 기대하는 코드 | RC는 **문장마다** 새 스냅샷을 본다. 같은 트랜잭션 안에서 같은 SELECT가 다른 결과를 줄 수 있다 | 코드에서 같은 트랜잭션 내 반복 조회·합계 재계산을 찾는다 |
| `INSERT ... SELECT` / 집합 기반 갱신 | RC에는 갭 락이 없어, 문장이 도는 동안 원본 행이 바뀌는 것을 막지 못한다 | 배치 SQL 목록화 |
| 1062(중복키) 처리 | 7절 실측대로 데드락이 중복키 오류로 바뀐다 | upsert 경로의 예외 처리 확인 |
| 갭 락에 의존한 중복 방지 | "SELECT로 확인 후 INSERT"는 RC에서 원자적이지 않다 | 유니크 제약으로 바꾼다 |
| 반쪽 읽기(팬텀) 허용 여부 | RC는 팬텀을 막지 않는다 | 집계·정산 로직 점검 |
| 세션/전역 설정 위치 | `transaction_isolation`은 세션·전역 모두 가능 | 앱 커넥션 초기화 SQL 확인 |

### 10.3 얻는 것과 잃는 것

| | REPEATABLE READ | READ COMMITTED |
|---|---|---|
| 갭 락 | 사용 (범위·없는 행) | 없음 (FK·중복키 검사 제외) |
| 락 범위 | 갭까지 포함 (인덱스 조건에서 20건) | 갭 없음 (19건) — **인덱스가 있을 때만** |
| 문장 간 일관성 | 트랜잭션 전체 동일 스냅샷 | 문장마다 새 스냅샷 |
| 실패 모양 | 1213 데드락 | 1062 중복키, 1205 대기 |
| 적합한 곳 | 정산·집계처럼 "한 트랜잭션 안에서 같은 값을 다시 읽어야" 하는 곳 | 짧은 OLTP, upsert가 많은 곳 |

**RC는 성능 스위치가 아니다.** 6.3절에서 봤듯 인덱스가 없으면 RC도 4,000행을 잠근다. RC는 "갭 락이 필요 없는 업무"에만 맞는 선택이다.

---

## 11. 락 대기(1205)와 교착(1213)은 다르게 다뤄야 한다

| | 1213 Deadlock | 1205 Lock wait timeout |
|---|---|---|
| 발생 조건 | 사이클 감지 **즉시** | `innodb_lock_wait_timeout` 초과 (기본 **50초**, 실측) |
| 실측 | 감지 즉시 반환 | `innodb_lock_wait_timeout=2`에서 **2.00초** 만에 반환 |
| 트랜잭션 상태 | **하나가 강제 롤백**됨 | 롤백되지 않음. **명시적으로 롤백해야** 한다 |
| 재시도 | 바로 재시도 가능 | 원인(긴 트랜잭션)을 먼저 봐야 한다 |
| 흔한 오해 | "운이 나빴다" | "데드락이다" — 아니다. 그냥 오래 기다렸다 |

`innodb_deadlock_detect=OFF`로 두면 어떻게 되는지도 재봤다. 사이클이 감지되지 않으므로 두 세션 모두 **1205 타임아웃**으로 끝났다(2초 설정에서 2.0초). 데드락 감지를 끄는 것은 "교착을 없애는" 게 아니라 **"교착을 느린 타임아웃으로 바꾸는"** 것이다. 특수한 벌크 적재 상황이 아니면 켜 두는 게 맞다.

주의: 1205는 **롤백을 자동으로 하지 않는다**. 예외를 잡고 커밋해 버리면 부분 반영이 남는다. 반드시 `rollback()`을 호출하는 코드로 감싼다.

---

## 12. 애플리케이션 체크리스트 — 재시도와 락 순서

### 12.1 재시도 설계

```
재시도 대상: 1213 (필수), 1205 (선택)
재시도 횟수: 최대 3회
백오프    : 20ms → 80ms → 320ms (+ 0~50ms 지터)
멱등성    : 같은 트랜잭션을 두 번 적용해도 결과가 같아야 한다
경계      : 트랜잭션 전체를 재시도 (문장 하나만 재시도하면 더 위험)
```

핵심은 **트랜잭션 경계 안에 재시도를 넣지 않는 것**이다. `BEGIN` 이후 일부 문장만 다시 실행하면 락 순서가 달라져 또 교착이 난다. 반드시 `rollback` → 처음부터.

### 12.2 락 순서 통일

| 규칙 | 적용 |
|---|---|
| 다중 행 갱신은 **PK 오름차순 정렬 후** 처리 | `IN (…)` 리스트를 정렬해 문장을 만든다 |
| 배치 워커는 **키 범위로 분할** | 워커 간 키가 겹치지 않게 나눈다 |
| 부모/자식 갱신은 **한 트랜잭션에 섞지 않는다** | 5.2절 교착의 직접 원인 |
| 서로 다른 인덱스로 같은 행 집합을 건드리지 않는다 | 스캔 순서가 다르면 락 획득 순서도 다르다 |
| 유니크 키가 2개 이상인 테이블의 upsert는 **키 조합을 고정** | 4절 시나리오 |

### 12.3 문장 차원

- 인덱스 없는 조건의 대량 UPDATE/DELETE는 **청크로 자른다**(`WHERE id BETWEEN ? AND ?`, 1,000~5,000행).
- "확인 후 삽입"은 **유니크 제약 + 1062 처리**로 바꾼다. 조회-삽입은 어떤 격리수준에서도 원자적이지 않다.
- 긴 트랜잭션 안에서 **외부 API 호출·파일 I/O·사용자 입력 대기**를 하지 않는다. 5.1절의 "부모 행 인질"은 대부분 여기서 나온다.
- 커넥션 풀에서 **`autocommit=0`으로 방치된 커넥션**을 찾는다. 9.1절 `blocker_sql`이 NULL인 대기의 정체다.

### 12.4 관측

| 무엇 | 어떻게 |
|---|---|
| 데드락 발생 | `innodb_print_all_deadlocks=ON` + 에러 로그 파싱 |
| 데드락 횟수 | `INNODB_METRICS.lock_deadlocks` |
| 1초 이상 락 대기 | `sys.innodb_lock_waits.wait_age` 주기 수집 |
| 락 폭증 | `data_locks` 테이블별 `COUNT(*)` 상위 |
| 장기 트랜잭션 | `INNODB_TRX.trx_started` 기준 30초 초과 알림 |

---

## 13. 정리 — 이 노트에서 남는 다섯 문장

1. InnoDB의 락은 **행이 아니라 인덱스 레코드와 갭**에 걸린다. 없는 행을 조회하면 다음 레코드 앞 갭이 잠긴다.
2. 갭 락은 **서로 호환**되지만 **Insert Intention과 충돌**한다. 이 비대칭이 "행 0건 데드락"의 원인이다.
3. 데드락 3종의 뿌리는 같다 — **한 문장이 여러 인덱스에 순서대로 락을 잡고, 두 세션이 그 순서를 다르게 만난다.** (`ON DUPLICATE KEY UPDATE`, FK 부모-자식, 인덱스 없는 조건)
4. 인덱스는 조회를 빠르게 하는 게 절반이고, **락의 범위를 줄이는 게 나머지 절반**이다. 4,009 → 20.
5. RC 전환은 교착을 없애지 않는다. **1213이 1062로 바뀔 뿐**이고, 그 전에 `binlog_format=ROW`를 확인해야 한다.

---

*미니데이터 — 락은 행이 아니라 인덱스와 갭에 걸린다. 이 글의 모든 락 개수는 `performance_schema.data_locks`를 세어 나온 실수값입니다.*

---

*이 글에서 정리한 락 진단 쿼리와 데드락 로그 해부 순서는 실무 치트시트 시리즈(Vol.3 MySQL·PostgreSQL 심화, Vol.1 SQL 튜닝·장애 대응)에 케이스로 묶어 두었습니다.*
