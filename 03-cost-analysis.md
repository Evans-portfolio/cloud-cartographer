# Migration Cost Analysis

**Project:** Cloud Cartographer — cloud migration cost analysis
**Providers and regions:** AWS `eu-north-1` (Stockholm) · GCP `europe-north1` (Hamina, Finland)
**Source of figures:** `costs/cost-comparison.xlsx` — every figure below is formula-derived from per-line-item unit prices, each carrying its official pricing page URL. Prices are EUR reference values (USD list × 0.92, 2026-07-18) to be re-verified in the official calculators (https://calculator.aws · https://cloud.google.com/products/calculator) before any purchasing decision. The specification being priced is exactly the one derived from measurement in `01-infrastructure-analysis.md` §10.

---

## 1. Full Cloud Implementation — Monthly Totals

| Scope | AWS on-demand | AWS 1-yr reserved | GCP on-demand | GCP 1-yr committed |
|---|---|---|---|---|
| Production environment | €444.53 | €382.43 | €405.43 | €326.98 |
| Test environment | €157.16 | €153.76 | €74.20 | €68.20 |
| Shared resources | €136.84 | €118.84 | €59.29 | €40.79 |
| **Total per month** | **€738.53** | **€655.03** | **€538.92** | **€435.97** |
| Total per year | €8,862 | €7,860 | €6,467 | €5,232 |

At steady state with 1-year commitments on the always-on production core, the target infrastructure costs approximately **€655/month on AWS** and **€436/month on GCP** — a GCP advantage of **€219/month (≈33%)**, or roughly €2,600/year.

## 2. Breakdown by Major Component

Monthly on-demand figures across all three scopes:

| Category | AWS | GCP | Commentary |
|---|---|---|---|
| Compute (clusters + nodes) | €305.32 | €224.56 | Similar node prices; GCP gains from slightly cheaper e2 instances and the GKE free-tier credit erasing the test cluster's management fee (AWS pays €67.16 × 2 clusters unconditionally) |
| Network | €286.54 | €109.64 | The decisive category — see §3 |
| Database | €70.77 | €137.32 | The one category AWS clearly wins: RDS Multi-AZ on a small burstable instance undercuts Cloud SQL's explicit 2× HA billing on instance *and* storage |
| CI/CD (GitLab VM) | €60.00 | €50.00 | Near-parity; runners are €0 marginal on both (execute in the already-paid `tools` pool) |
| Storage (logs, PVCs, registry) | €15.90 | €17.40 | Near-parity and small — the lifecycle policies (doc 04) keep it that way |

Two structural observations follow. First, on AWS the network category (€286.54) is **four times the database** and nearly equals compute — for a workload whose application measured 44 millicores, the bill is dominated by connectivity scaffolding, exactly as doc 01 §4 predicted. Second, the two providers' totals differ not because either is uniformly cheaper but because their *shapes* differ: AWS is cheaper where managed-HA database pricing is concerned, GCP is dramatically cheaper on network topology; net, the network effect dominates at this scale.

## 3. What Drives the Difference

Three concrete mechanisms account for essentially the entire €200/month gap.

**NAT topology (≈ €86/month).** HA on AWS requires one zonal NAT Gateway per AZ: 3 × €30.20 + data processing ≈ €94.70/month in production, plus €32 in test. GCP's Cloud NAT is regional — one gateway covers all zones, billed per attached VM-hour: ≈ €9 + data in production, €2 in test. Same function, ~6× price difference, purely architectural.

**Client VPN (≈ €67/month).** AWS Client VPN bills endpoint-association hours plus per-connection hours: ≈ €75/month for one always-available endpoint with modest usage. GCP has no managed client VPN, so the design substitutes a self-managed WireGuard e2-micro at ≈ €8/month — cheaper in euros, paid for in patching and key management (the tradeoff is documented in `02-provider-comparison.md` §5; an organization valuing the managed service should mentally add that €67 back).

**Test environment fixed fees (≈ €83/month).** GKE's free-tier credit covers the zonal test cluster's management fee (−€67.16) and the test Cloud SQL instance plus NAT are cheaper than their AWS counterparts. AWS charges the EKS cluster fee unconditionally per cluster.

Counter-current: **the database runs ≈ €67/month cheaper on AWS**, which offsets a third of GCP's network advantage and is worth remembering if the database ever grows into larger instance classes, where the 2× HA multiplier compounds.

## 4. Hidden Cost Considerations

These are modelled as explicit workbook lines rather than discovered on the first bill:

**Data transfer between services.** Cross-AZ/zone traffic (pod-to-pod and Multi-AZ database replication) is billed ~€0.018/GB on AWS and ~€0.009/GB on GCP; modelled at 50 GB/month (≈ €0.90 / €0.45 — small today, but it scales with traffic, not with instance count, so it grows silently). NAT data processing (≈ €4.10/month at the assumed 100 GB) is the line most likely to exceed its estimate, since every image pull and package update crosses it; it is first on the reconciliation checklist below.

**Storage beyond base allocation.** Database backups (30 daily + PITR WAL) are modelled at 50 GB beyond included allowances (≈ €4.35 AWS / €3.70 GCP monthly). The one-year log archive is the only unboundedly growing store: modelled at 200 GB average (≈ €4.20 / €3.60), it doubles if log volume doubles — the 30-day lifecycle transition to infrequent-access tiers (doc 04) roughly halves its steady-state cost and is assumed in these figures. Registry and snapshot accumulation are held near zero by the lifecycle policies rather than by optimism.

**Charges that exist because the infrastructure exists.** Public IPv4 (€3.36/address/month, both providers), DNS zones (€0.92 AWS / €0.37 GCP for the pair), and internet egress (modelled at 100 GB/month: ≈ €8.30 / €10.00). Egress deserves its own flag: it is the least-measured assumption in this model (doc 01 §6), and at scale it is historically the line that surprises. The first-month reconciliation should compare actual egress against the 100 GB assumption before anything else.

## 5. Optimization Headroom Not Yet Counted

The totals above are deliberately conservative — they price the test environment running 24×7 on spot. Applying doc 04's off-hours schedule (test nodes and database stopped outside 07:00–19:00 weekdays) removes roughly 65% of test compute hours, worth ≈ €30–45/month on AWS and ≈ €15–25/month on GCP beyond the figures shown. Likewise, GCP's automatic sustained-use discounts on 24×7 e2 instances mean its *effective* on-demand compute lands below the listed on-demand column even before any commitment is purchased. Both effects widen rather than narrow the stated totals' safety margin.

## 6. Recommendation

On cost, **GCP is the recommended target** for this workload: ~33% cheaper at committed rates (€436 vs €655/month), with the advantage rooted in durable architectural facts (regional NAT, cluster-fee credit) rather than in promotional pricing, plus the qualitative benefits of an in-country region (Hamina: lowest latency to the user base, in-country data residency). The honest caveats: AWS offers the more mature managed client VPN — GCP's price assumes the team self-manages WireGuard, which this team's history (Phases 1–5 of self-hosted operation) suggests is realistic but is not free in effort; and AWS's database pricing advantage would grow if the database tier ever scales up. Neither caveat changes the recommendation at the analyzed scale.

The purchasing sequence per doc 04 stands regardless of provider: deploy on-demand, reconcile the first 1–2 real bills line-by-line against the workbook (NAT data processing and egress first), then commit the validated production core to 1-year terms.
