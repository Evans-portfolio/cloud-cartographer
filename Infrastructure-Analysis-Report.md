# Infrastructure Analysis Report — Compiled Evidence

**Project:** Cloud Cartographer — cloud migration cost analysis
**Purpose of this document:** the project review asked for one place that compiles the baseline metrics, node-group specs, and a consolidated flow diagram that otherwise live scattered across `cost-comparison-filled.xlsx` and the project READMEs. **This is a compilation, not a replacement** for [`01-infrastructure-analysis.md`](01-infrastructure-analysis.md), which remains the authoritative document for measurement methodology, extrapolation logic, and the reasoning behind every number below — every section here links back to it rather than re-deriving it.

---

## 1. Baseline Performance Metrics (source: `cost-comparison-filled.xlsx`, Read Me sheet + `baseline/`)

The workbook's Read Me sheet anchors every pricing assumption to these measured figures (cells A19, A23):

| Metric | Result |
|---|---|
| k6 load test window | 2026-07-18, 16:03–16:33 UTC (30-min ramp, 10→200 VUs) |
| k6 requests | 182,241, **0 failures**, 101 req/s peak, **p95 1.49 ms** |
| pgbench (scale 10, 20 clients, 60s) | **7,752 TPS**, 2.58 ms avg latency, 0 failed transactions |
| App + DB combined footprint (namespace-level) | 44 mc avg / <250 MiB — see §2 for the per-component split |

Full methodology, instruments used, and caveats: [`01-infrastructure-analysis.md`](01-infrastructure-analysis.md) §1–2. Raw outputs: [`baseline/`](baseline/).

---

## 2. Per-Component Resource Footprint (real measurement, not aggregate)

`01-infrastructure-analysis.md` §3 reports the `app` namespace as one combined figure (frontend + backend together). The review asked for the frontend/backend split — this is a **real measurement**, aggregated from the per-pod data already captured in [`baseline/resource_usage_raw.json`](baseline/resource_usage_raw.json) during the same 2026-07-18 16:03–16:33 UTC window, summed across every replica of each component:

