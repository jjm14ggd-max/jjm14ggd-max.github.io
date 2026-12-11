---
title: "DB 페이지는 8K인데 ZFS 레코드는 128K — recordsize·ashift·ARC·SLOG를 DB 워크로드에 맞추는 순서"
date: 2026-12-11
series: "운영 설계 노트 27 · ZFS × DB 스토리지"
tags: [ZFS, Oracle, PostgreSQL, MySQL, 스토리지, DBA]
summary: "ZFS는 레코드 단위로 쓰고 DB는 페이지 단위로 쓴다. 8K 페이지를 128K 레코드에 얹으면 한 번의 갱신이 128K 읽기+쓰기가 되고, 문서 기준으로 그 비용은 최대 16배다. recordsize를 DB 페이지에 맞추는 규칙(8K/16K/128K), vdev 생성 뒤 바꿀 수 없는 ashift, ARC와 DB 버퍼 풀의 이중 캐싱, ZIL/SLOG 동기 쓰기 병목, 스냅샷·클론으로 테스트 DB를 뜨는 순서와 일관성 조건을 운영 체크리스트로 정리했다."
source: "2026-12-11_zfs-db-storage-tuning.md"
---

> **운영 설계 노트 · ZFS × DB 스토리지**
> 근거: OpenZFS 공식 문서(Workload Tuning · Module Parameters · Caching)와 Oracle·PostgreSQL·MySQL의 페이지 크기 기본값.
> **이 글에는 랩 실측값이 없다.** 사내 구성·수치도 쓰지 않았다. 지어낸 숫자 대신 **원리, 문서에 적힌 기본값, 그리고 내가 쓰는 판단 순서**만 남겼다.
> 결론부터: ZFS에서 DB가 느려지는 첫 번째 이유는 디스크가 아니라 **쓰기 단위의 불일치**다. DB는 8K·16K 페이지를 랜덤으로 고치는데 ZFS는 레코드 전체를 읽어 새로 쓴다. `recordsize`를 DB 페이지에 맞추고, `ashift`를 vdev 만들 때 한 번만 제대로 정하고, ARC와 DB 버퍼 풀이 같은 데이터를 두 번 들고 있지 않게 한 다음에야 SLOG와 스냅샷 이야기가 의미를 가진다.

---

## 0. 이 글의 근거 범위

| 구분 | 이 글에서 |
|---|---|
| ZFS의 쓰기 단위·ARC·ashift·SLOG 동작 | **OpenZFS 공식 문서 기준**(Workload Tuning, Module Parameters, Caching) |
| DB의 페이지·블록 크기 기본값 | **각 DB 문서 기준** (Oracle `DB_BLOCK_SIZE` 8K, PostgreSQL `BLCKSZ` 8K, InnoDB `innodb_page_size` 16K) |
| DB별 recordsize 권장 조합 | **OpenZFS 문서의 Database workloads 절 기준.** 단, 문서는 버전에 따라 바뀐다(아래 2.4) |
| 쓰기 증폭 배수(8배·16배) | **산술값.** 128K ÷ 8K = 16, 128K ÷ 16K = 8. 측정값이 아니다 |
| 실제 지연(ms·IOPS·처리량) | **쓰지 않았다.** 하드웨어·워크로드 의존이라 남의 숫자는 의미가 없다 |
| 사내 스토리지 구성·용량·성능 | **쓰지 않는다.** 아래 판단 순서와 체크리스트만 가져가면 된다 |

숫자를 지어내면 면접 첫 질문에서 무너진다. "문서에 있는 것"과 "내가 정한 것"을 끝까지 구분해서 쓴다.

---

## 1. 사건 — DB는 8K씩 고치는데 ZFS는 128K씩 다시 쓴다

ZFS 위에 DB를 올리면 처음엔 잘 돈다. 문제는 **데이터가 커진 뒤의 랜덤 갱신**에서 나온다.

- DB는 8K(또는 16K) 페이지 하나를 골라 고친다. 그 페이지가 파일의 어디에 있든 상관없다.
- ZFS는 파일을 `recordsize`(기본 **128K**) 단위 레코드로 나눠 갖고, 레코드는 **copy-on-write**로 통째로 새로 쓴다.
- 8K짜리 변경이 128K 레코드 안에 있으면, ZFS는 그 레코드를 **어딘가에서 읽어와야** 한다. OpenZFS 문서는 이때 읽는 곳이 ARC면 싸고 디스크면 비싸다고 적는다.
- 그리고 새 레코드 128K를 쓴다. **바꾼 것은 8K인데 쓴 것은 128K다.**

