# Infrastructure Analysis Report

**Project:** Cloud Cartographer — cloud migration cost analysis
**Date of baseline measurement:** 2026-07-18
**Measurement environment:** Minikube (Docker driver) on Hetzner CX53 (8 vCPU / 32 GB RAM), single node
**Target:** Production environment supporting up to 1,000 simultaneous active users

---

## 1. Purpose and Method

This report establishes the performance baseline of the Sample application (React frontend, Go backend, PostgreSQL database) together with its monitoring stack, and translates the measured figures into infrastructure requirements for a cloud deployment. All headline numbers in this document come from real measurements taken on 2026-07-18; where a figure is an extrapolation or an assumption rather than a measurement, it is explicitly labelled as such and the extrapolation logic is stated.

Three instruments were used. Database performance was measured with `pgbench` (scale factor 10, 20 concurrent clients, 60 seconds). Application load was generated with k6, ramping from 10 to 200 virtual users over 30 minutes (test window 16:03:09–16:33:20 UTC). Resource consumption during the test window was captured from Prometheus using cAdvisor pod-level metrics, aggregated per namespace. The exact PromQL queries, the k6 script, and the raw outputs are committed under `baseline/` in this repository for reproducibility.

---

## 2. Load Test Results

The k6 ramp test completed with **182,241 requests, zero failures, a peak throughput of 101 requests/second, and a p95 response latency of 1.49 ms** at 200 concurrent virtual users. Latency remained flat throughout the ramp, indicating the system was nowhere near saturation at the maximum tested load.

The database benchmark produced **7,752 transactions per second at 2.58 ms average latency with zero failed transactions** under 20 concurrent clients. For context, the application's realistic database load at target scale is well under 1% of this figure, so the database engine itself imposes no practical constraint on this workload.

---

## 3. Resource Utilization (Measured)

Per-namespace CPU and memory during the 30-minute k6 window, from Prometheus:

| Namespace | Contents | CPU avg | CPU peak | RAM avg | RAM peak |
|---|---|---|---|---|---|
| `app` | Go backend + React frontend | 32 mc | 64 mc | 53 MiB | 56 MiB |
| `database` | PostgreSQL + postgres-exporter | 12 mc | 15 mc | 178 MiB | 178 MiB |
| `logging` | Elasticsearch + Kibana (legacy) and Loki + Promtail | 144 mc | — | 1.8 GiB | — |
| `kube-system` | Cluster control plane and system daemons | 133 mc | — | 1.3 GiB | — |

(mc = millicores; 1000 mc = one full vCPU.)

The central finding: **the application itself is extremely light.** Application and database together averaged roughly 44 millicores and under 250 MiB of RAM while serving 200 concurrent users — about 4% of a single CPU core. The dominant consumers on the host are not the application at all but the observability and cluster machinery around it.

Two measurement caveats must be recorded. First, the `logging` namespace figure is inflated by the legacy Elasticsearch + Kibana stack, which ran in parallel with the target Loki stack during measurement. **The target monitoring architecture uses Loki, which typically consumes a few hundred MiB — the 1.8 GiB figure must not be used to size the monitoring node pool.** Second, the `kube-system` figure reflects Minikube's full self-hosted control plane; on a managed service (EKS/GKE) the control plane is provider-operated and this cost moves out of the node pools and into the flat cluster fee.

Response-time metrics confirm that RAM in the `app` namespace was essentially load-invariant (53 MiB average vs. 56 MiB peak across a 20× increase in virtual users), while CPU roughly tracked request rate.

---

## 4. Extrapolation to 1,000 Users

The target of 1,000 simultaneous users is 5× the tested load. Since application CPU tracked request rate approximately linearly during the ramp and memory was flat, a linear extrapolation is appropriate and conservative:

| Metric | Measured @ 200 VUs | Extrapolated @ 1,000 users (5×) |
|---|---|---|
| Throughput | 101 req/s peak | ~500 req/s |
| Application CPU (peak) | 64 mc | ~320 mc |
| Application RAM | 56 MiB | ~100 MiB (flat + safety margin) |
| Database CPU (peak) | 15 mc | ~75 mc |
| Database TPS headroom | 7,752 TPS available | utilization remains <1% of capacity |

