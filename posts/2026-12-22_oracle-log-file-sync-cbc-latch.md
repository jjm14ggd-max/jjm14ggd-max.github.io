---
title: "Oracle AWR log file sync vs latch: cache buffers chains — 커밋 대기와 핫 블록 경합을 가르는 실무 해부"
date: 2026-12-22
series: "운영 설계 노트 · Oracle 19c 대기 이벤트 · Commit / Concurrency"
tags: [Oracle, AWR, ASH, log file sync, latch, cache buffers chains, LGWR, 대기 이벤트, DBA, 장애 대응]
summary: "AWR 상위 대기 이벤트에 늘 같이 올라오는 log file sync와 latch: cache buffers chains는 이름만 보면 둘 다 기다림이지만 뿌리가 정반대다. log file sync는 커밋에서 LGWR의 로그 쓰기와 post까지의 왕복 전체를 전경 세션이 재는 Commit 클래스 대기이고, CBC latch는 버퍼 캐시 해시 체인을 보호하는 child latch를 잡기 위한 Concurrency 대기로 스핀으로 CPU를 먼저 태운다. 커밋 경로의 세부 단계, 해시 체인과 latch의 구조, p1 파라미터와 시간 모델, AWR·ASH·히스토그램으로 커밋 횟수 vs 로그 I/O vs LGWR CPU vs 핫 블록을 가르는 진단 SQL과 대응 우선순위를 Oracle 19c 문서 기준으로 정리했다. 글 안의 숫자는 모두 예시다."
cards: [assets/2026-12-22_oracle-log-file-sync-cbc-latch/01.png, assets/2026-12-22_oracle-log-file-sync-cbc-latch/02.png, assets/2026-12-22_oracle-log-file-sync-cbc-latch/03.png, assets/2026-12-22_oracle-log-file-sync-cbc-latch/04.png]
source: 2026-12-22_oracle-log-file-sync-cbc-latch-연구노트.md
---

# Oracle AWR log file sync vs latch: cache buffers chains — 커밋 대기와 핫 블록 경합을 가르는 실무 해부

> **운영 설계 노트 · Oracle 19c 대기 이벤트 · Commit / Concurrency**
> 근거: Oracle Database 19c Database Reference(`V$EVENT_NAME`, `V$SYSTEM_EVENT`, `V$ACTIVE_SESSION_HISTORY`, `V$LATCH_CHILDREN`, `V$EVENT_HISTOGRAM`, `DBA_HIST_SYSTEM_EVENT`, `DBA_HIST_BG_EVENT_SUMMARY`, `DBA_HIST_EVENT_HISTOGRAM`), Oracle Database 19c Performance Tuning Guide(대기 이벤트·DB Time), Oracle Database 19c Database Concepts(Memory Architecture의 버퍼 캐시·Redo Log Buffer, Process Architecture의 LGWR), Oracle Database 19c Database Administrator's Guide(Managing the Redo Log), Oracle Database SQL Language Reference(`COMMIT`), Oracle Database Reference(`COMMIT_WAIT`, `COMMIT_LOGGING`), Oracle Data Guard 문서 *Redo Transport Troubleshooting and Tuning*(동기 커밋 경로 13단계, `log file sync` 평균의 한계).
> **이 글의 수치는 전부 예시다.** 랩에서 잰 값도, 특정 시스템의 값도 아니다. 지어낸 밀리초를 근거처럼 쓰지 않으려고 표마다 "예시"라고 적었다. 대신 문서에 적힌 동작 조건과 내가 현장에서 확인하는 순서를 남겼다.
> **필명**: 미니데이터 (`minidata`).

---

## 0. 이 글의 근거 범위

| 구분 | 이 글에서 |
|---|---|
| `log file sync`·`log file parallel write`의 정의와 파라미터 | 19c Database Reference *Descriptions of Wait Events* 기준 |
| 커밋 경로(전경 세션 → LGWR → 로그 파일 → post) | Data Guard 문서 *Redo Transport Troubleshooting and Tuning*의 단계별 설명 기준 |
| 버퍼 캐시 해시 체인과 CBC latch 구조 | 19c Database Concepts·Reference 기준 |
| `COMMIT` 구문 기본값, `COMMIT_WAIT`·`COMMIT_LOGGING` 의미 | 19c SQL Language Reference·Reference 기준 |
| 뷰 컬럼과 단위(µs·centisecond 등) | 19c Database Reference 뷰 레퍼런스 기준 |
| 표에 적은 대기 시간·횟수·처리량 | **예시.** 실제 측정값이 아니다 |
| 튜닝 권장 순서·판단 | 문서에 적힌 동작에서 내가 도출한 운영 판단 |

문서에 적힌 사실과 내 판단을 섞지 않으려고, "문서에는 이렇게 적혀 있다"와 "나는 이렇게 읽는다"를 문단 단위로 갈라 두었다.

---

## 1. 문제 상황과 가설

### 1.1 같은 표에 뜨는 두 이벤트, 정반대의 뿌리

월요일 오전 AWR을 열면 Top 10 Foreground Events 표에 늘 비슷한 두 줄이 보인다(아래 숫자는 **예시**).

| # | Event | Wait Class | Waits | Total Wait (s) | Avg (ms) | %DB Time |
|---|---|---|---|---|---|---|
| 1 | `log file sync` | Commit | 1,440,000 | 720 | 0.5 | 40.0 |
| 2 | `db file sequential read` | User I/O | 1,900,000 | 380 | 0.2 | 21.1 |
| 3 | `latch: cache buffers chains` | Concurrency | 9,000,000 | 180 | 0.02 | 10.0 |
| 4 | `enq: TX - row lock contention` | Application | 900 | 54 | 60.0 | 3.0 |

"`log file sync`가 1위니까 커밋이 많다", "`latch: cache buffers chains`가 뜨니까 핫 블록이다"까지는 누구나 간다. 문제는 그다음이다.

- `log file sync` 1위인데 `log file parallel write`가 0.2ms밖에 안 된다면? → **디스크가 아니라 커밋 구조·CPU·대기열**일 수 있다.
- `latch: cache buffers chains`의 평균 대기가 0.02ms로 작아 보이는데 DB CPU가 89%다? → **latch 대기 시간은 짧지만, 스핀으로 CPU를 이미 태우고 있다**.
- 그리고 두 이벤트는 서로 무관하지 않다. CBC latch 스핀이 CPU를 모두 먹으면 **LGWR이 CPU를 못 잡아** 커밋이 줄을 선다. 두 이벤트가 한 화면에 동시에 뜨는 이유가 여기 있을 수 있다.

이 글은 두 이벤트를 "어느 쪽이 원인인가"로 가르는 기준과, 각각에서 다음 단계로 내려가는 SQL을 정리한다.

### 1.2 네 가지 가설

> **H1 — `log file sync`는 '디스크 쓰기 시간'이 아니라 '커밋 → LGWR → 로그 기록 → post'의 왕복 전체다.**
> 디스크 I/O(`log file parallel write`)뿐 아니라 LGWR이 CPU를 잡기까지의 대기, 앞선 커밋 묶음이 끝나기를 기다리는 대기열, 동기식 standby 확인까지 이 안에 들어간다.

