---
title: "쿠버네티스에서 PostgreSQL 3노드 HA 클러스터 운영 — CloudNativePG와 Prometheus 알람 10종 설계"
date: 2026-12-11
series: "연구노트 12 · K8s DB & 모니터링"
tags: [Kubernetes, CloudNativePG, PostgreSQL, Prometheus, HA, 모니터링]
summary: "쿠버네티스에서 DB를 운영한다면 답해야 할 질문은 셋이다. 무엇을 선언하고(Cluster CR 1개), 무엇을 감시하고(PrometheusRule 알람 10종), 알람이 울리면 무엇을 먼저 보는가(진단→조치→확인 런북). 191줄 매니페스트·440줄 알람 규칙·27패널 대시보드와, 그 셋의 메트릭 계약을 기계로 검사하는 검증기까지 설계한 기록."
cards: [assets/2026-12-11-k8s-cnpg/01.png, assets/2026-12-11-k8s-cnpg/02.png, assets/2026-12-11-k8s-cnpg/03.png, assets/2026-12-11-k8s-cnpg/04.png, assets/2026-12-11-k8s-cnpg/05.png]
source: "2026-12-11_k8s-cnpg-모니터링-게시본.md"
---

> **연구노트 12 · Kubernetes 위의 PostgreSQL HA + DBA 모니터링**
> 환경: CloudNativePG Operator v1.25+, PostgreSQL 16.6 (`ghcr.io/cloudnative-pg/postgresql:16.6`), kind 워커 3대, kube-prometheus-stack
> 읽은 것: CloudNativePG 문서(백업/복구, 모니터링, anti-affinity, Barman Cloud Plugin), PostgreSQL 문서(Monitoring, Routine Vacuuming, Transaction ID Wraparound), Prometheus alerting rules, Grafana provisioning
> 매니페스트·알람·대시보드·검증기: [github.com/jjm14ggd-max/k8s-db-monitoring-lab](https://github.com/jjm14ggd-max/k8s-db-monitoring-lab) (MIT)
> 결론부터: 쿠버네티스에서 DB를 운영한다면 답해야 할 질문은 세 개다. **무엇을 선언하고(1개), 무엇을 감시하고(10개), 알람이 울렸을 때 무엇을 먼저 보는가(3단계).** 이 글은 그 셋을 코드로 적어 본 기록이다.

---

## 1. 시작 — 매니페스트는 "설치해 봤다"까지만 말해 준다

쿠버네티스에서 DB를 돌리는 글은 이미 많다. 대부분 `StatefulSet` 하나와 `Service` 하나로 끝난다. 그 글을 따라 하면 파드는 뜬다. 그런데 다음 질문에는 답이 없다.

- primary가 죽으면 **누가** 스탠바이를 승격하는가
- 승격된 뒤 애플리케이션은 **어느 주소**로 붙는가
- 스탠바이가 두 개 있었는데 하나만 붙어 있으면 **어떻게 아는가**
- 백업이 3일 전부터 실패하고 있으면 **무엇이 알려 주는가**

DB를 운영한다는 건 파드를 띄우는 일이 아니라 이 네 줄에 답을 갖고 있는 일이다. 그래서 이번 랩은 "설치"가 아니라 **"선언 + 감시 + 런북"** 세 층으로 만들었다.

```
manifests/cnpg-cluster.yaml           CloudNativePG PostgreSQL 3노드 HA (선언 1개, 191줄)
monitoring/postgres-alerts.yaml       PrometheusRule 10종 (PromQL + 런북, 440줄)
monitoring/grafana-dba-dashboard.json Grafana 임포트용 DBA 대시보드 (패널 27개)
scripts/validate.py                   위 세 파일의 "계약"을 검사하는 검증기 (376줄)
```

핵심 산출물이 네 개뿐인 것은 의도다. 알람과 대시보드가 **같은 메트릭 이름**을 쓰는지 기계가 검사할 수 있을 만큼 작아야 6개월 뒤에도 썩지 않는다. 이 판단은 9장에서 다시 이야기한다.

---

## 2. 왜 StatefulSet을 직접 쓰지 않는가

`StatefulSet`으로 PostgreSQL HA를 만들면 내가 직접 해야 하는 일은 이렇다.

| 해야 할 일 | StatefulSet 직접 작성 | CloudNativePG Operator |
|---|---|---|
| 초기화(`initdb`)·계정·DB 생성 | initContainer + 스크립트 | `bootstrap.initdb` 블록 |
| 스트리밍 복제 설정 | `pg_basebackup` + `primary_conninfo` 수동 | 인스턴스 생성 시 자동 |
| primary 죽었을 때 승격 | **내가 만든 스크립트가 판단**(그게 제일 위험하다) | 오퍼레이터가 판단·승격 |
| 서비스 엔드포인트 이동 | readiness를 직접 꼬아야 함 | `-rw` / `-ro` / `-r` 서비스 자동 관리 |
| 죽은 스탠바이 재구축 | PVC 정리·재조인 절차 수작업 | `kubectl cnpg destroy/join` |
| 백업·PITR | CronJob + WAL 아카이빙 스크립트 | `barmanObjectStore` 선언 |
| 버전 업그레이드 | 순서·역할 전환을 손으로 | `primaryUpdateMethod: switchover` |

표의 3번째 줄이 결정적이다. **"누가 primary를 승격할 것인가"** 를 직접 스크립트로 쓰면, 그 스크립트가 split-brain을 만들지 않는다는 것을 내가 증명해야 한다. 오퍼레이터는 이 문제를 릴리스마다 다듬어 왔고, 나는 그 판단을 빌려 쓰는 쪽을 택했다.

대신 **오퍼레이터가 대신해 주지 않는 것**을 분명히 해 두었다. RPO가 몇 초인지, 알람 임계값이 얼마인지, 알람이 울리면 무엇을 먼저 볼지는 오퍼레이터가 정하지 않는다. 그게 DBA의 몫이고, 이 글의 5~8장이 그 부분이다.

```yaml
# manifests/cnpg-cluster.yaml (발췌)
apiVersion: postgresql.cnpg.io/v1
kind: Cluster
metadata:
  name: pg-orders
  namespace: database
spec:
  instances: 3
  imageName: ghcr.io/cloudnative-pg/postgresql:16.6
  primaryUpdateMethod: switchover      # 새 파드가 따라잡은 뒤 역할을 넘긴다
  primaryUpdateStrategy: unsupervised  # 오퍼레이터가 스스로 수행
```

`primaryUpdateMethod: switchover`는 설정이나 이미지를 바꿀 때 primary를 **새 파드가 WAL을 다 따라잡은 뒤에** 역할을 넘긴다는 뜻이다. 쓰기 중단이 초 단위로 끝난다. `restart`는 더 빠르지만, 매 변경마다 failover와 같은 유실 위험을 진다. 야간에 사람이 개입하지 않는다는 전제(`unsupervised`)를 택한 이상, 위험한 쪽을 기본값으로 둘 이유가 없었다.

`enableSuperuserAccess: true`는 **랩에서만** 켠 값이다. `pg_wal_replay_pause()`로 복제 지연을 만들거나 `pg_terminate_backend()`로 세션을 정리하는 장애 재현에 필요하다. 운영 클러스터에서는 `false`로 두고 인증서 기반 접속만 허용하는 것을 전제로 매니페스트에 주석을 달아 두었다(11장 체크리스트).

---

## 3. 토폴로지 — 3대, 그리고 그 3대가 같은 노드에 있지 않다는 보장

```
                    Kubernetes · namespace: database
 ┌───────────────────────────────────────────────────────────────────────┐
 │  app / batch ──▶ Service pg-orders-rw ──▶  pg-orders-1  (primary)     │
 │                                             PVC 50Gi + WAL 10Gi       │
 │                                    streaming WAL (async)              │
 │                        ┌───────────────────────┴───────────────┐      │
 │                        ▼                                       ▼      │
 │              pg-orders-2 (standby)                  pg-orders-3 (standby)
 │                                                                       │
 │  CNPG operator ──reconcile──▶ Cluster CR (인스턴스 수·역할·백업을 계속 맞춤)
 └───────────────────────────────────────────────────────────────────────┘
                              WAL + base backup │
                                                ▼
                 s3://minidata-pg-backups/pg-orders  (retention 30d, PITR)
```

애플리케이션은 **`-rw` 서비스 하나만** 본다. primary가 죽으면 오퍼레이터가 스탠바이를 승격하고 서비스 엔드포인트를 새 primary로 바꾼다. 앱이 하는 일은 재연결뿐이다. `-ro`(읽기 전용)와 `-r`(모든 인스턴스) 서비스도 오퍼레이터가 만들어 주므로, 읽기 분산을 붙일 때도 앱이 파드 IP를 알 필요가 없다.

### 3.1 인스턴스 수를 3으로 정한 이유

| 구성 | 한 대 장애 시 | 노드 유지보수 중 | 비용 |
|---|---|---|---|
| 2 (primary + standby 1) | 승격 후 **승격 후보 0대** | HA가 사라짐 | 기준 |
| **3 (primary + standby 2)** | primary + 승격 후보 1대 유지 | 1대 drain 가능(4노드 이상일 때) | 1.5배 |
| 5 | AZ 손실에도 quorum 여유 | 2대 drain 가능 | 2.5배 |

2대로는 "이중화했다"는 말이 반쪽이 된다. 한 대가 죽는 순간 다음 한 대가 죽으면 끝이기 때문이다. 3대는 **최소한의 HA**이고, 5대는 비용이 1.6배 이상 뛴다. 랩은 3대로 잡았다.

### 3.2 `preferred`가 아니라 `required`를 쓴 이유

```yaml
affinity:
  enablePodAntiAffinity: true
  topologyKey: kubernetes.io/hostname
  podAntiAffinityType: required
```

`preferred`는 스케줄러에게 "가능하면 흩어 달라"고 부탁하는 것이다. 노드가 부족하면 **한 노드에 3개가 몰려도 그냥 뜬다.** 그 상태는 HA가 아니라 "HA인 줄 알았는데 한 노드에 몰려 있는" 상태이고, 노드 하나가 죽으면 클러스터 전체가 같이 죽는다.

`required`는 반대다. 노드가 부족하면 세 번째 파드가 **Pending으로 남는다.** 서비스는 2대로 돌지만, 그 Pending이 곧 "지금 HA가 아니다"라는 신호다. 조용히 몰려서 뜨는 것보다 시끄럽게 안 뜨는 편이 낫다.

이 선택 때문에 랩 클러스터도 워커 3대가 필요하다(`lab/kind-3node.yaml` — control-plane 1 + worker 3). 워커가 2대면 세 번째 파드가 Pending에 남고, 그게 정상 동작이다.

여기에 AZ 분산을 한 겹 더 얹었다. `additionalPodAntiAffinity`로 `topology.kubernetes.io/zone`을 `preferred`(weight 100)로 두었다. kind/minikube에는 zone 라벨이 없어 무시되지만, EKS/GKE에서는 노드 단위보다 zone 단위 분산이 실제 장애 격리 단위다.

---

## 4. 스토리지 — WAL 볼륨을 왜 따로 두는가

```yaml
storage:
  size: 50Gi
  resizeInUseVolumes: true
walStorage:
  size: 10Gi
```

WAL을 데이터와 같은 볼륨에 두면, 대량 배치나 인덱스 재생성으로 WAL이 몰릴 때 **데이터 볼륨의 IOPS를 같이 잡아먹는다.** 체크포인트가 밀리고, 그게 다시 복제 지연으로 이어진다(8장 알람 #1). 볼륨을 나누면 WAL 쓰기가 데이터 읽기·쓰기와 다른 큐를 쓴다.

대가는 두 가지다.

1. 볼륨이 하나 더 늘어난다(비용).
2. **WAL 볼륨이 먼저 차도 똑같이 쓰기가 멈춘다.** 그래서 PVC 사용률 알람(#7)은 두 볼륨을 모두 대상으로 잡았다(`persistentvolumeclaim=~"pg-orders-.*"`).

`resizeInUseVolumes: true`는 80% 알람을 받았을 때 **재기동 없이** 볼륨을 늘리는 경로다. StorageClass가 `allowVolumeExpansion`을 지원해야 하고, EKS gp3 / GKE premium-rwo는 지원한다. 이 경로가 없으면 80% 알람이 울려도 할 수 있는 일이 "새 클러스터로 이전"밖에 없다.

`storageClass`는 일부러 비워 두었다. EKS는 gp3, GKE는 premium-rwo, kind는 local-path, minikube는 standard — 클러스터마다 기본값이 다르고, 매니페스트에 하나를 박으면 다른 환경에서 조용히 다른 스토리지가 붙는다.

---

## 5. 사이징 — 2GiB에서 150 커넥션이 나오는 계산

리소스는 감이 아니라 예산에서 나온다. 랩은 2GiB / 2 vCPU 상한에서 3파드가 노트북 kind에 들어가는 크기로 잡았다.

| 파라미터 | 랩 값 | 근거 |
|---|---|---|
| `shared_buffers` | 512MiB | 메모리의 25% (PostgreSQL 관행) |
| `effective_cache_size` | 1536MiB | 메모리의 75% — 플래너에게 "OS 캐시까지 포함해 이만큼 있다"고 알려주는 **값(할당 아님)** |
| `max_connections` | 150 | (2GiB − 512MiB − 0.75GiB 여유) ÷ 백엔드 평균 5MiB ≈ 153 → 150 |
| `work_mem` | 4MiB | (메모리 × 25%) ÷ max_connections ≈ 3.4MiB → 4MiB |
| `maintenance_work_mem` | 128MiB | autovacuum·인덱스 생성이 동시에 쓰는 양 |
| requests / limits | 500m·1Gi / 2·2Gi | 랩은 노드 자원을 아끼려 requests를 낮게. **운영은 requests=limits(Guaranteed)** |

메모리 예산을 다시 세워 보면 이렇다.

```
shared_buffers        512 MiB
백엔드 150 × 5 MiB    750 MiB
maintenance_work_mem  128 MiB
OS·모니터링 등        600 MiB
─────────────────────────────
합계                1,990 MiB  ≈ 1.94 GiB  (2GiB의 95%)
```

딱 맞는다. 그래서 **`max_connections`를 더 올리려면 `shared_buffers`를 줄이거나 PgBouncer로 동시 세션을 줄여야 한다.** 이 계산이 8장 커넥션 포화 알람(#3)의 런북에 그대로 들어간다. 알람과 파라미터가 같은 산수에서 나오면, 알람이 울렸을 때 "무엇을 얼마나 바꿀지"가 바로 나온다.

운영 예시(8GiB / 4 vCPU)는 `shared_buffers 2GiB`, `max_connections 300`, `work_mem 16MiB`, `effective_cache_size 6GiB`, requests=limits다.

파라미터에서 눈여겨볼 나머지:

- `log_min_duration_statement: 1000`, `log_lock_waits: on`, `log_checkpoints: on`, `track_io_timing: on` — **알람이 울렸을 때 "무엇이" 그랬는지 로그에 남겨 둔다.** 사후 분석 비용을 미리 지불하는 셈이다.
- `shared_preload_libraries: pg_stat_statements` — 상위 쿼리 분석은 재기동 없이 켤 수 없으므로 처음에 켠다.
- `autovacuum_vacuum_scale_factor: 0.05` — 기본 0.2는 큰 테이블에서 너무 늦게 돈다. XID 소진과 블로트를 늦추는 쪽으로 조금 더 자주 돌린다.
- `dataChecksums: true` — 손상 조기 발견. 신규 클러스터에서만 켤 수 있으므로 처음에 켠다.

---

## 6. 백업 — "있다"가 아니라 "복구된다"

```yaml
backup:
  target: prefer-standby
  retentionPolicy: "30d"
  barmanObjectStore:
    destinationPath: s3://minidata-pg-backups/pg-orders
    endpointURL: https://s3.ap-northeast-2.amazonaws.com
    wal:
      compression: gzip
      maxParallel: 4
    data:
      compression: gzip
      jobs: 2
```

설계 판단은 세 가지다.

**1) base backup을 standby에서 뜬다 (`target: prefer-standby`).** primary에서 백업을 뜨면 그 I/O와 버퍼 캐시가 업무 쿼리와 경쟁한다. standby에서 뜨면 primary는 영향이 없고, 대신 백업 시점의 복제 지연이 곧 백업의 신선도가 된다. 그 지연은 이미 알람 #1이 감시하고 있다.

**2) retention 30d.** 30일은 "잘못된 배치를 발견하는 데 걸리는 시간"에서 나온 값이다. 데이터를 잘못 지운 것을 3일 만에 알면 7일 보존으로 충분하지만, 월말 정산에서야 발견하는 사고가 실제로 더 흔하다. 짧으면 S3 비용이 줄고 복구 가능 범위도 줄어든다. 그 교환을 30일로 정했다.

**3) 백업의 성공 판정을 WAL 아카이빙에 둔다.** base backup만 성공하고 WAL 아카이빙이 끊기면, 복구할 수 있는 시점은 마지막 base backup까지다. PITR 범위가 끊긴 것이다. 그래서 **WAL 아카이빙 실패를 critical 알람(#8)** 으로 두었다. 백업 성공률이 아니라 **복구 가능 범위**가 지표다.

### 6.1 in-tree barman은 이관 중이다

`spec.backup.barmanObjectStore`는 CNPG 1.25부터 deprecated이고, 이후 릴리스에서 제거 예정이다. 권장 경로는 **Barman Cloud Plugin**이다. `ObjectStore` CRD를 만들고 `Cluster.spec.plugins`로 연결하면 백업/복구 로직이 오퍼레이터 밖으로 나오고, 오브젝트 스토어 정책을 한 곳에서 관리할 수 있다.

그래서 랩에는 두 형태를 다 두었다. `manifests/cnpg-cluster.yaml`은 in-tree(지금도 동작), `manifests/barman-cloud-objectstore.yaml`은 플러그인 방식(63줄, `barmancloud.cnpg.io/v1`). **둘을 동시에 적용하면 백업 설정이 두 곳에 존재하게 되므로, 이관할 때는 in-tree 블록을 먼저 제거한다.** 플러그인을 설치하지 않았다면 그 파일은 적용하지 않는다 — 클러스터가 대기 상태가 된다. 이 주의를 파일 주석에 적어 둔 이유는, 6개월 뒤의 내가 순서를 잊기 때문이다.

---

## 7. 관측 경로 — 지표는 한 곳, 알람은 한 곳

```
 각 파드 :9187 (CNPG 내장 exporter)  ── PodMonitor ────┐
 kubelet (volume stats)              ── ServiceMonitor ─┤
                                                        ▼
                                                   Prometheus ──▶ Alertmanager ──▶ Slack / PagerDuty
                                                        │
                          PrometheusRule (알람 10종) ────┘
                                                        │
                                                        └──▶ Grafana (대시보드 27 패널)
```

`monitoring.enablePodMonitor: true` 한 줄이면 오퍼레이터가 PodMonitor를 만들고, 파드마다 exporter가 붙는다. **노드가 죽어도 나머지 2대의 지표는 계속 들어온다** — 이게 노드 단위 exporter를 따로 두지 않은 이유다.

별도 `postgres_exporter`는 두지 않았다. 지표 출처가 하나여야 "이 숫자가 어디서 왔나"를 물을 때 답이 하나다. 대신 **디스크 사용률만은 kubelet 지표**(`kubelet_volume_stats_*`)를 섞었다. PostgreSQL은 자기 볼륨이 얼마나 찼는지 모른다. DB 내부 지표만 보면 **볼륨이 차는 것을 놓친다.**

### 7.1 알람이 안 오는 가장 흔한 이유

kube-prometheus-stack을 기본값으로 설치하면, Prometheus가 `release: kube-prometheus-stack` 라벨이 붙은 것만 수집한다. CNPG가 만든 PodMonitor와 내가 쓴 PrometheusRule에는 그 라벨이 없으므로 **조용히 무시된다.** 파드는 잘 돌고, 대시보드는 비어 있고, 알람은 영원히 울리지 않는다. 에러도 안 난다.

```bash
helm upgrade --install kps prometheus-community/kube-prometheus-stack \
  -n monitoring --create-namespace \
  --set prometheus.prometheusSpec.podMonitorSelectorNilUsesHelmValues=false \
  --set prometheus.prometheusSpec.ruleSelectorNilUsesHelmValues=false \
  --set prometheus.prometheusSpec.serviceMonitorSelectorNilUsesHelmValues=false
```

이 세 줄이 랩 설치 절차에서 가장 중요한 부분이다. 설치 후에는 Prometheus UI에서 `cnpg_collector_up`으로 인스턴스 3개가 보이는지, Status → Rules에서 `cnpg.ha` 그룹이 보이는지를 **눈으로 확인**한다.

---

## 8. 알람 10종 — 증상이 아니라 조치할 수 있는 지점에 건다

알람은 세 그룹으로 나눴다. 가용성(`cnpg.ha`, 6종) · 용량(`cnpg.capacity`, 1종) · 백업·무결성(`cnpg.backup`, 3종). 그룹마다 `interval: 30s`, 모든 알람에 `for`(지속시간)가 있다. **절대값 하나로 끝나는 알람은 하나도 없다.**

| # | 알람 | 임계값 | `for` | severity | 왜 이 값인가 |
|---|---|---|---|---|---|
| 1 | 복제 지연 `CNPGReplicationLagHigh` | `lag > 5s` | 2m | warning | async 복제에서 lag이 곧 **RPO**다. 5초 = "장애 시 최대 5초 유실"을 받아들인다는 선언. 2분은 체크포인트 폭주로 튀는 값을 거른다 |
| 2 | 장기 트랜잭션 `CNPGLongRunningTransaction` | `max_tx > 60s` | 2m | warning | 60초 넘는 트랜잭션은 autovacuum을 막고(xmin 고정) 블로트·XID 소진을 앞당기며 DDL을 대기시킨다. OLTP에서 60초는 정상 업무가 아니다. 10분 지속이면 critical 승격 |
| 3 | 커넥션 포화 `CNPGConnectionSaturationHigh` | `used/max > 85%` | 5m | warning | 남은 15%는 슈퍼유저 예약(기본 3) + 모니터링 + 운영자 psql + 풀러 관리 접속 몫. 100%에 닿으면 신규 접속 거부로 *장애처럼* 보이지만, 85%면 아직 줄일 시간이 있다 |
| 4 | 데드락 `CNPGDeadlockDetected` | `increase > 0` (10m) | 0m | warning | 데드락은 세션을 죽여서 없애는 게 아니라 **락 획득 순서를 고쳐서** 없앤다. 이미 발생한 사실이므로 지연할 이유가 없다 |
| 5 | **XID 래프어라운드** `CNPGTransactionIDWraparoundRisk` | `age/2^31 > 70%` | 5m | **critical** | 2^31의 70% ≈ 15.0억. 1,000 tx/s면 남은 30%(6.4억)를 7.5일, 10,000 tx/s면 **18시간**에 소진한다. 넘기면 쓰기가 멈춘다 |
| 6 | 캐시 히트율 급락 `CNPGCacheHitRatioDrop` | `< 90%` **AND** 1시간 대비 `5%p↓` | 10m | warning | 90%만 보면 한산한 새벽에 비율이 흔들려도 울린다. 절대값 + 추세를 함께 요구해 오탐을 줄였다. OLTP 정상은 99%대 |
| 7 | PVC 사용률 `CNPGPersistentVolumeFillingUp` | `> 80%` | 10m | warning | 100%에서 쓰기가 멈춘다. VACUUM FULL은 테이블 크기만큼, 인덱스 재생성은 인덱스 크기만큼 여유를 더 요구한다. 80%에서 시작해 90% 전에 확장을 끝낸다 |
| 8 | WAL 아카이빙 실패 `CNPGWALArchiveFailing` | `increase > 0` (15m) | 5m | **critical** | 아카이빙 실패 = **PITR 범위가 끊겼다.** 게다가 `pg_wal`이 쌓여 디스크 고갈 → 쓰기 정지로 이어진다 |
| 9 | 인스턴스 부족 `CNPGInstanceDown` | `desired − up > 0` | 5m | **critical** | 파드가 사라진 경우와, 파드는 있는데 exporter가 DB에 못 붙는 경우를 함께 잡는다. 5분은 rolling switchover의 짧은 공백을 거른다 |
| 10 | 스트리밍 스탠바이 부족 `CNPGStreamingReplicasDegraded` | `< instances − 1` | 5m | warning | 파드는 살았는데 복제가 끊긴 상태(네트워크·슬롯·복구 실패). **이 상태에서 failover하면 뒤처진 스탠바이로 승격되어 데이터가 유실된다.** `instances-1`로 비교해 클러스터 크기를 바꿔도 규칙이 따라간다 |

10종 중 critical은 3개(#5, #8, #9)다. critical은 호출, warning은 업무 채널로 라우팅하는 것을 전제로 했다.

### 8.1 "임계값을 어떻게 정했나"를 묻는다면

1. **SLO에서 역산한다.** lag 5초는 RPO 목표에서, PVC 80%는 "확장에 걸리는 시간 × 증가 속도"에서 나온다.
2. **여유를 남기는 지점을 계산한다.** 커넥션 85%는 "장애 대응에 필요한 접속 몫"이고, XID 70%는 "남은 30%를 소진하는 데 걸리는 시간"이다.
3. **오탐을 먼저 줄인다.** `for`, 두 조건(절대값 + 추세), `clamp_min`으로 0 나눗셈 방지. 알람이 하루에 몇 번 울리는지 세어 보고 조정한다.
4. **알람이 울리면 할 일이 없으면 그 알람은 지운다.** 런북 없는 알람은 소음이다.

### 8.2 XID는 왜 "남은 시간"이 아니라 "비율"인가

XID 래프어라운드는 남은 시간이 처리량에 반비례해서 줄어드는 유일한 항목이다. 같은 30%가 1,000 tx/s에서는 7.5일이지만 10,000 tx/s에서는 18시간이다. 시간으로 알람을 걸면 트래픽이 늘어난 팀에서만 늦게 울린다. 그래서 `100 * xid_age / 2147483647`이라는 비율로 걸고, 70%에서 critical을 띄운다.

이 알람의 런북은 "무엇이 XID를 붙잡고 있는가"를 찾는 순서다.

```sql
-- 1) 가장 오래된 데이터베이스부터
SELECT datname, age(datfrozenxid) FROM pg_database ORDER BY 2 DESC;

-- 2) xmin을 고정한 세션 (장기 트랜잭션)
SELECT pid, age(backend_xmin), left(query,80)
FROM pg_stat_activity WHERE backend_xmin IS NOT NULL ORDER BY 2 DESC;

-- 3) WAL을 붙잡은 비활성 복제 슬롯
SELECT slot_name, active,
       pg_size_pretty(pg_wal_lsn_diff(pg_current_wal_lsn(), restart_lsn))
FROM pg_replication_slots WHERE NOT active;

-- 4) 미완료 prepared transaction
SELECT * FROM pg_prepared_xacts;
```

이 네 개를 지우고 `VACUUM (FREEZE)` 우선순위 테이블을 정리하는 것이 조치다. 90%를 넘으면 maintenance window를 잡고 단일 사용자 모드 freeze를 검토한다.

### 8.3 PromQL에서 신경 쓴 것

**(1) 커넥션 포화는 pod 단위로 계산한다.** 클러스터 합계로 나누면 스탠바이 연결이 섞여 비율이 희석된다.

```promql
sum by (pod) (cnpg_backends_total)
/
max by (pod) (cnpg_pg_settings_setting{name="max_connections"})
```

**(2) 캐시 히트율은 두 조건이다.** 절대값 미만 AND 1시간 전 대비 하락폭 초과. `offset 5m`으로 "5분 전에 끝난 1시간"과 현재 5분을 비교해, 창이 겹쳐 스스로를 상쇄하지 않게 했다.

**(3) 트래픽이 0이 될 수 있는 비율에는 `clamp_min(…, 1)`.** 새벽에 트래픽이 끊기면 분모가 0이 되어 NaN/Inf가 나오고, 그 값이 임계값 비교에서 조용히 이상하게 동작한다.

**(4) 규칙 `expr`에는 Grafana 변수(`$cluster`)를 쓰지 않는다.** 규칙은 전체 클러스터에 적용되고, 대상은 라벨(`cluster`, `namespace`)로 좁힌다. 검증기가 이걸 금지 규칙으로 잡고 있다(9장).

### 8.4 런북은 세 단계로 쓴다

알람 하나에 붙는 런북의 형식은 항상 같다.

```
진단 SQL → 조치 → 확인
```

예를 들어 #10 스트리밍 스탠바이 부족이면 이렇다.

1. **진단** — primary에서 `SELECT client_addr, state, sync_state, write_lag, flush_lag, replay_lag FROM pg_stat_replication;` → `state`가 `streaming`이 아닌 행을 찾는다.
2. **조치** — 복제 슬롯 상태와 WAL 보존을 확인하고, 스탠바이가 오래됐으면 `kubectl cnpg destroy` 후 재조인한다. 재구축 중에도 primary는 계속 쓰기 가능하다.
3. **확인** — `state = streaming`인 행이 `instances - 1`개로 돌아왔는지, 알람이 해소됐는지.

이 세 단계를 파일 주석과 `annotations.runbook`에 **동시에** 남겼다. 주석은 읽는 사람을 위한 것이고, annotation은 Alertmanager가 Slack으로 보낼 때 같이 따라가는 것이다. `runbook_url`은 사내 런북 주소 자리표시자다 — 공개 저장소에 내부 주소를 넣지 않는다.

---

## 9. 메트릭 계약 — 화면은 멀쩡한데 알람이 안 울리는 상태를 막는 법

알람이 `cnpg_pg_database_xid_age`를 보고, 대시보드가 `cnpg_pg_database_xid_ages`를 보면 무슨 일이 생길까. 대시보드는 **빈 패널**을 보여 주고, 알람은 **영원히 울리지 않는다.** 둘 다 에러를 내지 않는다. 이건 6개월 뒤에 장애가 났을 때 발견된다.

그래서 랩은 메트릭 목록을 **계약**으로 고정했다. `scripts/validate.py`의 `METRIC_CONTRACT`에 20개 메트릭과 출처(exporter / kubelet)를 적고, 알람과 대시보드가 계약 밖의 이름을 쓰면 실패로 처리한다.

검증기는 376줄이고, 다섯 블록으로 되어 있다.

| 블록 | 검사하는 것 |
|---|---|
| 1) 클러스터 | 인스턴스 3, `required` anti-affinity, WAL 볼륨 분리, requests/limits, initdb secret 참조, `enablePodMonitor`, barman `s3://`·자격증명 참조, **평문 password 부재**, CRD가 모르는 spec 키(오타로 조용히 무시되는 설정) |
| 2) 알람 | 10종인지, 이름 중복, `for` 형식, severity, summary/description/runbook/runbook_url 존재, `expr`에 `$` 금지, 괄호·인용 균형, 알 수 없는 함수, **계약에 없는 메트릭** |
| 3) 대시보드 | JSON 파싱, `id: null`·고정 `uid`, 템플릿 변수 3종, 패널 id 중복, 24칸 격자 초과, 모든 target의 datasource, unit, thresholds 기저값 |
| 4) 교차 | **알람이 쓰는 메트릭이 대시보드에도 있는지**, 계약에만 있고 아무도 안 쓰는 메트릭이 없는지 |
| 5) (선택) 금지 문자열 | `MINIDATA_DENY=/path` 로 본명·회사명·계정 목록을 **저장소 밖에서** 받아 전체 파일 검사. 목록 자체를 커밋하지 않기 위한 구조 |