Even at full target load, the entire application workload fits within roughly one third of one vCPU. **The consequence for cost modelling is decisive: cloud costs for this system are not driven by application demand. They are driven by the minimum structural footprint the requirements mandate** — three separate node pools, multi-AZ high availability, an HA managed database, NAT gateways, dual load balancers, and per-environment isolation. Right-sizing therefore means choosing the smallest viable instances that satisfy the structural requirements, not scaling for load.

---

## 5. Disk: Storage Growth and I/O

*Assumption-based section — figures below are estimates from short-window observation and stated retention rules, not long-run measurements; they are marked accordingly and sized conservatively in the cost model.*

Metric storage (Prometheus TSDB) is bounded by the one-month retention requirement. Observed ingestion on this cluster is on the order of a few thousand active series; at the standard ~1–2 bytes/sample compressed, one month of retention fits within 10–20 GB. The cost model reserves 50 GB (assumption) for Prometheus plus headroom.

Log storage is governed by the one-year retention requirement and is the only genuinely growing store in the system. At the tested request rate the application generates modest log volume; the cost model assumes (assumption) ~15–20 GB/month of compressed Loki chunks at production scale, giving ~200 GB average held volume over a rolling year. Because logs are written once and rarely read, object storage (S3/GCS) with a lifecycle transition to a colder tier after 30 days is the appropriate target, and Loki supports object-storage backends natively.