OpenZFS 문서는 이 현상을 16KB 랜덤 쓰기(토렌트) 예로 설명하면서, 128KB 레코드에서 read-modify-write 오버헤드가 **성능을 16배까지 떨어뜨릴 수 있다**고 적는다. 8K 페이지 DB라면 같은 산수가 16배, 16K 페이지 DB라면 8배다. 이건 튜닝 파라미터 하나로 바꿀 수 있는 종류의 손실이 아니라 **쓰기 단위를 맞추지 않은 설계의 비용**이다.

그래서 순서가 중요하다.

```
① recordsize를 DB 페이지에 맞춘다        (쓰기 단위 일치)
② ashift를 vdev 만들 때 정한다            (섹터 정렬, 나중에 못 바꿈)
③ ARC와 DB 버퍼 풀의 몫을 나눈다           (이중 캐싱 제거)
④ 그 다음에 ZIL/SLOG를 본다                (동기 쓰기 지연)
⑤ 스냅샷·클론은 그 위에서 쓴다              (복제·백업)
```

이 글은 이 순서대로 간다.

---

## 2. recordsize — DB 페이지와 같은 단위로 쓰기

### 2.1 레코드 크기가 정하는 것

| 항목 | 값 | 바꿀 수 있나 |
|---|---|---|
| 범위 | 512B ~ 1MB (2의 거듭제곱) | 데이터셋별로 즉시 |
| 기본값 | **128K** | — |
| 큰 레코드 | `large_blocks` 풀 기능으로 최대 16M | 새 풀에서 기본 활성 |
| 적용 범위 | **새로 쓰는 파일부터** | 기존 파일은 재작성 필요 |
| zvol(블록 장치) | `volblocksize`, 기본 **16K** (OpenZFS 2.2+) | 볼륨별 |

가장 많이 밟는 함정이 마지막 줄이다. `zfs set recordsize=16K`를 걸어도 **이미 있는 데이터 파일에는 적용되지 않는다.** OpenZFS 문서는 파일을 다시 만들어야 한다고 적고, 방법으로 `cp` 후 `mv`(또는 send/recv 전체 수신)를 든다. DB를 세우고 설정만 바꾼 뒤 "왜 그대로지" 하는 상황이 여기서 나온다.

```bash
# 지금 값 확인 — 상속값까지 봐야 한다
zfs get -r recordsize,compression,logbias,primarycache,sync tank/db

# 바꾼 뒤에는 파일이 새로 만들어졌는지까지 확인
zfs get recordsize tank/db/oracle
```

### 2.2 DB 페이지 크기 — 엔진마다 다르다

| DB | 기본 페이지·블록 | 바꿀 수 있나 | 비고 |
|---|---|---|---|
| Oracle | `DB_BLOCK_SIZE` **8K** (2K~32K, 플랫폼 지원 범위) | DB 생성 시 고정 | SGA가 자기 캐시를 가진다 |
| PostgreSQL | `BLCKSZ` **8K** (컴파일 타임) | 재컴파일 필요 | OS 파일 캐시에 크게 의존 |
| MySQL InnoDB | `innodb_page_size` **16K** (4K·8K·16K·32K·64K) | 인스턴스 생성 시 고정 | 데이터와 리두를 따로 본다 |
| SQL Server | **8K** | 고정 | — |
| SQLite | `page_size` **4K** (최대 64K) | DB 파일별 | — |

recordsize는 이 값의 **배수이거나 같은 값**이어야 한다. 페이지보다 작으면 한 페이지 갱신이 여러 레코드에 걸쳐 여러 번의 COW가 되고, 페이지보다 크면 레코드 전체를 다시 쓰게 된다.

### 2.3 8K·16K·128K — 어떤 조합이 어떤 일을 만드나

| DB 페이지 | recordsize | 랜덤 1페이지 갱신 시 | 판정 |
|---:|---:|---|---|
| 8K | **8K** | 8K 읽기(ARC 또는 디스크) + 8K 쓰기 | 정합. 쓰기 증폭 없음 |
| 8K | 16K | 16K RMW, 쓰기 2배 | 허용. 압축·메타데이터 이득과 맞바꿈 |
| 8K | **128K** | 128K RMW, 쓰기 **16배** | OLTP에 부적합 |
| 16K | **16K** | 16K RMW 없음 | InnoDB 기본 권장 |
| 16K | 128K | 128K RMW, 쓰기 **8배** | 배치·순차 적재면 검토 가능 |
| 8K | 1M | 1M RMW, 쓰기 128배 | 순차 전용. DB 데이터에 쓰면 안 된다 |

읽는 법은 이렇다.

