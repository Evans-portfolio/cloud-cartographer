# Infrastructure Analysis Report
### Phase 6 — Cloud Cost Analysis

This report compiles the resource-utilization baseline, dependency/data-flow map, and infrastructure specifications that the cloud sizing in `costcomparisonfilled.xlsx` is built on. Where a number is a real measurement, it's cited from the workbook. Where a number is still missing, it's marked **TODO** with the exact query to run — nothing here is invented.

---

## 1. Resource Utilization — Baseline Measurements

**Methodology:** k6 for HTTP load, pgbench for database throughput, both read against the existing Prometheus stack from Phase 4/5. Run logged with exact parameters for reproducibility, in the spirit of this project's own audit-test-command tradition (Sherlock Logs' Alert Rules section).

| Test | Parameters | Result |
|---|---|---|
| k6 (HTTP load) | 200 VUs, 30-min window, 2026-07-18 16:03–16:33 UTC | 182,241 requests, 0 failures, 101 req/s peak, p95 latency 1.49ms |
| App + DB (aggregate) | Measured during the k6 run | 44 millicores avg CPU, <250MiB RAM |
| pgbench (DB throughput) | Default TPC-B-like workload | 7,752 TPS @ 2.58ms avg latency — DB confirmed **not** the bottleneck |

**Sizing conclusion (from workbook):** app+DB footprint scaled "~5x linear to 1000 users" to justify 3× 2vCPU/4GB main-pool nodes in both AWS and GCP sheets.

### Gap — per-component breakdown
The 44mc/<250MiB figure above is an **aggregate** (app+DB combined). The review correctly flags that per-component peak/average CPU & RAM (Elasticsearch, Prometheus, Grafana, Jenkins, etc. individually) hasn't been captured yet.

**TODO — run against the live cluster during the next k6 run, and paste results here:**
```promql
# Average CPU per pod, app namespace
avg by (pod) (rate(container_cpu_usage_seconds_total{namespace="app"}[1m]))

# Peak memory per pod, app namespace
max_over_time(container_memory_working_set_bytes{namespace="app"}[30m])

# Same for monitoring namespace (Prometheus, Grafana, Loki individually)
avg by (pod) (rate(container_cpu_usage_seconds_total{namespace="monitoring"}[1m]))
max_over_time(container_memory_working_set_bytes{namespace="monitoring"}[30m])

# Same for logging namespace (Elasticsearch / Fluent Bit / Kibana individually)
avg by (pod) (rate(container_cpu_usage_seconds_total{namespace="logging"}[1m]))
max_over_time(container_memory_working_set_bytes{namespace="logging"}[30m])
```

---

## 2. Network Traffic Volumes

| Traffic type | Estimate | Source |
|---|---|---|
| External egress | 100GB/mo | Workbook, estimated "from k6 response sizes x 1000 users" |
| Cross-AZ / cross-zone | 50GB/mo | Workbook, flagged as hidden cost — pod-to-pod + DB Multi-AZ replication |

### Gap — CI/CD pipeline traffic
Not yet separately quantified from general app egress.

**TODO — run these and paste results here:**
```bash
# Image sizes (per-deploy push/pull volume)
docker images --format "{{.Repository}}: {{.Size}}"

# Multiply by actual deploy frequency (pushes/week) for a monthly estimate.
# Also check ArgoCD's git-poll traffic:
kubectl get configmap argocd-cm -n argocd -o yaml | grep -i timeout.reconciliation
# (default poll interval x repo size over HTTPS ≈ negligible, but state it explicitly)
```

---

## 3. Dependency & Data Flow Map

Consolidated from the CI/CD flow (Kubernetes Migration README), the Vault/ESO secrets flow (GitOps Galaxy README), and the application request path (all prior READMEs):

