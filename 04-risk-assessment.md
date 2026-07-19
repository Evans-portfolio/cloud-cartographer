# Risk Assessment & Management Plan

**Project:** Cloud Cartographer — cloud migration cost analysis
**Scope:** Cost management controls, resource optimization strategy, risk mitigation approach, and resource tagging strategy for the target AWS (eu-north-1) and GCP (europe-north1) deployments described in `01-infrastructure-analysis.md` and priced in `costs/cost-comparison.xlsx`.

---

## 1. Cost Management Controls

The central risk of any cloud migration is not a single large purchase but silent accumulation: resources that keep billing after their purpose ends, data that grows past free allocations, and traffic charges nobody modelled. The controls below are designed so that every cost surprise is caught within days, not at month-end.

**Budgets.** One budget per account/project — `test`, `prod`, and `shared` — because the account separation mandated by the requirements makes per-environment budgets trivial and exact (no tag-based estimation needed at the top level). Each budget is set at the monthly estimate from `03-cost-analysis.md` plus a 20% tolerance. On AWS this is AWS Budgets; on GCP, Cloud Billing budgets. A fourth, organization-level budget covers the total across all three, guarding against the failure mode where each account is individually under budget but a forgotten fourth account is not.

**Alert thresholds.** Each budget alerts at 50%, 80%, and 100% of the monthly amount on *actual* spend, plus one alert at 100% on *forecasted* spend — the forecast alert is the valuable one, since it fires mid-month while there is still time to act. Alerts route to the same Slack channel already used for operational alerting (`#alert-devops`), on the principle that cost anomalies are operational incidents. A 100%-forecast alert on the `test` account has a standing response: identify and stop the responsible resource the same day, not at sprint end.

**Anomaly detection.** Beyond static budgets, AWS Cost Anomaly Detection / GCP's cost anomaly alerts are enabled with default sensitivity. These catch the class of problem budgets miss: a resource that is individually cheap but suddenly grows (a log bucket without lifecycle rules, a NAT gateway processing unexpected traffic).

**Weekly review.** A 15-minute weekly review of the cost console (Cost Explorer / Cloud Billing reports) grouped by service and by the `component` tag, comparing against the estimate in the cost workbook. The first month after migration this happens twice weekly, because the first weeks are when modelling errors surface — particularly in data transfer, which is the category this analysis estimates with the least measured evidence (flagged as assumptions in doc 01, sections 5–6).

**Guardrails on expensive mistakes.** Service quotas are left at or lowered to sane values in the test account (e.g., maximum instance count, no GPU families), so a misconfigured autoscaler or a compromised credential cannot scale into a large bill. IAM in the test account denies creation of instance families larger than the approved sizes.

---

## 2. Resource Optimization Strategy

The baseline measurements (doc 01) established that the application requires a fraction of the smallest structural footprint the requirements allow. The optimization strategy therefore focuses on not paying for capacity that exists only as scaffolding.

**Start small, scale on evidence.** Every instance in the specification is the smallest viable for its role, with horizontal autoscaling configured to add capacity if real traffic exceeds the extrapolation. This inverts the common failure mode of provisioning for imagined peak load: the autoscaler handles surprise growth, and the bill only rises when usage actually does. The trigger for revisiting sizes is measured, sustained node CPU above ~60% or memory pressure events — both already alerting via the Prometheus rules carried over from the previous phases.

**Spot/preemptible for test.** The entire test cluster runs on spot (AWS) / Spot VMs (GCP), at a 60–90% discount. The interruption risk (2-minute reclaim notice) is acceptable in test by definition; ArgoCD's self-heal redeploys evicted workloads automatically, which converts spot interruptions from an incident into a non-event. Production remains on-demand or reserved — spot is not used where the requirements mandate availability.

**Off-hours shutdown for test.** The test environment serves working-hours development. Scaling its node groups to zero outside 07:00–19:00 on weekdays (a scheduled autoscaling action on AWS; a scheduled Cloud Function or node-pool resize on GCP) removes ~65% of test compute hours (60 of 168 weekly hours retained). The test database stops on the same schedule (both RDS and Cloud SQL support stop/start; storage continues to bill, compute does not). Combined with spot pricing, test compute lands at roughly 10–15% of what an always-on, on-demand equivalent would cost — this combined figure appears as the test-environment line in the cost analysis.

**Committed discounts for the stable core.** Production's structural minimum — the node groups, the HA database — runs 24×7 by requirement and is therefore the ideal candidate for 1-year commitments (no-upfront Reserved Instances / Committed Use Discounts, ~30–40% savings). The strategy is deliberately sequenced: **run the first 1–2 months on-demand, confirm the sizes are right, then commit.** Committing before validating sizes converts a right-sizing mistake into a year-long contract for the wrong instance. The workbook's Reserved column quantifies exactly what this sequencing earns.

**Storage lifecycle policies.** The one-year log archive transitions to infrequent-access storage after 30 days (S3 Lifecycle / GCS lifecycle to Nearline), roughly halving the cost of the dominant storage line. The container registry keeps only the last 10 images per repository via lifecycle policy — untagged and superseded images are the classic slow leak. Prometheus retention is enforced at the configured one month so the TSDB volume cannot grow unbounded.