1. **OLTP(랜덤 갱신)는 페이지 크기 = recordsize**가 기본값이다. 이 조합에서만 "바꾼 만큼 쓴다".
2. **배치·대량 적재(순차)**는 레코드가 클수록 압축률과 메타데이터 효율이 좋아진다. 그래서 같은 DB 안에서도 **데이터 파일과 로그 파일을 다른 데이터셋으로 나눈다.**
3. **zvol 위에 DB를 올린다면 `volblocksize`도 같은 규칙**이다. 게스트 파일시스템 블록보다 작게 잡는 것은 의미가 없다(문서).

### 2.4 엔진별 권장 조합 — OpenZFS 문서가 실제로 적은 것

문서는 DB별로 조합을 콕 집어 준다. 그대로 옮기면 이렇다.

**MySQL / InnoDB** — 데이터와 로그를 **분리**한다.

| 데이터셋 | recordsize | 그 밖에 | 이유(문서) |
|---|---|---|---|
| InnoDB 데이터 파일 | **16K** | `logbias=throughput`, `primarycache=metadata` | 비싼 부분 레코드 쓰기를 피한다. ZIL에 두 번 쓰지 않는다. InnoDB 캐시를 우선한다 |
| InnoDB 로그 파일 | **128K** | `primarycache=metadata` | 순차 append. 16K로 쪼갤 이유가 없다 |

문서는 여기에 두 가지를 더 얹는다. ZFS의 COW는 부분 쓰기를 남기지 않으므로 `innodb_doublewrite=0`이 안전하고, Linux에서는 `innodb_use_native_aio=0`과 `innodb_use_atomic_writes=0`을 함께 꺼야 AIO 경로의 손실이 사라진다는 것이다. **이 값들은 "ZFS라서" 켜고 끄는 것이지, 다른 파일시스템에 그대로 복사하면 안 된다.**

**PostgreSQL** — 데이터와 WAL을 분리한다.

| 데이터셋 | recordsize | 그 밖에 |
|---|---|---|
| PG 데이터 | **32K** (64K·128K도 무난) | `compression=lz4` |
| PG WAL | **32K** | `compression=lz4` |

여기서 문서의 결론이 **바뀌었다**는 점이 중요하다. 예전 권장은 페이지 크기에 맞춘 **8K**였는데, 지금 문서는 "압축을 켜면 더 큰 레코드가 이득이 더 크다"며 32K를 권한다. 대신 `full_page_writes = off`는 **recordsize가 8K 이상일 때만** 안전하다고 못 박는다(부분 쓰기가 없기 때문). 이 조건을 빼고 "PG는 full_page_writes 꺼도 된다"만 옮기면 사고가 난다.

**SQLite** — 데이터셋 하나에 `recordsize=64K`, DB `page_size=65536`.

이 표에서 가져갈 것은 개별 값이 아니라 **패턴**이다. ① 데이터와 로그를 나눈다 ② 데이터는 DB 페이지에 맞춘다 ③ 로그는 크게 둔다 ④ DB가 자기 캐시를 가지면 ARC는 메타데이터로 물러난다.

### 2.5 함정 — "recordsize를 바꿨는데 그대로다"

| 증상 | 실제 원인 | 확인 |
|---|---|---|
| 설정은 16K인데 쓰기 증폭이 그대로 | 기존 파일이 128K 레코드로 남아 있음 | 파일 재작성 전후 `zpool iostat -r`(요청 크기 분포) |
| 압축률이 설정 전보다 나빠짐 | 레코드를 줄이면 압축할 덩어리도 줄어든다 | `zfs get compressratio`, `zfs list -o space` |
| 배치가 느려짐 | 데이터셋에 8K를 걸어 두고 대량 적재 | 데이터/로그 데이터셋 분리 여부 |
| zvol인데 효과 없음 | `volblocksize`를 안 봤다 | `zfs get volblocksize` |

---

## 3. ashift — vdev를 만드는 그 순간에 끝나는 결정

### 3.1 정의

`ashift`는 vdev의 **정렬 시프트**다. `2^ashift`가 그 vdev에서 가능한 **최소 I/O 크기**가 된다. OpenZFS 문서는 세 가지를 강조한다.

1. **vdev 생성 시 정해지고 바꿀 수 없다.**
2. 드라이브가 보고하는 물리 섹터 크기로 계산되지만, **많은 장치가 잘못 보고한다.**
3. 잘못 잡으면 **부분 섹터 쓰기**가 생기고, 그때마다 섹터를 읽어 버퍼에 올린 뒤 써야 한다(read-modify-write).