```mermaid
flowchart TD
    subgraph Git["Gitea Repos"]
        Src[infrastructure-insight<br/>source repo]
        Mani[automation-alchemy<br/>manifests repo]
    end

    subgraph CI["CI — Jenkins pod (cicd namespace)"]
        JCheckout[Checkout] --> JTest[Test: go test / go vet / npm lint]
        JTest --> JBuild[Build: docker build backend+frontend]
        JBuild --> JScan[Trivy scan\nexit-code 1 on CRITICAL]
        JScan --> JUpdate[Update image tag\ngit commit + push]
    end

    subgraph CD["CD — ArgoCD (argocd namespace)"]
        AWatch[Watch manifests repo] --> ASync[Sync: dev/staging auto\nprod manual gate]
    end

    subgraph App["app namespace"]
        FE[Frontend\n2-10 replicas via HPA] -->|proxy /api/*| BE[Backend\n1 replica]
        BE --> DB[(Postgres\ndatabase namespace)]
    end

    subgraph Obs["monitoring namespace"]
        Prom[Prometheus] -->|scrape /prometheus| BE
        Prom --> Graf[Grafana]
        Prom --> AM[Alertmanager] -->|Slack| Slack[#alert-devops]
    end

    subgraph Log["logging namespace"]
        FB[Fluent Bit\nDaemonSet, all pods] --> ES[(Elasticsearch)]
        ES --> Kib[Kibana]
    end

    subgraph Sec["vault + external-secrets namespaces"]
        Vault[(Vault)] --> ESO[External Secrets Operator]
        ESO -->|syncs| K8sSecrets[K8s Secrets:\npg-credentials, git-creds,\nargocd-image-updater-secret]
        VaultPlugin[Vault Jenkins plugin] -->|AppRole auth| JenkinsHostSide[Jenkins own 3 credentials\nhost-side, not in-cluster]
    end

    Src -->|git push| JCheckout
    JUpdate --> Mani
    Mani --> AWatch
    ASync --> FE
    ASync --> BE
    K8sSecrets --> DB
    K8sSecrets --> JUpdate
    FE -.->|logs, stdout/stderr| FB
    BE -.->|logs, stdout/stderr| FB
    BE -.->|metrics| Prom
```

**Direct dependencies (explicit list):**
- Frontend → Backend (`/api/*` proxy)
- Backend → Postgres (database namespace)
- Prometheus → every scrape target (backend `/prometheus`, node/kube metrics)
- Fluent Bit → Elasticsearch (all pod logs, DaemonSet)
- Jenkins → Gitea (checkout + manifest push, Vault-backed creds)
- ArgoCD → Gitea manifests repo (watch/sync)
- External Secrets Operator → Vault (ClusterSecretStore, Kubernetes auth)
- Jenkins (host-side credentials only) → Vault, via the Vault Jenkins plugin, since Jenkins isn't in-cluster and ESO can't reach it

**Shared resources:** Vault, ArgoCD, and the Postgres instance all serve `dev`/`staging`/`production` from one shared deployment (per GitOps Galaxy) — the same pattern the cloud workbook prices as a separate "shared" environment bucket for the Container Registry, self-managed GitLab VM, VPN, and DNS zones.

---

## 4. Infrastructure Specifications

From `costcomparisonfilled.xlsx` (AWS sheet — GCP mirrors with e2-series equivalents):

| Node group | Instance type | vCPU/RAM | Count | Placement |
|---|---|---|---|---|
| main | t3.medium | 2/4GB | 3 | 3 AZs (HA) |
| monitoring | t3.medium | 2/4GB | 2 | — |
| tools | t3.small | 2/2GB | 2 | — |
| test (all pools) | t3.small (Spot) | 2/2GB | 2 | — |

| Storage | Size | Notes |
|---|---|---|
| EBS gp3 (Prometheus/Loki/PVCs) | 100GB prod, 40GB test | 1-month metrics retention |
| S3 Standard (logs) | 200GB | 1-year retention target |
| RDS storage | 50GB prod, 20GB test | gp3, encrypted at rest |

### Kubernetes runtime/network/storage specification
- **Control plane:** EKS Standard / GKE Standard (Auto Mode/Fargate/Autopilot explicitly excluded per brief)
- **Container runtime:** containerd (default on both EKS and GKE)
- **Storage class:** `gp3` (AWS) / `pd-balanced` (GCP)
- **CNI:** AWS VPC CNI (EKS default) / GKE native networking — **both must be confirmed to enforce NetworkPolicy**, since Phase 5's Engineering Notes found Minikube's default CNI does *not* enforce it, and that gap should not silently carry over to the cloud cluster.

**TODO — confirm before go-live:**
```bash
# After applying a test NetworkPolicy, verify it's actually enforced (not just accepted):
kubectl apply -f test-deny-all-networkpolicy.yaml
kubectl exec -n app deploy/backend -- curl -m 3 http://some-other-namespace-service
# Expect this to FAIL if the CNI enforces the policy. If it succeeds, the CNI is not enforcing it.
```

---

## 5. Sizing & Scaling Rationale

Every compute line traces back to Section 1's baseline scaled to 1000 users. Scaling is validated live: Phase 5's HPA (`averageUtilization: 70`, `minReplicas: 2`, `maxReplicas: 10`) was tested under real load — 0% CPU → 2 replicas baseline, 100% CPU → scaled to 3, back down to 2 after the stabilization window. This is the exact scaling criterion the cloud sizing assumes will keep working once ported.

---

## Honest gaps in this report
- Per-component CPU/RAM breakdown (Section 1) — needs a live cluster run, query provided.
- CI/CD pipeline traffic volume (Section 2) — needs image-size + deploy-frequency data, commands provided.
- CNI NetworkPolicy enforcement on the target cloud provider — needs to be tested once a cluster exists, command provided.