| Component | Avg CPU | Peak CPU (see caveat) | Avg RAM | Peak RAM (see caveat) |
|---|---|---|---|---|
| Frontend (React/nginx, all replicas) | 31.4 mc | 63.3 mc | 36.7 MiB | 37.6 MiB |
| Backend (Go API, all replicas) | 0.4 mc | 0.6 mc | 16.6 MiB | 18.8 MiB |
| **Combined (= doc 01's `app` row)** | **31.8 mc** | **63.9 mc** | **53.3 MiB** | **56.4 MiB** |

**Methodology caveat, stated plainly:** "Peak" here is the **sum of each pod's own peak value**, not the peak of the summed series at a single instant — if replicas peak at different moments (likely, since the k6 ramp hits pods somewhat unevenly), this overstates the true simultaneous peak. Treat it as a conservative upper bound, not an exact figure. The avg columns do not have this issue (averages are linear and sum correctly).

**Reading:** the frontend (serving static assets + proxying `/api/*`) does essentially all the measured CPU work; the Go backend is close to idle at this load — consistent with a thin API layer whose real cost is the database round-trip, not compute. This matches the "database is not the bottleneck, structural footprint is" conclusion in doc 01 §4, just resolved one level deeper.

Reproduce or extend this split yourself:
```promql
# Frontend, all replicas, current window
sum(rate(container_cpu_usage_seconds_total{namespace="app",pod=~"frontend-.*"}[5m]))
sum(container_memory_working_set_bytes{namespace="app",pod=~"frontend-.*"})

# Backend, all replicas, current window
sum(rate(container_cpu_usage_seconds_total{namespace="app",pod=~"backend-.*"}[5m]))
sum(container_memory_working_set_bytes{namespace="app",pod=~"backend-.*"})
```

---

## 3. Target Node-Group Specification (source: `cost-comparison-filled.xlsx`, AWS + GCP sheets)

Both providers price an identical structural layout — three node pools in production, a single mixed pool in test — derived from the measurement above and the HA/isolation requirements (full reasoning: doc 01 §10):

| Node Pool | Environment | Instance Type (AWS) | Instance Type (GCP) | Count | Purpose |
|---|---|---|---|---|---|
| Cluster control plane | prod | EKS Standard (managed) | GKE Standard (managed) | 1/cluster | Provider-managed, no node sizing |
| `main` | prod | t3.medium (2 vCPU/4 GB) | e2-medium (2 vCPU/4 GB) | 3 (one per AZ) | Application workloads |
| `monitoring` | prod | t3.medium (2 vCPU/4 GB) | e2-medium (2 vCPU/4 GB) | 2 | Prometheus, Grafana, Loki |
| `tools` | prod | t3.small (2 vCPU/2 GB) | e2-small (2 vCPU/2 GB) | 2 | ArgoCD, External DNS, GitLab runners |
| All pools (mirrored, minimum size) | test | t3.small, spot (2 vCPU/2 GB) | e2-small, Spot (2 vCPU/2 GB) | 2 | Single-AZ, spot/preemptible per cost-efficiency guidance |

Exact unit prices, on-demand vs. reserved/committed columns, and official pricing URLs: `cost-comparison-filled.xlsx` → AWS/GCP sheets, rows 2–7. The sizing logic (why these instance classes and not smaller/larger) is in doc 01 §10 and traces back to the per-component figures in §2 above.

---

## 4. Consolidated Dependency & Data-Flow Diagram

Built from the connections described across the project READMEs (this repo's `README.md` and `01-infrastructure-analysis.md` §8, plus [automation-alchemy](https://gitea.kood.tech/evanschepkwony1/automation-alchemy)'s README for the CI/CD pipeline stages) and verified against the live cluster's manifests and running state on 2026-07-23:

![Consolidated dependency and data-flow diagram: CI/CD flow, app request path, monitoring flow, and secrets flow](diagram/consolidated-flow.svg)

*Figure — CI/CD flow (black): Git push → test/build → Trivy scan (background) → registry → ArgoCD sync. App request path (blue): user → external LB (TLS terminates here) → frontend → backend → PostgreSQL. Monitoring flow (green): Promtail/Alloy → Loki, Prometheus scrapes → Grafana, engineers reach all three only via VPN + internal LB. Secrets flow (grey, dashed): Vault + External Secrets Operator — **explicitly marked planned/not-yet-deployed**, see note below.*

**Honest gap, not glossed over:** the review's brief for this diagram named a "Vault/ESO flow" alongside CI/CD and the app request path. I searched this repo, `automation-alchemy`, `infrastructure-insight`, and the live Minikube cluster (namespaces, pods, ArgoCD Applications) for any Vault or External Secrets Operator deployment and found none — no manifests, no running pods, no ArgoCD Application referencing either. The diagram shows the secrets flow as a dashed, greyed-out **planned** component rather than silently omitting it or fabricating that it exists. Current actual state: database credentials are plain Kubernetes `Secret` objects with no external secrets-management layer. This gap is carried into the risk register: see [`Risk-Assessment-Management-Plan.md`](Risk-Assessment-Management-Plan.md), risk R-7.

The two existing per-provider diagrams remain the source of truth for the full cloud topology (shared account, node groups, load balancers, NAT) and for traffic-volume-annotated data flow: [`diagram/dependency-map.svg`](diagram/dependency-map.svg), [`diagram/data-flow-map.svg`](diagram/data-flow-map.svg) (referenced in doc 01 §6 and §8). This new diagram adds the CI/CD and secrets dimensions that those two didn't cover, in one picture.

---

## 5. Real Measurements Still Needed

One figure the review asked for cannot be produced from data already collected, and is not invented here. Per-component CPU/RAM is answered for real in §2 above — the remaining gap is CI/CD pipeline traffic volume (network bytes moved per pipeline run: git clone, image push/pull, Trivy scan downloads).

**Why it can't be measured from the current Prometheus:** per-pod network metrics (`container_network_receive_bytes_total` / `container_network_transmit_bytes_total`) are not present anywhere in this cluster's Prometheus — confirmed via `curl .../api/v1/label/__name__/values`, likely dropped by the kube-prometheus-stack's kubelet `metricRelabelings` to control cardinality (same finding already recorded in `baseline/prometheus-queries.md`).

**TODO: run these against the live cluster/CI system and paste the results here.**

```bash
# 1. Image sizes actually pushed per build (run on the Jenkins/GitLab runner host or via registry API)
docker images --format '{{.Repository}}:{{.Tag}}\t{{.Size}}' | grep -E 'backend|frontend'

# 2. Git clone size per pipeline checkout (proxy for the "Checkout" stage's network cost)
du -sh /path/to/checked-out/repo/.git

# 3. Trivy scan download volume (vulnerability DB pull, first run vs cached run)
du -sh /var/lib/jenkins/trivy-cache

# 4. If/when per-pod network metrics are restored (drop the metricRelabelings filter, or add a
#    dedicated ServiceMonitor without them), this becomes measurable directly per CI runner pod:
sum(rate(container_network_transmit_bytes_total{namespace="cicd"}[5m]))
sum(rate(container_network_receive_bytes_total{namespace="cicd"}[5m]))
```

Until these are run, the cost model's CI/CD network assumption remains implicit in the shared 100 GB/month egress line (`cost-comparison-filled.xlsx`, Network category) rather than broken out separately — flagged here rather than estimated without basis.

---

## Evidence Index

Same evidence base as `01-infrastructure-analysis.md` §11, plus: `diagram/consolidated-flow.svg` (this document's diagram), `baseline/resource_usage_raw.json` (source of the §2 per-component split).