| ashift | 최소 I/O | 맞는 장치 |
|---:|---:|---|
| 9 | 512B | 512B 섹터(구형). 4Kn 장치에 쓰면 최악 |
| 12 | 4K | 4Kn HDD·SSD, 대부분의 클라우드 블록 스토리지(문서: EC2 ephemeral은 12) |
| 13 | 8K | 8K 페이지 낸드 |

### 3.2 DB 페이지와 ashift의 관계

| DB 페이지 | ashift | 결과 |
|---:|---:|---|
| 8K | 12 (4K) | 8K = 4K×2. 정합 |
| 8K | **13 (8K)** | 8K = 8K×1. 정합이지만 4K 단위 낭비는 없음 |
| 4K(SQLite 기본) | **13 (8K)** | 페이지가 최소 I/O보다 작다 → 부분 섹터 쓰기 위험 |
| 16K | 12 | 16K = 4K×4. 정합 |

정리하면 **`2^ashift`는 DB 페이지보다 크면 안 되고, 장치의 실제 물리 섹터보다 작으면 안 된다.** 둘을 동시에 만족하는 값이 보통 12다. DB 페이지가 8K·16K라면 12로 두고 recordsize를 페이지에 맞추는 편이, ashift를 13으로 올려 페이지와 억지로 맞추는 것보다 안전하다.

### 3.3 이미 만든 풀에서 확인하는 방법

`ashift`는 `zpool get ashift`로 안 나온다(풀 속성은 상속값만 보인다). `zdb`로 봐야 한다.

```bash
# vdev별 ashift 확인
zdb -C tank | grep -i ashift

# 풀 생성 시 명시 (권장)
zpool create -o ashift=12 tank mirror /dev/sdb /dev/sdc

# 장치가 보고하는 섹터 크기
lsblk -o NAME,PHY-SEC,LOG-SEC /dev/sdb
```

이미 ashift=9로 만든 풀을 고치는 방법은 **데이터를 옮기고 vdev를 다시 만드는 것**뿐이다. `zpool replace`로 디스크를 바꿔도 ashift는 그대로다. 그래서 "나중에 하지"가 통하지 않는 유일한 항목이 ashift다.

---

## 4. ARC vs DB 버퍼 풀 — 같은 데이터를 두 번 들고 있지 않게

### 4.1 ARC는 무엇을 캐시하나

ARC는 ZFS의 읽기 캐시다. OpenZFS 문서는 ARC가 LRU의 약점(캐시 플러시)을 피하려고 **네 개의 리스트**를 유지한다고 설명한다. 최근 캐시된 항목, 두 번 이상 접근된 항목, 그리고 각각에서 밀려난 항목이다. 데이터는 첫 번째 리스트에서 밀어내고 두 번째는 지키려 한다.

| 장치·속성 | 역할 | 값 |
|---|---|---|
| ARC | 메인 메모리 읽기 캐시 | `zfs_arc_max` |
| L2ARC (`cache` vdev) | ARC에서 밀려날 항목을 SSD로 | `secondarycache` |
| `primarycache` | 데이터셋의 ARC 사용 | `all`·`metadata`·`none` |
| `secondarycache` | 데이터셋의 L2ARC 사용 | `all`·`metadata`·`none` |

### 4.2 ARC 크기 기본값 — 플랫폼과 버전에 따라 다르다

| 항목 | 기본값 | 비고 |
|---|---|---|
| `zfs_arc_max` | 0 → 설치 메모리로 계산 | Linux: **1/2 RAM** (2.3 이전) / 2.3+: `max(RAM−1GiB, 5/8×RAM)` |
| 최소 설정값 | 64MiB | 이보다 작게 못 준다 |
| `zfs_arc_min` | 0 → `max(32MiB, RAM/32)` | 축소 시 여기서 멈춘다 |
| `zfs_dirty_data_max_max_percent` | 25% | 더티 데이터 상한(모듈 로드 시 적용) |

"리눅스는 절반"이라는 말이 버전에 따라 틀린 말이 된다. 2.3 이상이면 5/8이다. **버전을 확인하고 `c_max`를 직접 읽는 습관**이 필요하다.

```bash
# 실제 적용된 값 (문서 기준 확인 지점)
grep -E "^(c|c_max|c_min|size|hits|misses) " /proc/spl/kstat/zfs/arcstats
# 또는
arcstat 1 5
```

### 4.3 이중 캐싱 — 누가 같은 페이지를 두 번 들고 있나

