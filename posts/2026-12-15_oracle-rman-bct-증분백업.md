---
title: "oracle rman bct 증분백업"
date: 2026-12-15
tags: [Oracle, PostgreSQL, SQL 튜닝, 장애 대응, 데이터 모델링]
summary: "운영 DB 크기가 수 TB를 넘어가면 매일 Full(Level 0) 백업을 돌리기 어렵다. 그래서 주간 1회 Level 0 + 일간 Level 1 증분 백업으로 바꾸는데, 막상 돌려 보면 백업 용량은 줄었지만 백업 소요 시간과 스토리지 Read I/O는 거의 안 줄어드는 경우가 많다."
cards: [assets/2026-12-15_oracle-rman-bct-증분백업/01.png, assets/2026-12-15_oracle-rman-bct-증분백업/02.png, assets/2026-12-15_oracle-rman-bct-증분백업/03.png, assets/2026-12-15_oracle-rman-bct-증분백업/04.png]
source: 2026-12-15_oracle-rman-bct-증분백업-연구노트.md
---

> **운영 설계 노트 · Oracle RMAN · Block Change Tracking**
> 근거: Oracle Database Backup and Recovery User's Guide / Reference (`ALTER DATABASE ENABLE BLOCK CHANGE TRACKING`, `V$BLOCK_CHANGE_TRACKING`, `V$BACKUP_DATAFILE`, CTWR 백그라운드 프로세스 동작 원리).
> **필명**: 미니데이터 (`minidata`) · 특정 환경의 실측 수치가 아니라 Oracle 공식 아키텍처와 운영 검증 절차를 정리한 노트다.

---

## 1. 문제 상황: "증분 백업인데 왜 디스크를 다 읽지?"

운영 DB 크기가 수 TB를 넘어가면 매일 Full(Level 0) 백업을 돌리기 어렵다. 그래서 주간 1회 Level 0 + 일간 Level 1 증분 백업으로 바꾸는데, 막상 돌려 보면 **백업 용량은 줄었지만 백업 소요 시간과 스토리지 Read I/O는 거의 안 줄어드는** 경우가 많다.

원인은 단순하다. RMAN은 기본적으로 **Block Change Tracking(BCT)이 꺼져 있으면**, Level 1 증분 백업을 할 때도 **모든 데이터파일의 모든 블록을 처음부터 끝까지 읽어서** 블록 헤더의 SCN이 기준 Level 0(또는 직전 Level 1) SCN보다 큰지 비교하기 때문이다. 즉, 쓰는 양만 줄어들고 **읽는 양은 풀 백업과 동일**하다.

---

## 2. 내부 동작 원리: CTWR과 8개 비트맵의 회전 구조

BCT를 켜면 Oracle은 `CTWR`(Change Tracking Writer) 백그라운드 프로세스를 띄우고, 지정한 경로에 BCT 파일(최소 약 10MB부터 시작, 데이터파일 크기·노드 수에 비례해 증가)을 만든다.

1. **변경 기록**: 데이터 블록이 버퍼 캐시에서 변경되거나 Direct Path Write가 발생할 때, 변경된 블록의 DBA(Data Block Address)가 메모리 상의 CTWR 버퍼(Large Pool 우선 사용, 부족 시 Shared Pool)에 기록되고 `CTWR`이 BCT 파일의 비트맵에 비트를 1로 세운다.
2. **8개 버전 비트맵 슬롯**: BCT 파일은 데이터파일별로 **최대 8개의 백업 시점 비트맵**을 보관한다. Level 0 또는 Level 1 백업이 한 번 수행될 때마다 새 비트맵 슬롯이 하나 소비된다.
3. **Level 1 실행 시**: RMAN은 데이터파일 전체를 스캔하는 대신 BCT 비트맵을 먼저 읽어 **`1`로 표시된 블록만 골라서 읽는다.**
4. **8회 초과 시 함정**: 만약 Level 0 백업을 다시 받지 않은 상태에서 Level 1(또는 기타 증분 기준 백업)을 **8번 넘게** 돌리면, 가장 오래된 비트맵이 덮어쓰여 RMAN이 기준 시점 이후 변경분을 추적할 수 없게 되고 **조용히 전체 데이터파일 스캔으로 폴백(Fallback)** 한다.

---

## 3. 실무에서 자주 터지는 운영 실수 5가지

### ① BCT 파일은 켰는데 `V$BACKUP_DATAFILE`에서 `USED_CHANGE_TRACKING = NO`
- **원인**: 위에서 말한 **8개 비트맵 초과**가 가장 흔하다. 일간 Level 1을 10일 연속 돌리거나, 수동 아카이브·테스트 백업이 기준 SCN을 쪼개 먹으면 가장 오래된 Level 0 기준 비트맵이 사라진다.
- **대응**: 주간 Level 0 주기 안에 Level 1 누적 횟수가 7회를 넘지 않게 스케줄링한다(주 1회 Level 0 + 주 6회 Level 1이면 7슬롯으로 안전).