> **H2 — `log file sync`의 평균은 커밋이 몰릴수록 왜곡된다.**
> 하나의 긴 로그 쓰기를 여러 세션이 같이 기다리면, 그 한 번의 이상치가 수백~수천 개의 대기로 복제되어 평균을 밀어 올린다. 평균보다 **분포(히스토그램)**와 **초당 커밋 수·redo 크기**를 같이 봐야 한다.

> **H3 — CBC latch는 '블록'이 아니라 '해시 체인'을 보호한다.**
> 같은 체인에 속한 어떤 블록 하나가 뜨거우면(핫 블록) 그 체인을 지키는 child latch 하나가 병목이 된다. latch 개수를 늘리는 것으로는 원인이 사라지지 않는다. 뜨거운 블록의 **오브젝트·접근 패턴**을 찾아야 한다.

> **H4 — 두 이벤트는 시간 모델에서 서로 다른 자원을 쓰고, 대응 순서도 정반대다.**
> `log file sync`는 Commit(대기)로 잡히고 CPU를 거의 쓰지 않는다. CBC latch는 Concurrency(대기)로 잡히지만 획득 전에 **스핀(CPU)** 을 먼저 쓴다. 그래서 전자는 "커밋 단위와 redo 경로"를, 후자는 "논리 읽기와 접근 분산"을 먼저 본다.

---

## 2. 내부 동작 원리

### 2.1 커밋 한 번의 왕복 — `log file sync`가 재는 것

Oracle 19c Reference의 정의는 짧다. 사용자 세션이 커밋하면 그 세션의 redo를 로그 파일에 내려야 하고, 세션은 LGWR을 깨워 log buffer를 쓰게 한 뒤 LGWR이 쓰기를 마치면 다시 깨워진다. **대기 시간에는 로그 버퍼의 쓰기와 그 post가 포함된다**고 적혀 있다. 파라미터는 p1 = `buffer#`(동기화해야 할 redo log buffer의 물리 버퍼 번호), p2 = `sync scn`이고, wait class는 `Commit`, 표시 이름은 `commit: log file sync`다.

Data Guard 문서는 같은 왕복을 13단계로 풀어 놓았다. 이 순서가 이 글의 뼈대다.

| 단계 | 무슨 일이 벌어지나 | 어디에 기록되나 |
|---|---|---|
| 1 | 전경 세션이 커밋 → LGWR에 post | `log file sync` 시작 |
| 2 | **LGWR이 CPU를 잡기를 기다린다** | (전경의 `log file sync` 안에 포함) |
| 3 | LGWR이 redo 쓰기를 시작 | `redo write time` 통계 시작 |
| 4 | RAC이면 현재 쓰기를 다른 인스턴스에 broadcast | (RAC) |
| 5 | SYNC standby가 있으면 원격 쓰기 시작 | LGWR: `SYNC remote write` |
| 6 | LGWR이 로컬 로그 파일 쓰기 발행 | LGWR: `log file parallel write` |
| 7 | SYNC standby가 있으면 원격 쓰기 완료를 기다림 | LGWR: `SYNC remote write` |
| 8 | I/O 상태 확인, 쓰기 종료 | `redo write time` / `SYNC remote write` 종료 |
| 9 | RAC이면 broadcast ack 대기 | (RAC) |
| 10 | 디스크의 on-disk SCN 갱신 | — |
| 11 | LGWR이 전경 세션들을 깨운다 | — |
| 12 | **전경 세션이 CPU를 잡기를 기다린다** | `log file sync` 안에 포함 |
| 13 | 전경 세션의 `log file sync` 종료 | — |

여기서 읽어야 할 것은 세 가지다.

**첫째, 전경 세션이 보는 시간과 LGWR이 보는 시간은 다르다.**
전경 세션의 `log file sync`는 1~13번 전체다. LGWR의 `log file parallel write`는 6번의 I/O 대기만이다(대기 클래스 `System I/O`, 백그라운드 대기). 그래서 "전경 대기가 큰데 LGWR 쓰기 대기가 작다"는 건 모순이 아니라 **"LGWR이 로컬 I/O를 빨리 끝냈는데도 전경이 오래 기다렸다"** 는 뜻이다. 남는 후보는 2번(LGWR CPU), 5·7번(standby), 그리고 대기열(앞선 커밋 묶음이 끝나기 전에 줄을 섰다)이다.

**둘째, 커밋은 묶음(group commit)으로 처리된다.**
동시에 커밋하는 세션이 여럿이면 LGWR은 대기 중인 커밋 요청을 한 줄의 연속된 redo로 묶어 한 번에 쓴다. 그래서 명목상 "커밋 1건 = 로그 쓰기 1회"가 아니다. Data Guard 문서의 예가 이를 잘 보여준다(문서에 실린 예시).

- 평소 로그 쓰기(`log file parallel write`) 0.5ms, `log file sync` 평균 1ms, 커밋 하나가 평균 100개 세션을 함께 기다리게 하는 환경.
- 스토리지 이상으로 한 번의 로그 쓰기가 20ms 걸리면, 그 한 번에 최대 **2,000개의 세션이 `log file sync`로 대기**할 수 있다. 그런데 `log file parallel write`에는 **긴 대기 1건**만 잡힌다.
- 그래서 "SYNC를 켜기 전 3ms, 후 6ms → 성능이 100% 나빠졌다"는 해석은 틀릴 수 있다. 실제 응답 시간·처리량 영향은 훨씬 작을 수 있다.

같은 문서는 `V$EVENT_HISTOGRAM`으로 `log file sync` 분포를 보여 주는데, 92%가 8ms 미만, 86%가 4ms 미만이고 8ms 초과가 8%뿐인데도, 그 8%의 이상치 하나에 여러 세션이 같이 걸려 평균이 부풀려진다고 설명한다. **평균 하나로 판단하지 말고 히스토그램을 본다**는 결론이 문서에 직접 적혀 있다.

**셋째, `log file sync`는 커밋만의 것이 아니다.**
정의에 `COMMIT`(또는 `ROLLBACK`)으로 적혀 있다. 롤백도 redo를 내려야 한다. 그리고 같은 계열의 형제 이벤트를 구분해야 한다.

| 이벤트 | 무엇을 기다리나 | 클래스 |
|---|---|---|
| `log file sync` | 전경 세션이 LGWR의 로그 기록 + post를 기다림 | Commit |
| `log file sync: SCN ordering` | (19c `V$EVENT_NAME`) 커밋 SCN 순서 정렬 대기 | Concurrency |
| `log file parallel write` | LGWR이 로그 파일 멤버들에 대한 I/O 완료를 기다림 (파라미터 files, blocks, requests) | System I/O (백그라운드) |
| `log file single write` | 로그 파일 헤더 갱신 쓰기 | System I/O (백그라운드) |
| `log buffer space` | redo 생성이 LGWR 소비보다 빠를 때 log buffer 자리 대기 | Configuration |
| `log file switch completion` | 로그 스위치 완료 대기 | Configuration |
| `log file switch (checkpoint incomplete)` | 로그 스위치가 체크포인트 때문에 막힘 | Configuration |