| DB | 자체 캐시 | 파일 캐시 의존 | ZFS에서 생기는 일 | 내 판단 |
|---|---|---|---|---|
| Oracle | SGA(버퍼 캐시) 큼 | direct I/O 설정에 따라 다름 | SGA와 ARC가 같은 블록을 두 번 보관 | `primarycache=metadata` + `zfs_arc_max` 명시 |
| PostgreSQL | `shared_buffers` | **OS 파일 캐시에 크게 의존**(문서) | ARC가 페이지 캐시 역할을 대신한다 | `primarycache=all` 유지, ARC를 캐시 예산에 포함 |
| MySQL InnoDB | 버퍼 풀 큼 | 보통 O_DIRECT | 버퍼 풀과 ARC가 겹친다 | 문서 권장대로 `primarycache=metadata` |

OpenZFS 문서는 이 판단의 근거를 직접 준다. **"자기 캐시를 관리하는 DB(예: Oracle)"**는 메타데이터만 캐시하는 편이 좋고, **PostgreSQL은 OS 수준 파일 캐시에 의존**한다는 것이다. 그래서 같은 "DB 서버"라도 Oracle과 PostgreSQL의 ARC 설정이 반대가 된다.

숫자로 맞추는 순서는 이렇다.

```
1) DB 버퍼 풀·SGA를 워킹셋 기준으로 먼저 정한다     (DB 문서의 규칙)
2) OS·에이전트·백업 프로세스 몫을 뺀다
3) 남은 메모리 안에서 zfs_arc_max를 정한다           (기본값에 맡기지 않는다)
4) 그 합이 물리 메모리를 넘지 않는지 확인한다
5) 넘으면 DB 캐시를 줄이든, primarycache=metadata로 내리든 하나를 고른다
```

3번을 건너뛰면 ARC가 기본값(절반 또는 5/8)으로 먼저 자리를 잡고, DB 버퍼 풀이 밀려나는 순서가 된다. 반대로 ARC를 너무 줄이면 ZFS가 매번 디스크를 읽는다. **둘 다 워킹셋을 담으려 하면 반드시 한쪽이 진다.**

### 4.4 풀 여유 공간도 캐시만큼 중요하다

OpenZFS 문서는 풀 여유를 **10% 이상** 유지하라고 권한다. 메타슬래브의 여유가 4% 아래로 떨어지면 할당자가 first-fit에서 best-fit으로 바뀌면서 CPU를 크게 쓰고 IOPS가 떨어지기 때문이다. DB 스토리지에서 "용량 95%까지 써도 되겠지"는 성능 계획이 아니라 장애 계획이다.

```bash
zpool list -v          # CAP, free
zfs list -o space -r   # usedbysnapshots, usedbydataset, usedbychildren
```

---

## 5. ZIL과 SLOG — 동기 쓰기가 어디서 기다리는가

### 5.1 ZIL은 "동기 쓰기의 의도"를 먼저 적는 곳

DB가 커밋하면 디스크에 확실히 남았는지를 기다린다. ZFS에서 그 보장은 **ZIL(ZFS Intent Log)**이 맡는다.

| 설정 | 동작 | 쓰면 안 되는 곳 |
|---|---|---|
| `sync=standard` (기본) | `fsync`·`O_SYNC` 요청만 ZIL을 거친다 | — |
| `sync=always` | 모든 쓰기가 ZIL을 거친다 | 성능 실험용. 운영 DB 데이터에 쓰지 않는다 |
| `sync=disabled` | ZIL을 건너뛴다 | **데이터 유실을 감수하는 설정.** 운영 DB에 쓰지 않는다 |
| `logbias=latency` (기본) | 지연 우선. ZIL을 별도로 쓴다 | — |
| `logbias=throughput` | 처리량 우선. 큰 쓰기는 ZIL을 두 번 거치지 않는다 | 문서: 작은 갱신이 심하게 단편화될 수 있다 |

`sync=disabled`는 "빠르게 해 달라"는 요청에 가장 자주 잘못 쓰이는 값이다. 전원이 나가면 커밋된 트랜잭션이 사라진다. 그 대가를 업무 담당자와 문서로 합의하지 않았다면 선택지가 아니다.

### 5.2 SLOG는 ZIL을 담는 별도 장치다

| 사실 | 내용 |
|---|---|
| SLOG가 하는 일 | ZIL 쓰기를 풀과 분리된 장치로 보낸다 |
| 언제 필요한가 | `fsync`·`O_SYNC`가 많은데 풀이 기계식 디스크일 때 |
| 여러 개면 | ZIL 작업이 SLOG들에 분산된다(문서) |
| 용량 | 문서: 약 4GB면 충분. **ARC 최대 크기보다 크게 잡아도 이득이 없다** |
| SLOG가 죽으면 | 최근 동기 쓰기(ZIL)를 잃는다. 풀 전체 손상은 아니다 → **미러 SLOG** |
| 최적 장치 | 문서: Optane/3D XPoint. 단종되어 NAND SSD 대안을 함께 설명 |