4번 블록이 이 랩의 핵심이다. 알람과 대시보드가 같은 숫자를 보는 것을 사람이 아니라 기계가 확인한다.

실제로 돌린 결과다.

```
$ python3 scripts/validate.py
· denylist 검사 건너뜀 (MINIDATA_DENY 미설정)
· Cluster  : instances=3, anti-affinity=required, backup=prefer-standby
· Alerts   : 10종 (critical=3)
· Dashboard: panels=27

✓ 검증 통과
```

CI에서는 [`.github/workflows/validate.yml`](https://github.com/jjm14ggd-max/k8s-db-monitoring-lab/blob/main/.github/workflows/validate.yml)이 push/PR마다 같은 검사를 돌린다. 의존성은 `pyyaml` 하나, 런타임은 Python 3.12다. 여기에 대시보드 JSON 문법(`python -m json.tool`)과 전체 YAML 파싱을 한 줄씩 더 붙였다.

---

## 10. 이 환경에서 확인한 것과, 클러스터에서 확인할 것

여기서 정직하게 적어야 할 부분이 있다. **이 랩을 만든 환경에는 컨테이너 런타임이 없다.** Docker도, kind도, kubectl도, promtool도 없다. 그래서 클러스터를 실제로 띄우지 못했고, 알람이 실제로 울리는 것도, `promtool check rules`도 돌리지 못했다.

대신 검증 범위를 나눠 적었다.

| 검증 항목 | 이 저장소에서 | 클러스터에서 |
|---|---|---|
| YAML 파싱·구조 | ✅ `scripts/validate.py` | — |
| JSON 문법·구조 | ✅ `json.tool` + `validate.py` | Grafana Import |
| PromQL 문법 | ⚠️ 괄호·함수·메트릭 계약까지만 | `promtool check rules monitoring/postgres-alerts.yaml` |
| 알람 발화 | ❌ | 10.1 드릴 |
| CNPG 기동·복제·failover | ❌ | 원 저장소 README 7장 절차 |
| 대시보드 렌더링 | ⚠️ 패널 구조 | Grafana에서 데이터 확인 |

없는 측정값을 지어내지 않는 것이 알람 설계보다 먼저다. 그래서 설치·드릴 절차는 "명령 단위"로 적어 두었고, 이 글에도 실행 결과가 아니라 **절차**로 싣는다.

### 10.1 알람을 실제로 울려 보기 (드릴 계획)

알람은 "만들었다"보다 "울리는 것을 봤다"가 증명이다. 난이도 순으로 계획을 세웠다.

| 대상 | 재현 | 확인 포인트 |
|---|---|---|
| #2 장기 트랜잭션 | `kubectl cnpg psql pg-orders -- -c "begin; select pg_sleep(90); commit;"` | 60초를 넘기고 2분 뒤 warning. 대시보드 "최장 트랜잭션"이 계단처럼 올라간다 |
| #3 커넥션 포화 | `pgbench -i -s 5 orders` 후 `pgbench -c 130 -T 120 orders` | 130/150 = 87% → 5분 뒤 알람. `pg_stat_activity` state 분포와 함께 본다 |
| #1 복제 지연 | 스탠바이에서 `select pg_wal_replay_pause();` 후 primary에서 `pgbench -c 8 -T 60 orders` | lag이 쌓이고 2분 뒤 알람. `pg_wal_replay_resume();`으로 해소 |
| #4 데드락 | 두 세션이 서로 반대 순서로 UPDATE | `deadlock detected` 로그 + 알람 1건. 한쪽이 자동 롤백된다 |
| #8 WAL 아카이빙 | 백업 Secret의 `ACCESS_KEY_SECRET`을 틀린 값으로 패치 | 15분 안에 실패 카운터 증가 → critical. 복구 후 수동 백업 1회 |
| #9 인스턴스 부족 | `instances: 4`로 패치 | desired 4 / up 3 → 5분 뒤 알람. 되돌리면 오퍼레이터가 정리 |
| #5 XID | **즉시 재현 불가** — 임계값을 0.01%로 낮춘 사본으로 경로만 확인하고 원복 | 실제 값은 `select age(datfrozenxid) from pg_database;` |
| #6 캐시 히트율 | 인위적으로 떨어뜨리기 어렵다 | 두 조건 중 하나만 만족하면 울리지 않는 것을 확인 |

데드락 드릴용 테이블은 먼저 만들어 둔다.

```sql
create table if not exists lab_deadlock(id int primary key, v int);
insert into lab_deadlock values (1,0),(2,0) on conflict do nothing;
```

알람 #5와 #6을 "재현 불가"로 적어 둔 것도 설계의 일부다. 억지로 재현하려고 임계값을 낮춘 채 끝내면, 그 알람은 다음 사람에게 "원래 안 울리는 알람"이 된다.

---

## 11. 운영으로 옮길 때 — hardening 체크리스트

랩과 운영의 차이는 클러스터 크기가 아니라 **경계**다. 이 랩은 재현 가능한 최소 구성이고, 아래 항목이 그 경계다.

- [ ] **TLS** — CNPG 자동 인증서 사용, `pg_hba`는 `hostssl`만, 앱은 `sslmode=verify-full`
- [ ] **superuser 차단** — `enableSuperuserAccess: false`, 앱 롤은 최소권한 + `CONNECTION LIMIT`, 운영자 접속은 인증서 기반
- [ ] **PgBouncer** — `Pooler` CRD(transaction pooling)를 앞에 두고 `max_connections`는 실제 동시 실행 수 기준으로 낮춘다. 커넥션 포화의 근본 해법
- [ ] **Secrets** — Sealed Secrets/External Secrets, S3 키 로테이션, 만료 알람
- [ ] **백업 리허설** — 월 1회 PITR 복구를 실제로 수행하고 RTO를 기록. **백업 성공률이 아니라 복구 성공이 지표**
- [ ] **AZ 분산** — `topology.kubernetes.io/zone` anti-affinity + 스토리지 zone 제약 확인
- [ ] **PDB** — 노드 drain 시 2대 이상 동시 축출을 막는 `PodDisruptionBudget`
- [ ] **QoS** — requests=limits(Guaranteed), memory limit ≥ `shared_buffers` + 백엔드 예산
- [ ] **NetworkPolicy** — 앱 네임스페이스 → 5432 인바운드만, 이그레스는 S3·DNS만
- [ ] **알람 라우팅** — critical은 호출, warning은 업무 채널. `InstanceDown`이 뜨면 같은 클러스터의 lag 알람을 **억제(inhibition)** 해 중복 호출을 막는다
- [ ] **런북 주소** — `runbook_url`을 실제 사내 런북으로 교체(현재는 자리표시자)

마지막 항목이 가장 자주 미뤄지는 부분이다. `runbook_url`이 자리표시자인 알람은, 새벽 3시에 링크를 눌렀을 때 404를 보여 준다.

---

## 12. 정리 — 쿠버네티스 DB 운영의 세 가지 질문

이 랩을 만들고 나서 정리된 것은 세 줄이다.

1. **무엇을 선언할 것인가.** Cluster CR 1개. HA·스토리지·백업·모니터링을 선언하고, 승격 판단은 오퍼레이터에 맡긴다. 대신 RPO와 임계값은 내가 정한다.
2. **무엇을 감시할 것인가.** 10개. 그중 3개가 critical이고, 하나(#5)는 남은 시간이 처리량에 반비례하기 때문에 비율로 걸었다.
3. **울리면 무엇을 먼저 볼 것인가.** 진단 SQL → 조치 → 확인. 이 세 단계가 파일 주석과 annotation에 같이 남아 있지 않으면 그 알람은 소음이다.

쿠버네티스는 DB를 쉽게 만들어 주지 않는다. 다만 **"무엇이 달라졌는지"를 선언으로 남기게** 해 준다. 그 선언이 6개월 뒤에도 썩지 않게 하는 것은 결국 검증기 한 개와, 알람마다 붙은 런북 열 줄이었다.

### 남은 질문 (다음 노트 예고)

- `promtool` 단위 테스트로 10개 알람의 발화/비발화를 가상 시계열로 검증하기 — 지금은 구조·계약만 검사한다
- `pg_stat_statements` 상위 쿼리, 테이블·인덱스 블로트, **비활성 복제 슬롯이 잡고 있는 WAL 크기**를 지표로 승격하기
- PgBouncer 풀 지표(`pgbouncer_pools_*`)로 대기 시간·풀 포화를 감시하기
- RPO/RTO 대시보드 — lag·아카이빙 지연·마지막 복구 리허설 결과를 한 화면에
- CNPG `replica` 클러스터(다른 리전)로 승격 가능한 읽기 복제 구성(DR)

읽으면서 정리한 것 중 **실제로 돌려 본 것과 아닌 것**을 구분해 적었다. 틀린 부분이나 "우리 환경은 이렇게 다르다"는 사례가 있으면 알려 주세요. 다음 노트에 반영하겠습니다.

---

*매니페스트·알람·대시보드·검증기 전체: [github.com/jjm14ggd-max/k8s-db-monitoring-lab](https://github.com/jjm14ggd-max/k8s-db-monitoring-lab) (MIT). 클러스터를 실제로 띄우지 못한 범위까지 README에 그대로 적어 두었습니다.*

*이 글에서 정리한 모니터링·백업 설계와 체크리스트는 실무 가이드 시리즈(Vol.1 SQL 튜닝·장애 대응, Vol.3 MySQL·PostgreSQL 심화)에 케이스와 함께 묶어 두었습니다*