`log buffer space`나 `log file switch` 계열이 같이 크면 log buffer 크기·로그 파일 크기·아카이버 문제이지 `log file sync` 자체의 문제가 아니다.

### 2.2 LGWR은 언제 로그를 내리나

교재·문서에서 소개되는 LGWR의 쓰기 트리거는 대략 다섯 가지다.

- 커밋·롤백 시(동기 쓰기) — 이때 전경이 `log file sync`로 기다린다.
- 3초마다
- log buffer가 1/3 찼거나 약 1MB가 쌓였을 때
- DBWR이 dirty buffer를 쓰기 전(write-ahead logging)
- 로그 스위치 시

커밋·롤백으로 촉발된 동기 쓰기만 전경 세션을 기다리게 한다. 큰 트랜잭션이 redo를 쏟아내 백그라운드 쓰기를 유발해도, 그 세션 자체가 `log file sync`를 기다리는 것은 아니다. 그래서 **`log file sync` 횟수 ≈ 커밋·롤백 횟수**가 기본 골격이고, 이는 `redo synch writes` 통계와 대조해 확인할 수 있다.

참고로 `COMMIT` 문은 아무 절도 안 쓰면 `COMMIT WORK WRITE WAIT IMMEDIATE`가 기본이다. `WRITE NOWAIT`는 커밋이 로그에 내려가기 전에 클라이언트에 반환될 수 있어 크래시 시 **커밋 유실(내구성 위반)** 이 가능하다. 문서는 `COMMIT_WAIT = NOWAIT`도 같은 위험을 경고한다. `COMMIT_LOGGING = BATCH`는 여러 커밋의 redo를 묶어 쓰게 하는 옵션이지만 `WAIT`와 함께면 여전히 redo가 디스크에 내려간 뒤에 커밋이 반환된다. 즉 BATCH는 "알아서 묶어 쓰기"이고, NOWAIT는 "잃어도 된다"는 선언이다.

### 2.3 버퍼 캐시 해시 체인과 `cache buffers chains` latch

이제 두 번째 이벤트다. 버퍼 캐시는 데이터 블록을 그냥 통에 담아 두는 것이 아니라, **해시 테이블 → 버킷 → 버퍼 헤더의 이중 연결 리스트(체인)** 구조로 관리한다. 어느 체인에 놓이는지는 블록의 DBA(파일 번호 + 블록 번호)와 클래스를 해시해 정한다. 각 체인(또는 체인 여러 개)은 **child latch 하나**가 보호한다. 이 latch의 이름이 `cache buffers chains`, 줄여서 CBC latch다.

- 체인 수는 숨은 파라미터 `_db_block_hash_buckets`, child latch 수는 `_db_block_hash_latches`가 정한다. 둘 다 버퍼 캐시 크기에서 자동으로 유도되며, **latch 하나가 여러 체인(버킷)을 보호**한다. 실제 개수는 `SELECT COUNT(*) FROM v$latch_children WHERE name = 'cache buffers chains'`로 확인한다(예: 작은 버퍼 캐시에서 1,024개, 큰 캐시에서 16,384개 같은 식).
- 논리 읽기(logical read) 한 번의 경로는 이렇다.
  1. DBA로 해시 버킷 계산
  2. 그 체인의 **CBC latch 획득**
  3. 체인을 따라가 원하는 버퍼 헤더를 찾고 pin 구조를 갱신
  4. latch 반납
  5. 버퍼 내용을 읽음
- 즉 **모든 논리 읽기가 CBC latch를 최소 한 번은 만진다.** 논리 읽기가 초당 수십만~수백만이면, 체인 하나만 뜨거워도 초당 수백만 번의 latch 요청이 그 한 곳에 몰린다.

latch를 못 잡은 세션이 쓰는 `latch: cache buffers chains` 대기의 파라미터는 `V$EVENT_NAME` 기준으로 p1 = latch의 주소(address), p2 = latch 번호(number), p3 = 시도 횟수(tries)다. wait class는 `Concurrency`다.

**latch는 spin과 sleep으로 얻는다.** 바로 못 잡으면 일정 횟수 동안 다른 작업을 하지 않고 반복해서 확인한다(스핀). 이 스핀은 **CPU 시간**이다. 그래도 못 잡으면 owner에게서 깨어날 때까지 sleep으로 기다리고, 이때부터가 대기 시간으로 잡힌다. 스핀 횟수는 문서화된 파라미터가 아니고(내부 `_spin_count`·latch class들, 버전·CPU 수에 따라 조정) 지원이 권하지 않는 영역이다.

그래서 AWR에서 CBC latch를 읽을 때는 **대기 시간(`Time`)만 보면 안 된다.** 평균 0.02ms짜리 대기가 수백만 번이면, 그 세션들은 대기로 기록되지 않은 스핀 시간까지 합쳐 **DB CPU를 크게 먹고 있다**. 반대로 `log file sync`는 CPU를 거의 쓰지 않고 sleeping으로 시간을 보낸다. AWR의 `DB CPU` 비중이 두 이벤트를 가르는 첫 번째 지문인 이유다.

### 2.4 CBC latch가 뜨거워지는 전형적인 패턴

CBC latch 경합은 "latch가 부족해서"가 아니라 **같은 블록(또는 같은 체인 위의 블록들)을 동시에 두드려서** 생긴다. 문서와 현장에서 반복해서 보이는 모양은 다음 여덟 가지다.

| 패턴 | 왜 같은 블록에 몰리나 |
|---|---|
| 작은 코드·조건 테이블 반복 Full Table Scan | 요청마다 테이블의 첫 블록들부터 같은 순서로 읽는다 |
| 단조 증가 키(시퀀스·일시·일련번호)의 인덱스 오른쪽 리프 | 모든 INSERT가 같은 맨 오른쪽 leaf 블록에 꽂힌다 |
| 단일 행 카운터·채번 테이블 | 모든 세션이 같은 행, 같은 블록의 카운터를 갱신·조회한다 |
| 안티패턴: 프리리스트·세그먼트 헤더 블록 | (ASSM 이전) 공간 할당이 한 블록을 거쳐 간다 |
| 비트맵 인덱스 | DML이 인덱스의 같은 비트맵 블록을 잠그고 갱신한다 |
| 같은 블록을 반복 탐색하는 Nested Loop | 소형 조회 테이블의 인기 블록을 매 건 다시 읽는다 |
| 여러 세션의 동시 대형 스캔 | 같은 시작 블록 구간을 동시에 훑는다 |
| 해시 체인 충돌 | 뜨거운 블록과 다른 블록이 같은 latch 아래 묶여 경쟁 |

진단의 핵심은 **"latch 주소 → 그 latch가 보호하는 블록 → 그 블록의 오브젝트 → 그 오브젝트를 만지는 SQL·plan line"** 으로 좁히는 것이다. 3.3절에 이 순서를 그대로 SQL로 적었다.