DB별로 동기 쓰기가 터지는 지점은 이렇다.

| DB | 지점 | 관련 설정 |
|---|---|---|
| Oracle | `log file sync` 대기, 커밋 | redo 로그가 동기 쓰기 |
| PostgreSQL | WAL `fsync`, 커밋 | `synchronous_commit`, `full_page_writes` |
| MySQL InnoDB | 커밋마다 리두 flush | `innodb_flush_log_at_trx_commit=1` |

### 5.3 SLOG를 붙이기 전에 확인할 것

1. **정말 동기 쓰기 병목인가.** `zpool iostat -v 5`에서 풀 전체가 아니라 로그 장치 대기만 튀는지, DB 쪽 대기 이벤트가 `log file sync`(Oracle)·`WALWrite`(PG)·리두 flush(MySQL)인지 본다.
2. **DB 쪽 설정이 원인이 아닌가.** `innodb_flush_log_at_trx_commit=1`, `synchronous_commit=on`은 안전을 위해 동기다. 이걸 2나 off로 내리는 것은 SLOG를 붙이는 것과 전혀 다른 결정이다(유실 범위가 다르다).
3. **SLOG를 붙이면 ARC와 DB 캐시 몫이 줄지 않는가.** 장치를 추가하는 것과 메모리를 나누는 것은 별개다.
4. **로그 데이터셋의 recordsize가 16K로 쪼개져 있지 않은가.** 리두·WAL은 순차 append라 128K가 맞다. 2.4의 표를 뒤집어 적용한 경우가 의외로 많다.

---

## 6. 스냅샷과 클론 — 테스트 DB를 뜨는 가장 싼 방법

### 6.1 무엇이 즉시이고 무엇이 즉시가 아닌가

| 명령 | 하는 일 | 즉시성 | 주의 |
|---|---|---|---|
| `zfs snapshot` | 그 시점의 데이터셋을 고정 | 즉시(메타데이터) | 공간은 바뀐 블록만큼 나중에 늘어난다 |
| `zfs clone` | 스냅샷에서 **쓰기 가능한** 사본 | 즉시 | 원본 스냅샷에 의존한다 |
| `zfs send -i` | 증분 스트림 | 데이터량에 비례 | `-L` 없으면 128K 초과 블록이 잘린다 |
| `zfs diff` | 두 스냅샷 사이 변경 목록 | 빠름 | 변경 **목록**이지 데이터가 아니다 |

```bash
# 1) 스냅샷
zfs snapshot tank/oracle@2026-12-11-pre-migration

# 2) 쓰기 가능한 테스트 사본 (공간은 바뀐 만큼만)
zfs clone tank/oracle@2026-12-11-pre-migration tank/oracle-test

# 3) 다른 서버로 증분 전송 (큰 블록 포함)
zfs send -L -i @2026-12-10 tank/oracle@2026-12-11-pre-migration | \
  ssh dr-host "zfs recv tank/oracle"

# 4) 스냅샷이 잡아먹은 공간
zfs list -o name,used,usedbysnapshots,refer tank/oracle

# 5) 의존 관계 확인 — 클론이 있으면 destroy가 거부된다
zfs get -r origin tank/oracle-test
zfs destroy tank/oracle@2026-12-11-pre-migration
# cannot destroy snapshot ...: dataset is busy
```

### 6.2 파일시스템 스냅샷은 "크래시 일관성"이다

여기가 가장 많이 오해되는 지점이다. ZFS 스냅샷은 파일시스템 수준에서 **원자적**이지만, DB 입장에서는 **전원이 나간 시점의 상태**와 같다. 열린 트랜잭션, 메모리에만 있던 더티 페이지, 진행 중이던 체크포인트는 스냅샷에 없다.

| 목적 | 필요한 일관성 | 순서 |
|---|---|---|
| 개발·테스트용 복제 | 크래시 일관성으로 충분한 경우가 많다 | 스냅샷 → 클론 → DB 기동 시 복구 대기 → 정합성 검증 |
| 백업(복구 보장) | 크래시 일관성 + 복구 리허설 | DB 백업 모드 진입 → 스냅샷 → 해제 → **복구 리허설로 검증** |
| 마이그레이션 원본 | 애플리케이션 일관성 | 쓰기 동결(또는 CDC) + 스냅샷 + 검증 |

DB별로 "백업 모드"에 해당하는 것은 이렇다.