**Idle-resource hygiene.** A monthly sweep (scriptable via provider CLIs) lists unattached block volumes, unassociated public IPs, idle load balancers, and old snapshots. Each of these bills while doing nothing, and each is a known residue of testing and experimentation. In the test account, resources missing mandatory tags (below) are candidates for automatic termination after warning.

---

## 3. Risk Mitigation Approach

Risks are grouped by likelihood and blast radius; each carries a concrete mitigation, most of which are already embedded in the target design.

**Cost overrun (high likelihood, medium impact).** The most probable failure of this migration is not an outage but a bill 2–3× the estimate, driven by the categories this analysis could only assume: NAT data processing, cross-AZ transfer, and internet egress. Mitigation: the controls in section 1, plus a deliberate first-month posture of treating the cost estimate as a hypothesis to validate — comparing the real bill line-by-line against `cost-comparison.xlsx` and correcting the model. The workbook's structure (one row per billable item, per environment) exists precisely to make this reconciliation mechanical.

**Services behave differently in the cloud (high likelihood, low-to-medium impact).** Local Minikube behavior does not transfer perfectly: managed-database connection limits and TLS enforcement differ from an in-cluster Postgres pod, LB health checks are stricter than NodePort access, and workload identity replaces the implicit permissions of a single-host setup. Mitigation: the test environment is deployed first and completely, and every component is verified there — including deliberately unpleasant tests (killing a node to confirm multi-AZ failover, restoring the database from backup and from PITR, confirming the VPN path to every private service) — before production is built. A backup that has never been restored is a hope, not a control; the restore test is a hard gate.

**Vendor and migration lock-in (medium likelihood, low near-term impact).** Mitigation is architectural and already in place: the entire deployment is declarative (Helm + ArgoCD from Git), the application is containerized, and the only managed services with data gravity are PostgreSQL (standard engine, portable via dump/replication) and object storage (S3-compatible APIs). Re-targeting the manifests to the second-choice provider is measured in days, not months — one of the reasons this analysis prices two providers rather than one.

**Single-region dependency (accepted risk).** Both target designs are multi-AZ but single-region. A full regional outage takes the service down. For this system's scale and audience, multi-region active-active is not cost-justified; the accepted mitigation is that backups (database, Git, registry images) are replicated cross-region, making a region loss a recovery scenario rather than a data-loss scenario. This acceptance is recorded here deliberately: an unwritten accepted risk becomes an unowned one.

**Credential and access risk (low likelihood, high impact).** A leaked key with broad permissions is the fastest route to both a security incident and a five-figure bill (cryptomining on stolen credentials is the canonical cloud cost disaster). Mitigation: no long-lived static keys — workload identity for services, SSO with short-lived sessions for humans, least-privilege roles per account, and the test-account quota guardrails from section 1 capping the damage of any single compromise.

**Knowledge concentration (medium likelihood, slow-burn impact).** This infrastructure is currently understood end-to-end by one person. Mitigation: this documentation set is written to be the onboarding path, every operational action is in Git or in a runbook section of the repo, and no undocumented manual steps exist in the deployment path (the GitOps design enforces this structurally).

---

## 4. Resource Tagging Strategy

Tags are applied from the first resource created, not retrofitted — untagged spend is unattributable spend, and retro-tagging is notoriously never finished. The schema is deliberately small, because a five-tag schema that is always applied beats a fifteen-tag schema that is usually skipped.

| Tag / Label | Values | Purpose |
|---|---|---|
| `project` | `cloud-cartographer` | Separates this system from anything else in the org |
| `environment` | `test` \| `prod` \| `shared` | Cost attribution per environment; redundant with account boundaries by design (defense in depth for cost reporting) |
| `component` | `app` \| `database` \| `monitoring` \| `tools` \| `network` \| `cicd` \| `storage` | The breakdown axis for the weekly cost review; mirrors the categories in the cost workbook so bill and estimate reconcile 1:1 |
| `managed-by` | `terraform` \| `argocd` \| `manual` | Anything tagged `manual` is a cleanup candidate by default |
| `owner` | contact identifier | Who to ask before deleting; required for the automated test-account cleanup to send warnings |

Enforcement is automated, not aspirational: on AWS, tag policies plus an SCP-level requirement on resource creation in the test account; on GCP, an organization policy requiring the equivalent labels. Kubernetes-internal resources carry the same keys as labels, propagated by the Helm chart's common labels block, so cluster-level cost tooling (e.g., the provider's built-in EKS/GKE cost allocation) splits node costs by workload along the same axes. Cloud provider cost-allocation reports are configured to activate all five tags so they appear in billing exports from day one.

---

## 5. Summary of Controls

The plan reduces to five standing mechanisms, all cheap and all automated where possible: per-account budgets with forecast alerts into the operational Slack channel; a weekly (initially twice-weekly) cost review reconciled against the estimate workbook; spot + off-hours scheduling holding the test environment to a fraction of list price, with commitments purchased for production only after sizes are validated; lifecycle policies on every growing store (logs, registry, snapshots) so nothing accumulates unbounded; and a mandatory five-tag schema enforced at creation time so every euro on the bill maps to an environment and a component. Together they address the three cost risks called out in the project brief — idle resources, data transfer, and accumulating storage — with a named mechanism for each.