한 가지 함정이 있다. 전통적으로 쓰는 `X$BH.TCH`(touch count, 블록 인기 척도)는 **최대 3초에 한 번만 증가**하고, 버퍼가 캐시에서 밀려나면 초기화된다. 하루 종일 가끔씩 읽히는 블록이 TCH는 더 높을 수 있다. 그래서 TCH 단독 판단은 피하고, **지금 그 시간대의 ASH latch 주소 집계와 `CURRENT_OBJ#`/`CURRENT_BLOCK#`** 을 1순위 증거로 쓴다.

### 2.5 그리고 두 이벤트는 만난다 — LGWR CPU starvation

2.1절의 13단계 중 2번, "LGWR이 CPU를 잡기를 기다린다"는 전경의 `log file sync` 안에 들어 있다. CPU가 포화 상태면 LGWR은 다른 수백 개의 runnable 프로세스와 CPU를 나눠 써야 하고, 그만큼 커밋 왕복이 길어진다.

이때의 지문은 뚜렷하다.

- `log file sync`가 크다.
- 그런데 `log file parallel write` 평균·분포는 **평소와 다르지 않다**(LGWR이 CPU를 잡기만 하면 I/O는 빠르다).
- 서버 CPU 사용률이 100%에 가깝고, `DB CPU` 비중이 높다.
- ASH에서 CPU를 먹는 쪽이 바로 `latch: cache buffers chains` 스핀인 경우가 많다.

이 상황의 처방은 "로그 디스크를 바꿔라"가 아니라 **"CPU를 태우는 쪽(CBC latch 스핀, 불필요한 로직)을 줄여 LGWR에 CPU를 돌려줘라"** 다. 두 이벤트가 같이 뜨면 "어느 것이 먼저인가"를 따져야 하는 이유가 여기 있다.

### 2.6 한눈에 보는 지문 대조표

| 항목 | `log file sync` | `latch: cache buffers chains` |
|---|---|---|
| Wait Class | Commit | Concurrency |
| 무엇을 기다리나 | 커밋→LGWR 로그 기록→post의 왕복 전체 | 버퍼 캐시 해시 체인을 잡기 |
| p1 / p2 / p3 | buffer# / sync scn / — | latch 주소 / latch 번호 / tries |
| 짝 이벤트 | `log file parallel write`(LGWR, bg) | 없음. `buffer busy waits`와 함께 자주 등장 |
| 곁들이는 통계 | `user commits`, `redo synch writes`, `redo synch time`, `redo size`, `redo writes` | `session logical reads`, SQL별 `buffer_gets` |
| 시간을 쓰는 방식 | sleeping(대기) | 스핀(CPU) + sleep(대기) |
| 1순위 증거 | 히스토그램 + 커밋률 + LGWR 쓰기 대기 | ASH `p1` → child latch → `X$BH` → 오브젝트 |
| 원인을 가르는 질문 | "커밋이너무 잦은가, 로그 I/O가 느린가, LGWR이 굶는가, standby가 느린가" | "어느 블록이 뜨거운가, 왜 같은 블록을 모두 읽는가" |
| 첫 조치 | 커밋 단위 통합(업무 단위) | 논리 읽기 감소·접근 분산 |
| 마지막에 만질 것 | `log_buffer` 크기, `COMMIT_LOGGING=BATCH` | `_db_block_hash_latches` 같은 latch 개수 |

---

## 3. 진단 SQL과 예시 판독

> 아래 예시는 모두 **가정한 숫자**다. 같은 창(스냅샷 1쌍, 60분)을 전제로 계산을 맞춰 두었다. 실제 시스템에서는 자기 평시 기준선과 비교한다.
> AWR·ASH는 Diagnostics Pack 라이선스 대상이다. 라이선스가 없는 환경은 같은 값을 `V$SYSTEM_EVENT`, `V$SESSION`, `V$ACTIVE_SESSION_HISTORY`(메모리 버퍼), `V$LATCH_CHILDREN`, `V$EVENT_HISTOGRAM`에서 실시간으로 본다.

### 3.1 1단계: DB Time과 Wait Class부터 가른다

대기 이벤트 표보다 위에 있는 숫자 — `DB Time`과 `DB CPU` — 를 먼저 본다.

```sql
-- 이 창의 DB Time / DB CPU (스냅샷 두 개, 예: &snap_begin → &snap_end)
SELECT s.stat_name,
       ROUND((s.value - p.value) / 1e6, 1) AS sec
FROM   dba_hist_sys_time_model s
JOIN   dba_hist_sys_time_model p
  ON   p.dbid = s.dbid
 AND   p.instance_number = s.instance_number
 AND   p.stat_id = s.stat_id
 AND   p.snap_id = &snap_begin
WHERE  s.snap_id = &snap_end
  AND  s.dbid = (SELECT dbid FROM v$database)
  AND  s.instance_number = &inst_id
  AND  s.stat_name IN ('DB time', 'DB CPU');

-- 전경 Top 대기 이벤트 (DBA_HIST_SYSTEM_EVENT는 V$SYSTEM_EVENT 스냅샷)
SELECT h.event_name,
       h.wait_class,
       h.total_waits_fg - NVL(p.total_waits_fg, 0) AS waits,
       ROUND((h.time_waited_micro_fg - NVL(p.time_waited_micro_fg, 0)) / 1e6, 1) AS wait_sec,
       ROUND((h.time_waited_micro_fg - NVL(p.time_waited_micro_fg, 0))
             / NULLIF(h.total_waits_fg - NVL(p.total_waits_fg, 0), 0) / 1000, 2) AS avg_ms
FROM   dba_hist_system_event h
LEFT JOIN dba_hist_system_event p
  ON   p.dbid = h.dbid
 AND   p.instance_number = h.instance_number
 AND   p.event_id = h.event_id
 AND   p.snap_id = &snap_begin
WHERE  h.snap_id = &snap_end
  AND  h.dbid = (SELECT dbid FROM v$database)
  AND  h.instance_number = &inst_id
  AND  h.wait_class <> 'Idle'
  AND  h.total_waits_fg IS NOT NULL
ORDER BY wait_sec DESC
FETCH FIRST 12 ROWS ONLY;
```

> 오래된 릴리스에서 `*_FG` 컬럼이 없으면 `TOTAL_WAITS`·`TIME_WAITED_MICRO`에서 백그라운드 대기(`DBA_HIST_BG_EVENT_SUMMARY`)를 빼서 전경 값을 만든다.

예시 창의 값:

| 통계 | 값(예시) |
|---|---|
| 창 길이 | 60분 (3,600초) |
| DB Time | 1,800초 → 평균 Active Session(AAS) 0.5 |
| DB CPU | 900초 (DB Time의 50%) |
| `log file sync` (Commit) | 1,440,000회 / 720초 / 평균 0.5ms → DB Time의 40% |
| `latch: cache buffers chains` (Concurrency) | 9,000,000회 / 180초 / 평균 0.02ms → DB Time의 10% |

읽는 순서:

1. **DB CPU / DB Time 비율**이 낮으면(여기 50%) 대기는 CPU 병목이 아니라 "기다림"이 중심이다 → `log file sync` 쪽을 먼저 판다.
2. 이 비율이 80~90%에 가깝고 Concurrency 대기(특히 latch)가 크면 → CBC latch 스핀을 먼저 본다.
3. 두 이벤트가 모두 크면, CPU 비율을 기준으로 **어느 쪽이 다른 쪽을 굶기고 있는지**(2.5절)를 의심한다.