| DB | 일관성 확보 수단 | 주의 |
|---|---|---|
| Oracle | `ALTER DATABASE BEGIN BACKUP` / RMAN과 스냅샷 조합 | 백업 모드에서 성능이 달라진다. 종료를 반드시 확인 |
| PostgreSQL | `pg_backup_start`/`pg_backup_stop` (또는 `pg_basebackup`) | WAL까지 함께 보관해야 복구된다 |
| MySQL InnoDB | `FLUSH TABLES WITH READ LOCK`(짧게) 또는 `--single-transaction` | 락 시간을 최소화 |

### 6.3 스냅샷 운영에서 밟는 것

| 함정 | 결과 | 대응 |
|---|---|---|
| 스냅샷을 지우지 않는다 | `usedbysnapshots`가 계속 증가, 풀 여유 10% 붕괴 | 보관 정책·자동 삭제, `zfs list -o space` 주기 확인 |
| 클론을 지우지 않는다 | 원본 스냅샷 destroy 거부("dataset is busy") | `origin` 역추적, 테스트 환경 수명 관리 |
| zvol 클론에 `refreservation` | 공간이 예약되어 실제보다 많이 잡힌다 | `zfs get refreservation`, `-s` 옵션 검토 |
| `send`에 `-L` 누락 | 128K 초과 블록이 잘려 복제본이 손상 | 2.1의 large_blocks 조건 확인 |
| 스냅샷을 백업으로 착각 | 복구 리허설 없음 | 분기 1회 복구 리허설, RTO 기록 |

스냅샷·클론은 2번 글에서 다루는 **TDM(테스트 데이터 관리)**의 물리적 토대다. 다만 스냅샷은 **데이터를 그대로 복제**하므로, 운영 데이터를 테스트로 내릴 때는 그 위에 반드시 비식별화 단계가 붙는다. 스냅샷이 빠르다는 이유로 마스킹을 건너뛰면, 그 클론은 그냥 두 번째 개인정보 사본이다.

---

## 7. 모니터링 — 무엇을 어떤 주기로 보나

### 7.1 상태 확인 명령

```bash
# 풀·vdev 상태와 에러
zpool status -v

# 용량·단편화
zpool list -v

# 데이터셋 속성이 의도대로인지 (상속 포함)
zfs get -r recordsize,ashift,compression,logbias,primarycache,sync,atime tank

# ashift 실값
zdb -C tank | grep -i ashift

# ARC 상태
grep -E "^(c|c_max|size|hits|misses|demand_data_hits|demand_metadata_hits) " \
  /proc/spl/kstat/zfs/arcstats

# I/O — 요청 크기 분포까지 (버전에 따라 옵션 확인)
zpool iostat -v 5
zpool iostat -r 5
```

### 7.2 지표를 두 층으로 나눈다

| 층 | 지표 | 왜 |
|---|---|---|
| 원인 | `zpool iostat`의 vdev별 대기, ARC `hits/misses`, `c` vs `c_max`, 여유 공간 %, `usedbysnapshots` | 어디가 막혔는지 |
| 결과 | DB의 커밋 지연·조회 p95, 배치 소요, checkpoint·flush 대기 | 사용자가 느꼈는지 |

원인만 보면 "ZFS가 바쁘다"까지, 결과만 보면 "느리다"까지밖에 모른다. 둘을 같은 시간축에 놓아야 "recordsize 불일치로 쓰기 증폭이 생겨 커밋이 느려졌다"가 증명된다.

### 7.3 증상별로 어디를 먼저 보나

| 증상 | 먼저 볼 것 | 흔한 원인 |
|---|---|---|
| 커밋이 느리다 | DB 동기 쓰기 대기 + 로그 장치 지연 | SLOG 없음, `logbias` 불일치, 로그 recordsize 16K |
| 랜덤 갱신이 느리다 | `zpool iostat -r` 요청 크기, 데이터셋 recordsize | recordsize가 페이지보다 큼(RMW) |
| 배치 적재가 느리다 | 데이터/로그 데이터셋 분리 여부 | 8K recordsize로 대량 적재 |
| 조회가 느린데 디스크는 한가하다 | ARC `c` vs `c_max`, `primarycache` | ARC가 너무 작거나 DB 캐시와 겹침 |
| 시간이 갈수록 느려진다 | 여유 공간, `usedbysnapshots`, 단편화 | 스냅샷 누적, 10% 여유 붕괴 |
| 특정 시각에만 느리다 | 스냅샷·백업·스크럽 스케줄 | 유지보수 작업과 업무 시간 겹침 |

---

## 8. 체크리스트

### 풀을 만들기 전 (되돌릴 수 없는 결정)

