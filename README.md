# Cloud Cartographer — Cloud Migration Cost Analysis ☁️🗺️

Cost analysis for migrating the Sample application (React frontend, Go backend, PostgreSQL) and its monitoring stack (Grafana, Prometheus, Postgres exporter, Loki, Promtail) to the cloud, comparing **AWS (eu-north-1, Stockholm)** and **GCP (europe-north1, Hamina, Finland)** for a production target of up to 1,000 simultaneous users across `test` and `prod` environments, with GitLab + ArgoCD CI/CD.

This phase produces documents, not deployments: the running infrastructure from the previous phases (see [automation-alchemy](https://gitea.kood.tech/evanschepkwony1/automation-alchemy)) served as the **measurement bench** for a real performance baseline, which every cost figure in this repo traces back to.

## Headline Result

| Monthly (1-yr committed) | AWS | GCP |
|---|---|---|
| Production | €382 | €327 |
| Test | €154 | €68 |
| Shared resources | €119 | €41 |
| **Total** | **€655** | **€436** |

**GCP is ~33% cheaper for this workload**, driven by regional Cloud NAT (vs. per-AZ NAT gateways), the GKE free-tier cluster credit, and a self-managed VPN — while AWS wins the HA-database category outright. Full reasoning, caveats, and recommendation: [`docs/03-cost-analysis.md`](docs/03-cost-analysis.md).

## Deliverables

| # | Document | Contents |
|---|---|---|
| 1 | [`docs/01-infrastructure-analysis.md`](docs/01-infrastructure-analysis.md) | Measured resource utilization (CPU/RAM/disk/network), load-test results, extrapolation to 1,000 users, bottleneck analysis, dependency maps, security requirements mapping, full target specification |
| 2 | [`docs/02-provider-comparison.md`](docs/02-provider-comparison.md) | Provider selection rationale, service mapping AWS↔GCP, free-tier analysis, pricing-model comparison, GitLab managed-vs-self-managed, hidden costs, structural asymmetries |
| 3 | [`docs/03-cost-analysis.md`](docs/03-cost-analysis.md) | Full implementation costing, monthly breakdown by component, what drives the €200/month gap, hidden cost lines, optimization headroom, recommendation |
| 4 | [`docs/04-risk-assessment.md`](docs/04-risk-assessment.md) | Budgets and alert thresholds, resource optimization strategy (spot, off-hours, commitments), risk mitigation, tagging strategy |
| — | [`costs/cost-comparison.xlsx`](costs/cost-comparison.xlsx) | The cost model: ~28 line items per provider × test/prod/shared, on-demand vs. reserved, formula-driven totals, official pricing URL per line |
| — | [`diagrams/`](diagrams/) | Dependency map and data-flow map (Excalidraw sources + PNG exports) |

## Evidence — Performance Baseline

All figures originate from real measurements taken **2026-07-18** on the Phase 4/5 infrastructure (Minikube on Hetzner CX53), committed under [`baseline/`](baseline/):

| Measurement | Result |
|---|---|
| k6 load test (30-min ramp, 10→200 VUs) | 182,241 requests, **0 failures**, 101 req/s peak, p95 **1.49 ms** |
| pgbench (scale 10, 20 clients, 60 s) | **7,752 TPS**, 2.58 ms avg latency, 0 failed transactions |
| App + DB resource footprint under load | ~44 millicores avg, <250 MiB RAM (≈4% of one core) |

Key finding: at this scale, cloud cost is driven by the **mandated structural footprint** (multi-AZ HA, three node pools, NAT, dual load balancers, per-environment isolation) rather than by application demand. `baseline/` contains the k6 script, exact PromQL queries, raw outputs, and Grafana screenshots for full reproducibility.

## Method in One Paragraph

Deploy the missing stack pieces (PostgreSQL + exporter, Loki + Promtail) onto the existing cluster → measure under load (k6, pgbench, Prometheus) → derive the smallest instance types satisfying the structural requirements → map every required service to both providers → price each line item at official rates (EUR, USD × 0.92 as of 2026-07-18, regions eu-north-1 / europe-north1 set in the calculators) → reconcile: the workbook's category axis matches the tagging schema in doc 04, so future real bills diff directly against this estimate.

## Notes

Prices are point-in-time list prices verified against the official calculators; free-tier terms and list prices change, so re-verify via the URLs attached to each workbook line before purchasing decisions. Currency: all figures EUR at the rate stated in the workbook's Read Me sheet.