### 3.2 `log file sync`를 네 조각으로 쪼개기

`log file sync`가 1위일 때 남는 질문은 넷이다. "커밋이 너무 잦은가 / 로그 I/O가 느린가 / LGWR이 굶는가 / SYNC standby가 느린가."

**(a) 커밋률과 커밋당 redo 크기 — `DBA_HIST_SYSSTAT`**

```sql
SELECT s.stat_name,
       s.value - p.value AS delta
FROM   dba_hist_sysstat s
JOIN   dba_hist_sysstat p
  ON   p.dbid = s.dbid
 AND   p.instance_number = s.instance_number
 AND   p.stat_id = s.stat_id
 AND   p.snap_id = &snap_begin
WHERE  s.snap_id = &snap_end
  AND  s.dbid = (SELECT dbid FROM v$database)
  AND  s.instance_number = &inst_id
  AND  s.stat_name IN ('user commits', 'redo synch writes', 'redo synch time',
                       'redo size', 'redo writes', 'redo blocks written',
                       'redo wastage', 'redo buffer allocation retries');
```

계산 틀(단위에 주의: `redo synch time`은 centisecond = 10ms 단위다):

| 계산 | 식 | 예시 값 |
|---|---|---|
| 초당 커밋 | Δ`user commits` / 창 초 | 1,440,000 / 3,600 = **400 commits/s** |
| 커밋당 redo | Δ`redo size` / Δ`user commits` | 4.3GB / 1.44M ≈ **3KB** |
| 실제 로그 쓰기 1회당 커밋 수 | Δ`user commits` / Δ`redo writes` | 1,440,000 / 18,000 = **80커밋/쓰기** (group commit) |
| 로그 쓰기 1회당 블록 수 | Δ`redo blocks written` / Δ`redo writes` | 522,000 / 18,000 = **29블록/쓰기** |
| 통계 기준 평균 동기 지연 | Δ`redo synch time` × 10ms / Δ`redo synch writes` | 72,000cs × 10ms / 1,440,000 = **0.5ms** |
| 반대 모양: 커밋당 redo가 크고 초당 커밋이 적다 | Δ`redo size` / sec 는 큰데 commits/s가 작다 | → "적은 수의 큰 트랜잭션", 커밋 횟수 문제가 아닐 수 있다 |

예시 판독: 초당 400커밋, 커밋당 3KB의 작은 트랜잭션이고 80개씩 묶어 한 번에 쓰고 있다. 로그 쓰기 한 번은 약 1ms(아래 (b))이므로 **디스크가 느린 게 아니라 커밋 수 자체가 DB Time을 먹는 구조**다. 첫 조치는 "정산 API 요청 1건 = 커밋 1건" 같은 코드 패턴을 찾아 업무 단위로 묶는 것이지, 로그 디스크 교체가 아니다.

**(b) LGWR의 실제 쓰기 대기 — `DBA_HIST_BG_EVENT_SUMMARY` (백그라운드 대기)**

```sql
SELECT h.event_name,
       h.total_waits - NVL(p.total_waits, 0) AS waits,
       ROUND((h.time_waited_micro - NVL(p.time_waited_micro, 0)) / 1e6, 1) AS wait_sec,
       ROUND((h.time_waited_micro - NVL(p.time_waited_micro, 0))
             / NULLIF(h.total_waits - NVL(p.total_waits, 0), 0) / 1000, 2) AS avg_ms
FROM   dba_hist_bg_event_summary h
LEFT JOIN dba_hist_bg_event_summary p
  ON   p.dbid = h.dbid
 AND   p.instance_number = h.instance_number
 AND   p.event_id = h.event_id
 AND   p.snap_id = &snap_begin
WHERE  h.snap_id = &snap_end
  AND  h.dbid = (SELECT dbid FROM v$database)
  AND  h.instance_number = &inst_id
  AND  h.event_name IN ('log file parallel write', 'log file single write',
                        'log file sequential read', 'db file parallel write')
ORDER BY wait_sec DESC;
```

예시: `log file parallel write` 18,000회 / 18초 / 평균 **1.0ms**, `redo blocks written` ≈ 29블록/쓰기. 이 값이 평시와 같다면 로그 I/O는 원인이 아니다. 반대로 `log file parallel write`의 평균이 수 ms~수십 ms로 오르고 히스토그램 꼬리가 길면 스토리지(또는 동기 standby)를 본다.

대조 판독표:

| `log file sync` | `log file parallel write` | 커밋률 | 판단 |
|---|---|---|---|
| 큼(평균↑) | 큼(평균↑) | 보통 | **로그 I/O·스토리지** (또는 SYNC standby) |
| 큼(총시간↑, 평균은 작음) | 작음 | **매우 큼** | **커밋 과다** — 커밋 구조를 고친다 |
| 큼(평균↑) | 작음·평시와 동일 | 큼 | **LGWR CPU starvation** — CPU 포화, runqueue 확인 |
| 큼 | 큼 (`SYNC remote write`도 큼) | 보통 | **동기 standby 경로**(네트워크·standby I/O) |

**(c) 분포 — 히스토그램**

```sql
-- 메모리 버퍼: 인스턴스 기동 이후 누적이므로 두 시점 차이로 본다
SELECT wait_time_milli,
       wait_count,
       ROUND(wait_count * 100 / SUM(wait_count) OVER (), 1) AS pct
FROM   v$event_histogram
WHERE  event = 'log file sync'
ORDER  BY wait_time_milli;

-- 과거 구간: DBA_HIST_EVENT_HISTOGRAM (스냅샷 값도 누적이므로 차이로 계산)
SELECT snap_id, wait_time_milli, wait_count
FROM   dba_hist_event_histogram
WHERE  event_name = 'log file sync'
  AND  dbid = (SELECT dbid FROM v$database)
  AND  instance_number = &inst_id
  AND  snap_id BETWEEN &snap_begin AND &snap_end
ORDER  BY snap_id, wait_time_milli;
```

예시 히스토그램: 2ms 이하 85%, 4ms 10%, 8ms 4%, 16ms 이상 1%. **꼬리(8ms 이상)가 이상치의 정체**이고, 대기열이 그 꼬리를 몇 배로 복제한다. 평균 0.5ms라는 숫자만 보면 이 꼬리를 놓친다.

**(d) 누가 기다리는가 — ASH**