- [ ] 장치의 **실제** 물리 섹터 크기를 확인했다(`lsblk -o NAME,PHY-SEC,LOG-SEC`)
- [ ] `ashift`를 명시했다(플래시 12 또는 13, 클라우드 블록 12)
- [ ] 랜덤 IOPS가 중요하면 **미러**, 순차 처리량이 중요하면 **raidz**를 골랐다
- [ ] raidz 한 그룹에 디스크를 16개 이상 넣지 않았다
- [ ] 풀 전체를 whole disk로 넘겼다(파티션 정렬 문제 회피)
- [ ] `atime=off` 또는 `relatime`을 걸었다

### 데이터셋 (DB별)

- [ ] **데이터와 로그(리두·WAL)를 다른 데이터셋**으로 나눴다
- [ ] 데이터 recordsize = DB 페이지(8K/16K), 로그 recordsize = 128K
- [ ] InnoDB: `logbias=throughput`, `primarycache=metadata`, `innodb_doublewrite=0`, AIO 관련 값 확인
- [ ] PostgreSQL: `compression=lz4`, recordsize 32K 이상, `full_page_writes` 판단 근거 기록
- [ ] Oracle: `primarycache=metadata` 검토, SGA와 ARC 합이 물리 메모리 안에 들어옴
- [ ] zvol이면 `volblocksize`도 게스트 블록에 맞췄다
- [ ] 바꾼 recordsize가 **기존 파일에 적용되지 않는다**는 것을 알고, 재작성 계획을 세웠다

### 메모리

- [ ] `zfs_arc_max`를 기본값에 맡기지 않고 명시했다(버전별 기본값 확인)
- [ ] DB 버퍼 풀 + ARC + OS 몫의 합이 물리 메모리 안에 있다
- [ ] `c`와 `c_max`를 대시보드에 넣었다

### 동기 쓰기

- [ ] `sync=disabled`를 쓰지 않았다(쓴다면 유실 범위를 문서로 합의)
- [ ] SLOG가 필요하면 **미러**로 구성하고, 4GB 안팎으로 잡았다
- [ ] SLOG 장애 시나리오(최근 동기 쓰기 유실)를 런북에 적었다

### 스냅샷·복제

- [ ] 스냅샷 보관 정책과 자동 삭제가 있다
- [ ] 복제 전에 DB 백업 모드·체크포인트 순서를 정했다
- [ ] 복제본 기동 후 **복구 완료와 정합성 검증**을 확인하는 절차가 있다
- [ ] 클론 수명(누가 언제 지우나)이 정해져 있다
- [ ] `send -L`과 `large_blocks` 조건을 확인했다
- [ ] 풀 여유 10% 하한 알람이 있다

---

## 9. 정리 — 이 노트에서 남는 다섯 문장

1. **ZFS에서 DB 성능 문제의 첫 원인은 쓰기 단위 불일치**다. 8K 페이지를 128K 레코드에 얹으면 바꾼 것의 16배를 쓰고, 그 전에 레코드 전체를 읽어야 한다.
2. **recordsize는 DB 페이지에 맞추고, 데이터와 로그를 다른 데이터셋으로 나눈다.** InnoDB는 16K 데이터·128K 로그, PostgreSQL은 32K+압축, SQLite는 64K가 문서의 현재 답이다. 문서는 버전에 따라 바뀌므로 링크를 달아 두고 다시 읽는다.
3. **ashift는 vdev를 만드는 순간 끝난다.** `2^ashift`가 DB 페이지보다 크면 안 되고 물리 섹터보다 작으면 안 된다. 나중에 고치는 방법은 데이터를 옮기고 다시 만드는 것뿐이다.
4. **ARC와 DB 버퍼 풀은 같은 데이터를 두 번 들고 있다.** Oracle·InnoDB처럼 자체 캐시가 큰 DB는 메타데이터만, PostgreSQL처럼 파일 캐시에 의존하는 DB는 ARC를 캐시 예산에 넣고 계산한다.
5. **스냅샷·클론은 복제를 즉시로 만들 뿐 비식별화를 대신하지 않는다.** 스냅샷은 크래시 일관성이고, 운영 데이터를 테스트로 내리는 순간 TDM·마스킹이 필요해진다.

---

*미니데이터 — ZFS 튜닝은 파라미터를 외우는 일이 아니라 "DB는 무엇을 단위로 쓰고, 파일시스템은 무엇을 단위로 쓰는가"를 맞추는 일입니다. 이 글의 근거는 OpenZFS 공식 문서와 각 DB의 기본값이며, 사내 구성과 수치는 쓰지 않았습니다.*

---

*이 글의 판단 순서(쓰기 단위 → 정렬 → 캐시 → 동기 쓰기 → 복제)는 실무 치트시트 시리즈 Vol.3(MySQL·PostgreSQL 심화)의 스토리지 장에 같은 순서로 묶어 두었습니다.*

---