### ② RAC 환경에서 BCT 파일을 로컬 디스크에 둔 경우
- **원인**: RAC(2노드 이상)에서는 모든 노드의 `CTWR`이 **동일한 단일 BCT 파일**에 접근해야 한다. ASM이나 공유 클러스터 파일시스템(`+FRA` 등)이 아닌 로컬 경로에 두면 노드 2에서 변경된 블록 추적이나 마운트에 실패한다.
- **대응**: 반드시 ASM 디스크 그룹 또는 모든 RAC 노드가 마운트한 공유 스토리지에 위치시킨다.

### ③ Large Pool 부족으로 Shared Pool 침범 및 `CTWR` 대기
- **원인**: BCT 활성화 시 메모리 버퍼가 Large Pool에 할당되는데, `LARGE_POOL_SIZE`가 너무 작거나 `SGA_TARGET` 여유가 없으면 Shared Pool에서 메모리를 끌어다 쓰다 경합이 난다.
- **대응**: BCT 활성화 전후 `V$SGASTAT`에서 `CTWR` 관련 메모리 점유와 `Large Pool` 여유 공간을 확인한다.

### ④ Standby DB(Active Data Guard) 오프로드 백업 시 라이선스·설정 누락
- **원인**: Physical Standby에서 BCT를 켜고 증분 백업을 오프로드하려면 Active Data Guard 옵션 라이선스 및 Standby 쪽 별도 BCT 활성화가 필요하다.

### ⑤ BCT 파일 손상·디스크 풀 시 운영 영향 오해
- **원칙**: BCT 파일이 깨지거나 디스크 공간이 부족해도 **DB 데이터 자체의 정합성에는 영향이 없다.** 다만 `CTWR` 오류로 백업 성능이 떨어지거나 알럿 로그에 경고가 쌓이므로, 이상 시 즉시 BCT를 껐다 다시 켜서 재생성하면 된다(다음 Level 0 이후부터 다시 추적 시작).

---

## 4. 실무 SQL & RMAN 검증 명령

### ① 현재 BCT 상태 및 파일 위치·크기 확인
```sql
SELECT status, filename, ROUND(bytes / 1024 / 1024, 2) AS size_mb
FROM v$block_change_tracking;
```

### ② 실제 최근 백업에서 BCT가 쓰였는지 확인 (가장 중요)
`USED_CHANGE_TRACKING`이 `YES`여야 실제로 BCT 효과를 본 것이다. `BLOCKS_READ` 대비 `DATAFILE_BLOCKS` 비율로 스캔 절감률도 바로 계산할 수 있다.
```sql
SELECT file#,
       incremental_level,
       completion_time,
       used_change_tracking,
       blocks_read,
       datafile_blocks,
       ROUND(blocks_read / NULLIF(datafile_blocks, 0) * 100, 2) AS read_pct
FROM v$backup_datafile
WHERE incremental_level > 0
  AND completion_time > SYSDATE - 7
ORDER BY completion_time DESC, file#;
```

### ③ BCT 활성화 / 안전하게 재생성(비활성화 후 재활성화)
```sql
-- OMF(Oracle Managed Files) 또는 ASM 디스크 그룹 사용 시 권장
ALTER DATABASE ENABLE BLOCK CHANGE TRACKING
  USING FILE '+FRA/PRODDB/changetracking/bct.dbf' REUSE;

-- 문제 발생 시 즉시 비활성화 (무중단)
ALTER DATABASE DISABLE BLOCK CHANGE TRACKING;
```

---

## 5. 운영 적용 체크리스트

1. **활성화 전**: `V$SGASTAT` Large Pool 여유 확인 + RAC라면 반드시 `+FRA` 등 공유 경로 지정.
2. **스케줄 설계**: `Level 0` 주기 내 `Level 1` 횟수를 **7회 이하**로 제한해 8비트맵 슬롯 고갈 방지.
3. **적용 후 1회차**: BCT를 켠 직후 **최소 1번의 `Level 0` 백업**이 끝나야 그 다음 `Level 1`부터 `USED_CHANGE_TRACKING = YES`로 탄다.
4. **주간 점검**: `V$BACKUP_DATAFILE`에서 `read_pct`가 갑자기 `100%`로 튀고 `USED_CHANGE_TRACKING = NO`로 찍히는 파일이 없는지 확인한다.

---

*추천 블로그 제목 (네이버/티스토리용)*
1. `Oracle RMAN 증분 백업이 느릴 때 — Block Change Tracking(BCT) 8슬롯 원리와 실전 점검 SQL`
2. `RMAN Level 1인데 왜 풀스캔할까? BCT(CTWR) 장애 패턴 5가지와 확인 쿼리`

*추천 태그*: `Oracle, RMAN, BCT, BlockChangeTracking, 증분백업, 오라클백업, DBA, 데이터베이스운영, 성능튜닝, CTWR`

---

> 이 내용을 포함한 Oracle·PostgreSQL 실무 진단 치트시트와 무료 웹 미니툴 5종은 [미니데이터 도구 허브](/tools/)와 [스토어(/shop/)](/shop/)에서도 바로 확인하실 수 있습니다.