```sql
-- 지금 30분: 어떤 프로그램·모듈이 log file sync로 기다리는가
SELECT NVL(a.program, '(null)') AS program,
       NVL(a.module, '(null)')  AS module,
       COUNT(*)                 AS samples,
       ROUND(COUNT(*) * 100 / SUM(COUNT(*)) OVER (), 1) AS pct
FROM   v$active_session_history a
WHERE  a.event = 'log file sync'
  AND  a.sample_time > SYSTIMESTAMP - INTERVAL '30' MINUTE
GROUP  BY a.program, a.module
ORDER  BY samples DESC
FETCH FIRST 10 ROWS ONLY;

-- 지금 wait 중인 세션
SELECT s.sid, s.serial#, s.username, s.program, s.machine, s.sql_id,
       w.event, w.p1, w.p2, w.seconds_in_wait
FROM   v$session s
JOIN   v$session_wait w ON w.sid = s.sid
WHERE  w.event IN ('log file sync', 'latch: cache buffers chains')
ORDER  BY w.seconds_in_wait DESC
FETCH FIRST 20 ROWS ONLY;
```

과거 구간은 `DBA_HIST_ACTIVE_SESS_HISTORY`를 쓴다. 이 뷰는 기본적으로 10번 중 1번만 저장하므로 표본 수에 약 10을 곱해 읽는다. 예시에서 `log file sync` 표본의 71%가 정산 API 프로세스라면, 커밋 단위 통합의 대상이 그 모듈로 좁혀진다.

**(e) SYNC standby·RAC가 붙어 있다면**

- Data Guard SYNC면 LGWR이 `SYNC remote write`(원격 쓰기)와 대기열 안내(LNS) 이벤트를 같이 본다. 전경의 `log file sync` 안에 standby ack가 포함되므로, **standby의 I/O·네트워크·`DB_LOST_WRITE_PROTECT` 같은 부하까지** 함께 의심한다.
- RAC이면 커밋 때 broadcast와 ack(2.1절 4·9번)가 경로에 들어가고, 블록 경합 쪽은 CBC latch 대신 `gc buffer busy acquire/release`, `gcs` 계열이 주로 뜬다.

### 3.3 CBC latch — latch → 체인 → 블록 → 오브젝트 → SQL 순서로 좁히기

**(1) ASH에서 뜨거운 latch 주소 찾기**

```sql
SELECT p1 AS latch_addr_number,
       TO_CHAR(p1, 'FMXXXXXXXXXXXXXXXX') AS latch_addr_hex,
       COUNT(*) AS samples
FROM   v$active_session_history
WHERE  event = 'latch: cache buffers chains'
  AND  sample_time > SYSTIMESTAMP - INTERVAL '30' MINUTE
GROUP  BY p1
ORDER  BY samples DESC
FETCH FIRST 10 ROWS ONLY;
```

예시 출력:

| latch_addr_hex (예시) | samples | 점유 |
|---|---|---|
| `0000000A1C4B2F80` | 4,100 | 41% |
| `0000000A1C4B2F00` | 620 | 6% |
| … | … | … |

**latch 주소 하나에 표본이 쏠리면 그 체인 위의 블록 하나가 뜨겁다는 뜻이다.** 표본이 여러 주소에 고르게 흩어지면 특정 핫 블록보다는 전체 논리 읽기 자체가 많은 경우다.

**(2) child latch의 누적 통계 확인**

```sql
SELECT l.addr, l.latch#, l.child#, l.gets, l.misses, l.sleeps,
       l.spin_gets, l.wait_time
FROM   v$latch_children l
WHERE  l.name = 'cache buffers chains'
  AND  l.addr = HEXTORAW('0000000A1C4B2F80')   -- 위에서 찾은 주소
ORDER  BY l.wait_time DESC;
```

`V$LATCH_CHILDREN`은 19c에서 `WAIT_TIME`(마이크로초), `GETS`(willing-to-wait 요청), `MISSES`(요청했지만 대기), `SLEEPS`(sleep까지 간 횟수), `SPIN_GETS`(첫 시도 실패 후 스핀으로 성공)을 준다. `SLEEPS`가 크면 대기열이 실제로 길었다는 뜻이고, `MISSES`는 큰데 `SLEEPS`가 작으면 대부분 스핀으로 해결된다는 뜻(대신 CPU 소모)이다. 누적 뷰이므로 두 시점의 차이로 보거나 ASH 주소 집계와 같이 본다.

**(3) 그 latch가 보호하는 블록과 오브젝트 — `X$BH`**

```sql
SELECT o.owner, o.object_name, o.object_type,
       bh.dbarfil AS file#, bh.dbablk AS block#, bh.tch
FROM   x$bh bh
JOIN   dba_objects o ON o.data_object_id = bh.obj
WHERE  bh.hladdr = HEXTORAW('0000000A1C4B2F80')
ORDER  BY bh.tch DESC
FETCH FIRST 20 ROWS ONLY;
```

`X$BH.HLADDR`(Hash Latch Address)가 child latch의 `ADDR`와 같다. `dbarfil`(파일 번호)·`dbablk`(블록 번호)·`obj`(데이터 오브젝트 id)를 준다. `X$BH`는 SYS 권한이 필요하다. 여기서 `TCH`가 유독 큰 블록이 후보이고, 2.4절의 함정(3초 규칙·캐시 밀려남)을 감안해 **ASH 주소 집계와 교차 확인**한다.

**(4) ASH의 `CURRENT_OBJ#`·SQL·plan line으로 바로 좁히기**

```sql
SELECT o.owner, o.object_name,
       a.sql_id, a.sql_plan_line_id, a.sql_plan_operation, a.sql_plan_options,
       COUNT(*) AS samples
FROM   v$active_session_history a
LEFT JOIN dba_objects o ON o.data_object_id = a.current_obj#
WHERE  a.event = 'latch: cache buffers chains'
  AND  a.sample_time > SYSTIMESTAMP - INTERVAL '30' MINUTE
GROUP  BY o.owner, o.object_name, a.sql_id, a.sql_plan_line_id,
          a.sql_plan_operation, a.sql_plan_options
ORDER  BY samples DESC
FETCH FIRST 15 ROWS ONLY;
```

`V$ACTIVE_SESSION_HISTORY`의 `CURRENT_OBJ#`, `CURRENT_FILE#`, `CURRENT_BLOCK#`은 세션이 concurrency 대기 중일 때 **어느 오브젝트·블록을 만지고 있었는지**를 담는다. `X$BH`를 못 보는 계정에서도 이 방법으로 오브젝트와 SQL·plan line까지 좁힐 수 있다.

**(5) 논리 읽기 쪽 확인 — SQL별 buffer gets와 latch 전체**

```sql
SELECT sql_id, executions, buffer_gets,
       ROUND(buffer_gets / NULLIF(executions, 0)) AS gets_per_exec,
       ROUND(elapsed_time / NULLIF(executions, 0) / 1000, 1) AS avg_ms
FROM   v$sqlarea
WHERE  buffer_gets > 0
ORDER  BY buffer_gets DESC
FETCH FIRST 10 ROWS ONLY;

SELECT name, gets, misses, sleeps, spin_gets,
       ROUND(misses / NULLIF(gets, 0) * 100, 3) AS miss_pct,
       ROUND(wait_time / 1e6, 1) AS wait_sec
FROM   v$latch
WHERE  name IN ('cache buffers chains', 'cache buffers lru chain');
```

