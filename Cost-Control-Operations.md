# Cost Control & Operations
### Phase 6 — Cloud Cost Analysis

---

## 1. Billing Budget & Alerts

Same shape as Sherlock Logs' `HighMemoryUsage` alert (threshold + duration + Slack routing) — applied to dollars instead of percent.

**AWS (Budgets + SNS):**
```
Budget name: phase6-monthly
Amount: €750/month (headroom above the €741.38 current on-demand estimate)
Alert 1 — Actual spend ≥ 80% (€600)  → SNS topic → Slack #alert-devops
Alert 2 — Actual spend ≥ 100% (€750) → SNS topic → Slack #alert-devops
Alert 3 — Forecasted spend ≥ 100%    → SNS topic → Slack #alert-devops
```

**GCP (Budgets & Alerts, Cloud Billing):**
```
Budget name: phase6-monthly
Amount: €550/month (headroom above the €541.37 current on-demand estimate)
Threshold rules: 50%, 80%, 100%, 100% forecasted → Pub/Sub → Slack #alert-devops
```

Both route to the same `#alert-devops` Slack channel already used for infrastructure alerts (Sherlock Logs, Kubernetes Migration) — one place the team already watches, not a new channel to remember.

---

## 2. Monthly Cost-Review Cadence

- **Frequency:** monthly, same sitting as the Risk Assessment review (see `Risk-Assessment-Management-Plan.md`).
- **Process:** pull actual spend from AWS Cost Explorer / GCP Cost Table, compare category-by-category against the `costcomparisonfilled.xlsx` estimate.
- **Trigger:** any category exceeding its estimated line by >15% triggers a focused review of that specific resource (e.g., unexpected data-transfer growth, an oversized instance, a forgotten idle resource).
- **Precedent:** mirrors the existing Grafana-dashboard review habit from Sherlock Logs/Kubernetes Migration, just applied to the billing console instead of infrastructure metrics.

---

## 3. Automated Cleanup Policy

**Container registry (ECR / Artifact Registry):**
```
Lifecycle policy: expire untagged images after 7 days.
Keep only the last 3 tagged images per repository.
```
Directly matches Automation Alchemy's proven rollback pattern: "old images kept — last 3 builds — then automatically cleaned up."

**Test-environment off-hours shutdown:**
```
Schedule: scale test-cluster node pools to 0 outside 08:00–18:00 weekdays.
Mechanism: AWS EventBridge Scheduler / GCP Cloud Scheduler → scale command.
Estimated saving: ~65% on test compute (already noted in the workbook as a
further optimization on top of Spot pricing).
```

---

## 4. Cloud-Environment Testing Methodology

Modeled directly on Automation Alchemy's `verify.sh` smoke-test suite, extended with a cloud-specific check that Kubernetes Migration's Engineering Notes proved is necessary:

```
Post-deploy cloud smoke test:
  1. kubectl get pods -A                    → all Running, 0 CrashLoopBackOff
  2. curl https://<frontend>/health         → 200
  3. curl https://<frontend>/prometheus     → scrapeable
  4. NetworkPolicy enforcement check        → confirm the cloud CNI actually
                                               enforces it (Minikube's default
                                               CNI did NOT — see Kubernetes
                                               Migration Engineering Note, and
                                               Infrastructure-Analysis-Report.md
                                               Section 4 for the exact test)
  5. Trigger one alert rule end-to-end      → confirm it reaches Slack
  6. Confirm ArgoCD shows Synced/Healthy    → all 3 environments (dev/staging/prod)
```

**Why this matters specifically for this migration:** this project has already hit two real "worked locally, didn't work for real" surprises — Minikube's CNI silently not enforcing NetworkPolicy, and `fallocate` behaving differently under ZFS (Sherlock Logs Engineering Note #4). Assume a third is waiting in the cloud, and budget review time for it rather than assuming local behavior transfers directly.

---

## 5. Cost Control — Summary Approach

Cost control here is layered, not a single mechanism:
- **Reserved/Committed pricing** for steady production workloads (~30% savings vs on-demand)
- **Spot instances** for interruption-tolerant test/dev workloads (~83–85% savings)
- **Free-tier usage** where it genuinely applies (GKE test-cluster credit)
- **Monthly budget alerts** at 80%/100% thresholds, routed to the team's existing Slack channel
- **Monthly Cost Explorer review** against the original estimate, to catch drift within 15%
- **Automated cleanup** (registry lifecycle policy, off-hours test scale-down) so idle resources don't silently accumulate cost

No single layer carries the whole strategy — it's the combination that keeps monthly spend predictable and close to the €741.38 (AWS) / €541.37 (GCP) estimate in `costcomparisonfilled.xlsx`.