Database storage growth is negligible at this workload (pgbench scale-10 dataset ≈ 160 MB); the cost model provisions 50 GB for production (assumption, dominated by the provider's minimum sensible allocation) which also sets the ceiling for included backup storage. I/O patterns observed during the benchmark were untaxing — 7,752 TPS was achieved on ZFS-backed local storage without I/O wait becoming visible — so general-purpose SSD volumes (gp3 / pd-balanced) are sufficient; provisioned-IOPS tiers are not justified.

---

## 6. Network

During the 30-minute test window the system served 182,241 requests. Assuming (assumption) an average response size of 20 KB for the mixed frontend/API traffic, this corresponds to roughly 3.5 GB of egress per 30 minutes at 200 users, or ~7 GB/hour at peak. Extrapolated to 1,000 users at realistic diurnal usage (not 24×7 peak), the cost model assumes ~100 GB/month of internet egress for production — deliberately conservative, and cheap to revise once real traffic data exists.

Internal (east-west) traffic consists of frontend→backend API calls, backend→database queries, Prometheus scrapes (15-second intervals across all targets), and Promtail→Loki log shipping. All are low-bandwidth at this scale. The cost-relevant component is that in a multi-AZ production topology, a fraction of this east-west traffic crosses AZ boundaries and is billed (~$0.01/GB/direction on AWS); the cost model carries an explicit cross-AZ line item (50 GB/month, assumption) for this reason.

Latency-sensitive relationships, in descending order of sensitivity: backend↔database (every user request path; must be same-region, ideally same-AZ primary), frontend↔backend (user-facing), Prometheus↔targets (tolerant; 15 s scrape interval). Bandwidth-intensive relationships: Promtail→Loki log shipping and the CI pipeline's image pushes to the registry — both tolerant of latency, neither internet-facing.

![Data flow map: traffic volumes and directions across the production topology](../diagrams/data-flow-map.svg)

*Figure 1 — Data flow map, prod environment. Arrows carry the measured/extrapolated volumes above; red arrows mark traffic that crosses an Availability Zone boundary and is therefore billed (DB replication, cross-AZ backend calls, LB routing to the AZ-b frontend replica) — this is the basis for the 50 GB/month cross-AZ line item in the cost model.*

---

## 7. Bottlenecks, Constraints, and Scaling Limitations

No performance bottleneck was reached during testing: zero failed requests, flat p95 latency of 1.49 ms at maximum tested load, and single-digit-percent CPU utilization throughout. The limits of the current setup are structural rather than performance-related.

The current environment is a **single physical host** (Hetzner CX53) running a **single-node Kubernetes cluster**. This creates the following constraints, each of which the cloud target directly addresses. There is no fault tolerance of any kind: one hardware failure takes down application, database, CI/CD, and monitoring simultaneously (addressed by multi-AZ node pools and an HA managed database). The database runs as a single in-cluster pod with local storage — no automated failover, point-in-time recovery, or offsite backup (addressed by RDS/Cloud SQL with Multi-AZ/HA, PITR, and 30-day backup retention). Vertical scaling is capped at the host's 8 vCPU / 32 GB, and horizontal scaling is impossible with one node (addressed by autoscaled node groups). Finally, all environments share one failure domain and one network — there is no test/prod isolation (addressed by separate cloud accounts/projects per environment).

The components requiring the most resources, in order, are the observability stack (even the lighter Loki-based target stack, plus Prometheus, dominates the application), cluster system overhead, and only then the application and database. This ordering is unusual relative to typical production systems and is a direct consequence of the application's small footprint; it should be re-examined as real traffic grows.

---

## 8. Dependency and Data-Flow Maps

The full diagrams are committed as editable SVGs at `diagrams/dependency-map.svg` and `diagrams/data-flow-map.svg` (plain SVG, not an Excalidraw export — opens and edits cleanly in Figma or Excalidraw's Open dialog alike). The dependency map is reproduced below; the data-flow map, annotated with measured traffic volumes, appears in §6.

![Service dependency map: shared account, test and prod clusters, node groups, and every direct dependency](../diagrams/dependency-map.svg)

*Figure 2 — Service dependency map. Solid arrows = runtime dependency; dashed arrows = deploy-time/control flow. The shared account/project (GitLab, Container Registry, public/private DNS, VPN gateway) sits above both environment clusters, each broken into its `main`, `monitoring`, and `tools` node groups per the requirements.*

The same structure, in text form for quick reference:

```
Users ──HTTPS──▶ External LB ──▶ Frontend (React/nginx)
                                     │  /api/* proxy
                                     ▼
                                 Backend (Go) ──SQL──▶ PostgreSQL (managed, HA)
                                     ▲                      ▲
        Prometheus ──scrape /prometheus                     │
             │      ──scrape postgres-exporter ─────────────┘
             ▼
         Grafana ◀──queries── Loki ◀──push── Promtail/Alloy (DaemonSet, all pods)
             ▲
   Engineers ─┴─── via VPN + Internal LB (Grafana, Prometheus, ArgoCD)

GitLab (shared) ──CI: build/test/scan──▶ Container Registry (shared)
                                              │ image pull
ArgoCD ──watches── Git manifests ──sync──▶ Kubernetes clusters (test, prod)
```

Direct dependencies: frontend → backend (API proxy), backend → database (only stateful dependency on the request path), Promtail → Loki → Grafana, Prometheus → all scrape targets and postgres-exporter, ArgoCD → Git and → both clusters, CI runners → registry. Shared resources spanning environments, hosted in the dedicated shared account/project per the requirements: the container registry (pulled by both test and prod), the GitLab instance, the VPN endpoint, and the public/private DNS zones.

The migration-sensitive dependencies — the ones "most likely to throw a tantrum" — are the backend→database connection string and credentials (moves from an in-cluster service DNS name to a managed-database private endpoint), the registry references in every manifest (image paths change), and anything that assumed a flat single network (Prometheus scrape targets, Promtail endpoints) now split across environments.

---

## 9. Security Requirements Mapping

**Authentication and access.** Service-to-service authentication inside the cluster relies on Kubernetes ServiceAccounts; components that touch cloud APIs (e.g., External DNS, Loki writing to object storage) must use workload identity (IRSA on EKS / Workload Identity on GKE) rather than static keys, satisfying the instance-profile/service-account best practice. User access is role-based: engineers authenticate to cloud consoles via SSO with least-privilege IAM roles; Grafana, ArgoCD, and GitLab each enforce their own RBAC. Following the account-separation requirement, the target layout is **three AWS accounts / GCP projects: `test`, `prod`, and `shared`** (registry, GitLab, VPN, DNS), which contains blast radius and makes per-environment cost attribution trivial.

**Network.** All public traffic terminates TLS at the external load balancer with certificates from the provider's certificate service (ACM / Google-managed certs) at no marginal cost. Cluster nodes, the database, and all internal services carry **no public IP addresses**, per requirements; outbound connectivity flows through NAT gateways. Security groups / firewall rules are default-deny: the external LB accepts 443 from the internet; nodes accept traffic only from the LBs and each other; the database accepts 5432 only from the cluster's node subnets. Private services (Prometheus, Grafana, ArgoCD) are published on an **internal load balancer** and reached over **VPN** (AWS Client VPN, or a WireGuard instance on GCP where no managed client VPN exists). DNS is split: a public zone for the frontend, a private zone for internal service names.

**Data at rest.** All storage is encrypted at rest using provider-managed keys: EBS/PD volumes, RDS/Cloud SQL storage and backups, S3/GCS log buckets, and the container registry. This is default-on or a single flag in every service selected, at no additional cost.

---

## 10. Target Infrastructure Specification

Derived from the measurements above and the structural requirements. Instance types are the smallest that satisfy HA and overhead constraints; the cost workbook (`costs/cost-comparison.xlsx`) prices exactly this specification.

**Kubernetes.** One EKS/GKE **Standard** cluster per environment (managed Auto/Autopilot modes excluded per requirements). Container runtime is **containerd** on both providers — the managed default for EKS and GKE node images, so no additional configuration is required. Production runs three node groups with horizontal autoscaling enabled: `main` — 3 × t3.medium / e2-medium (2 vCPU, 4 GB), one per AZ across three AZs; `monitoring` — 2 × t3.medium / e2-medium (Prometheus, Grafana, Loki); `tools` — 2 × t3.small / e2-small (ArgoCD, External DNS, GitLab k8s runners). The test cluster mirrors the pool structure at minimum size on 2 × spot/preemptible t3.small / e2-small, single-AZ, as the requirements' cost-efficiency guidance directs, with off-hours shutdown as a further optimization.

**Database.** Production: managed PostgreSQL, db.t4g.small Multi-AZ (AWS) / db-custom-1-3840 with HA (GCP), 50 GB gp3/SSD storage, 30 daily backups retained, PITR enabled, 7 days of logs retained. Test: db.t4g.micro / db-g1-small single-AZ with 7-day backup retention (judgment call: enough to recover from accidents in test, without prod-grade cost). Measured basis: 12 mc / 178 MiB at load, 7,752 TPS engine headroom — the smallest HA-capable tier carries the workload with two orders of magnitude of margin.

**Storage.** Object storage (S3/GCS) for the one-year log archive (~200 GB average, lifecycle to infrequent-access after 30 days); 100 GB block storage in prod for Prometheus TSDB, Loki working set, and PVCs; 40 GB in test; ~10 GB private container registry in the shared account with a lifecycle policy retaining the last N images.

**Network.** Production: external application LB (public frontend), internal application LB (private services), NAT per AZ on AWS (3) or one regional Cloud NAT on GCP, VPN access into the private network, one public and one private DNS zone, two public IPv4 addresses. Test: one NAT, one external and one internal LB.

**Region.** AWS `eu-north-1` (Stockholm) and GCP `europe-north1` (Hamina, Finland): the two nearest regions to the user base, both among the cheapest EU regions of their respective providers, and both EU jurisdictions for GDPR purposes. GCP's in-country region is a minor qualitative advantage for data residency.

---

## 11. Evidence Index

All raw measurement artifacts are committed for reproducibility: `baseline/pgbench_results_20260718_155917.txt` (database benchmark output), `baseline/k6_summary.json` and `baseline/k6_stdout.log` (full load-test results), `baseline/resource_usage_report.txt` and `baseline/resource_usage_raw.json` (per-pod CPU/RAM over the test window), `baseline/prometheus-queries.md` (the exact PromQL used), `baseline/loadtest.js` (the k6 script), and `baseline/screenshots/` (Grafana dashboards over the 16:03–16:33 UTC window).