예시 판독(가정): Top latch 주소 41%, 그 주소의 블록은 `ORD.ORDERS`의 인덱스 `IX_ORDERS_NO` 리프 블록 `(file 7, block 4412)`, ASH SQL은 `INSERT INTO ORDERS ...`, plan line은 `INDEX RANGE SCAN IX_ORDERS_NO`(인덱스 유지), `gets_per_exec`는 1에 가깝다. → 시퀀스(캐시 없음)로 들어오는 일련번호가 매번 **맨 오른쪽 리프 블록 하나**에 꽂히는 전형적인 모양. 조치는 4.2절의 "단조 증가 키 분산"이다.

### 3.4 5분 진단 순서

1. `DB Time`·`DB CPU`·AAS → CPU 비율이 낮은가 높은가(3.1절).
2. 전경 Top 이벤트에서 `log file sync`(Commit)와 `latch: cache buffers chains`(Concurrency)의 **총시간·횟수·평균**을 나란히 적는다.
3. `log file sync` 쪽: 초당 커밋·커밋당 redo·`redo synch writes`·`log file parallel write` 평균·히스토그램 꼬리·ASH program(3.2절). 네 가지 후보(커밋 과다/로그 I/O/LGWR CPU/standby) 중 하나로 좁힌다.
4. CBC latch 쪽: ASH `p1` 집계 → child latch 통계 → `X$BH.HLADDR` 블록 → `dba_objects` → ASH `current_obj#`·SQL·plan line(3.3절).
5. 두 이벤트가 다 크면 **CPU 비율**로 인과를 판단한다: DB CPU가 포화이고 latch 스핀이 크면 CBC latch가 LGWR을 굶기는지(2.5절) 확인.
6. 조치는 4장의 우선순위대로 — 구조(커밋 단위, 접근 패턴) → 경로(스토리지·CPU) → 파라미터 순.

---

## 4. 실무 결론과 체크리스트

### 4.1 `log file sync` 대응 우선순위

| 순위 | 조치 | 언제 |
|---|---|---|
| 1 | **커밋 단위 통합** — 루프 안 커밋 제거, 요청 1건=1커밋 패턴을 업무 단위로, 배치 커밋, ORM/JDBC autoCommit 확인 | 초당 커밋이 크고 커밋당 redo가 작을 때(예시의 핵심) |
| 2 | **로그 I/O 경로** — 온라인 로그 전용 볼륨, RAID/스트라이프, 파일시스템·ASM 옵션, 로그 멤버 수, `log file parallel write` 분포, 아카이브·백업이 같은 디스크를 쓰는지 | `log file parallel write` 평균·꼬리가 평시보다 커졌을 때 |
| 3 | **LGWR CPU starvation 확인** — OS runqueue, CPU 사용률, latch 스핀·불필요한 로직이 CPU를 먹는지 | `log file sync`는 큰데 `log file parallel write`는 평시 수준이고 CPU가 포화일 때 |
| 4 | **로그 스위치·아카이브** — `log file switch (checkpoint incomplete)`·`log file switch completion`·`log buffer space` 확인, 로그 파일 크기·아카이버 상태 | 로그 스위치 계열 대기가 함께 클 때 |
| 5 | **SYNC standby·RAC 경로** — `SYNC remote write`, LNS 대기, standby I/O·네트워크, RAC broadcast ack | SYNC/ADG·RAC 환경에서 1~4가 정상일 때 |
| 6 | **커밋 옵션** — `COMMIT WRITE BATCH WAIT`/`COMMIT_LOGGING=BATCH` 시험(테스트 후). **`NOWAIT`는 내구성 위반이라 금전·정산 업무에 쓰지 않는다** | 애플리케이션 수정이 어렵고 묶음 쓰기 이득을 검증할 수 있을 때 |
| 7 | `log_buffer` 크기 | `log buffer space`·`redo buffer allocation retries`가 있을 때만. **`log file sync` 자체의 지연을 줄여 주지 않는다** |

> 흔한 오해: "`log file sync`가 크니 `log_buffer`를 키운다." `log file sync`는 커밋 후 **동기 flush**의 왕복이다. 버퍼 크기는 redo 생성 경합(`log buffer space`, `redo allocation`)을 줄이는 값이고, flush 지연을 줄이는 값이 아니다.

### 4.2 CBC latch 대응 우선순위

| 순위 | 조치 | 언제 |
|---|---|---|
| 1 | **논리 읽기 자체를 줄인다** — `buffer_gets` 상위 SQL, plan line, 불필요한 반복 FTS·Nested Loop의 재방문 제거, plan 회귀 확인 | 표본이 여러 latch 주소에 흩어질 때, 또는 핫 오브젝트의 gets가 비정상일 때 |
| 2 | **핫 블록 패턴을 없앤다** (2.4절의 패턴별) | latch 주소 하나에 표본이 쏠릴 때 |
| 2a | 단조 증가 인덱스 오른쪽 리프 → 역순 인덱스(reverse key), 해시 파티션 인덱스, 시퀀스 캐시 상향·`NOORDER` 검토, 인덱스 최소화 | 일련번호·일시 컬럼 인덱스에 INSERT가 몰릴 때 |
| 2b | 작은 코드·조건 테이블 반복 FTS → 인덱스 접근, 결과 캐시(`RESULT_CACHE`), 애플리케이션 캐시, KEEP 풀 검토 | 같은 소형 테이블의 첫 블록들이 뜨거울 때 |
| 2c | 단일 행 카운터·채번 테이블 → 시퀀스로 대체, 불가하면 해시 파티션·행 분산·배치 집계 | 카운터 1행을 모두가 갱신할 때 |
| 2d | 비트맵 인덱스 → OLTP 동시성 테이블에서는 B-tree로 | DML 많은 테이블에 비트맵이 있을 때 |
| 2e | 동시 대형 스캔 분산 — 시간대 분리, 병렬도 조정, 파티션 프루닝 | 같은 구간을 여러 세션이 동시에 훑을 때 |
| 3 | **해시 체인 충돌 완화** — 핫 블록과 다른 블록이 같은 latch에 묶였는지 `X$BH`로 확인. 분산은 구조 변경(파티션·역순 인덱스)으로 먼저 | 블록 TCH는 낮은데 latch 주소에 여러 오브젝트가 몰려 있을 때 |
| 4 | **`_db_block_hash_latches` 같은 latch 개수 조정은 마지막** — 숨은 파라미터이고 지원 영역이며, 원인(핫 블록)을 그대로 둔 채 병목만 옮긴다 | 1~3을 모두 했는데도 남을 때, 지원과 상의 |

### 4.3 파라미터·옵션 정리(문서 기준)

| 이름 | 문서상 기본/의미 | 이 글에서의 권고 |
|---|---|---|
| `COMMIT` 기본값 | `COMMIT WORK WRITE WAIT IMMEDIATE` | 변경 없이 유지 |
| `COMMIT_WAIT` | `NOWAIT`는 커밋 유실·ACID 내구성 위반 가능. `WAIT`가 일반. `FORCE_WAIT`는 하위 설정을 무시하는 강제 | `NOWAIT` 금지. 일반 업무는 기본(WAIT) |
| `COMMIT_LOGGING` | `IMMEDIATE`(커밋마다 쓰기) / `BATCH`(여러 커밋 redo를 묶어 쓰기, group commit) | `BATCH`는 `WAIT`와 함께 시험. 기대 효과는 커밋이 이미 동시에 많이 들어오는 환경에서 제한적 |
| `log_buffer` | log buffer 크기 | `log buffer space`·`redo buffer allocation retries`가 있을 때만 조정 |
| `_db_block_hash_latches` / `_db_block_hash_buckets` | 숨은 파라미터. 버퍼 캐시 크기에서 자동 유도 | 직접 만지지 않는다. 원인이 아니다 |
| `_spin_count`·latch class | 숨은 파라미터(스핀 횟수) | 만지지 않는다 |

### 4.4 자주 하는 실수 일곱 가지

1. **`log file sync` 평균만 본다.** 커밋이 몰리면 한 번의 이상치가 수천 대기로 복제된다. 히스토그램을 같이 본다.
2. **`log file sync`가 1위라서 로그 디스크를 먼저 바꾼다.** `log file parallel write`가 평시와 같으면 디스크가 아니다. 커밋 구조·LGWR CPU를 먼저 본다.
3. **`log_buffer`를 키워 `log file sync`를 줄이려 한다.** flush 왕복은 그대로다.
4. **`COMMIT WRITE NOWAIT`로 수치를 낮춘다.** 대가는 커밋 유실이다. 정산·금전 업무에는 절대 쓰지 않는다.
5. **CBC latch 대기 시간이 짧으니 무시한다.** 스핀은 CPU를 태운다. DB CPU 비율과 함께 본다.
6. **`X$BH.TCH` 하나만 보고 핫 블록을 단정한다.** TCH는 3초에 최대 1씩 오르고 버퍼가 밀리면 초기화된다. ASH latch 주소 집계·`current_obj#`과 교차 확인한다.
7. **latch 개수를 늘려 CBC latch를 해결하려 한다.** 핫 블록(원인)을 남긴 채 병목만 옮긴다. 논리 읽기·접근 분산이 먼저다.

### 4.5 체크리스트

**진단**
- [ ] `DB Time`, `DB CPU`, AAS를 먼저 적었다(CPU 비율로 어느 쪽을 먼저 볼지 갈랐다).
- [ ] `log file sync`와 `log file parallel write`를 **같은 스냅샷 창**에서 나란히 비교했다.
- [ ] 초당 커밋(`user commits`), 커밋당 redo(`redo size`), 동기 쓰기 1회당 커밋 수(`redo synch writes`), `redo synch time` 기준 평균 지연을 계산했다.
- [ ] `log file sync`의 `V$EVENT_HISTOGRAM`/`DBA_HIST_EVENT_HISTOGRAM` 분포로 꼬리를 확인했다.
- [ ] ASH로 어느 program·module이 `log file sync`를 만드는지 확인했다.
- [ ] ASH `latch: cache buffers chains` 표본을 `p1`(latch 주소)로 집계해 쏠림을 확인했다.
- [ ] 그 주소를 `V$LATCH_CHILDREN`(GETS/MISSES/SLEEPS/SPIN_GETS/WAIT_TIME)와 `X$BH.HLADDR`로 이어 블록·오브젝트를 찾았다.
- [ ] ASH `current_obj#`·`sql_id`·`sql_plan_line_id`로 오브젝트와 plan line을 교차 확인했다.
- [ ] 두 이벤트가 모두 클 때 CPU 포화 → LGWR starvation 가설을 점검했다.

**조치**
- [ ] `log file sync` 원인이 커밋 과다면: 커밋 단위 통합을 먼저 적용했다(파라미터 아님).
- [ ] 로그 I/O가 원인이면: 로그 전용 볼륨·경합(아카이브·백업)·스토리지 지연을 확인했다.
- [ ] CBC latch 원인이 핫 블록이면: 논리 읽기 감소·패턴별 분산(역순 인덱스·시퀀스·캐시)을 적용했다.
- [ ] latch 개수·스핀 같은 숨은 파라미터를 첫 조치로 건드리지 않았다.

**예방**
- [ ] `log file sync` 평균·p95(히스토그램 꼬리)와 초당 커밋을 시계열 알람에 넣었다.
- [ ] `latch: cache buffers chains` 표본 비율(DB Time 대비)과 DB CPU 비율을 함께 알람에 넣었다.
- [ ] "상위 `buffer_gets` SQL" 주간 점검으로 핫 블록 후보를 미리 본다.
- [ ] ADG SYNC·RAC 환경은 `SYNC remote write`·`gc` 계열 대기를 AWR 기본 점검에 포함했다.

---

## 5. 정리

- **`log file sync`는 커밋 왕복 전체를 전경 세션이 재는 값이다.** 전경의 대기 안에 LGWR의 CPU 대기(2번)·로컬 로그 쓰기(`log file parallel write`)·SYNC standby ack·post(11~12번)가 모두 들어간다. 그래서 "전경 대기 큼 + LGWR 쓰기 대기 작음"은 디스크가 아니라는 신호다 — 커밋 과다, LGWR CPU starvation, standby 중 하나다.
- **`log file sync`의 평균은 대기열이 왜곡한다.** 한 번의 느린 로그 쓰기를 수백~수천 세션이 함께 기다리면 평균이 복제되어 부풀려진다. 평균 대신 **히스토그램 꼬리 + 초당 커밋·커밋당 redo + `log file parallel write` 평균**을 같이 본다.
- **CBC latch는 '블록'이 아니라 '해시 체인'을 지키는 child latch다.** 논리 읽기마다 latch를 만지고, 못 잡으면 스핀(CPU) 후 sleep한다. 대기 시간이 짧아 보여도 DB CPU를 먹는다. 원인은 **핫 블록**이고, 증거는 `ASH p1 → V$LATCH_CHILDREN → X$BH.HLADDR → 오브젝트 → SQL plan line` 순서로 찾는다.
- **두 이벤트는 만난다.** CBC latch 스핀이 CPU를 포화시키면 LGWR이 CPU를 못 잡아 `log file sync`가 오른다. 둘 다 뜨면 DB CPU 비율로 인과를 판단한다.
- **대응 순서는 반대다.** `log file sync`는 커밋 구조(업무 단위) → 로그 I/O → LGWR CPU → standby/RAC → 커밋 옵션 → `log_buffer` 순. CBC latch는 논리 읽기 감소 → 핫 블록 패턴 분산 → (마지막에) latch 개수. 파라미터와 숨은 파라미터는 첫 조치가 아니다.

이 내용을 포함해 실무 치트시트로 정리한 전자책 시리즈도 준비해 두었습니다.

---

**네이버 블로그용 추천 제목**

1. Oracle AWR log file sync vs latch: cache buffers chains — 커밋 대기와 핫 블록 경합을 가르는 실무 해부
2. AWR Top 이벤트 `log file sync`가 1위일 때, `latch: cache buffers chains`가 뜰 때 — 진단 SQL과 대응 순서 (Oracle 19c)

**태그**

`#Oracle` `#AWR` `#ASH` `#logfilesync` `#cachebufferschains` `#latch` `#LGWR` `#대기이벤트` `#DBA` `#장애대응`
