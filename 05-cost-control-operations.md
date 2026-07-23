# Cost Control & Operations

**Project:** Cloud Cartographer — cloud migration cost analysis
**Scope:** Concrete, executable controls that complement `04-risk-assessment.md`'s cost-management strategy — a billing alert spec, a review cadence, an automated cleanup policy, and a post-deploy testing checklist. Where doc 04 describes the *strategy*, this document gives the *exact configuration* to implement it, in the same format the project already uses for its Prometheus alerts and verification scripts.

---

## 1. Billing Budget & Alert Spec

Modeled directly on the existing `NodeHighMemory` alert (`automation-alchemy/manifests/monitoring/alert-rules.yaml`) and its Alertmanager Slack route (`automation-alchemy/manifests/monitoring/alertmanager-config.yaml`) — same fields (threshold, duration/evaluation window, severity, destination), applied to billing instead of node memory.

**Native cloud budget resource** (per account/project — `test`, `prod`, `shared`, per doc 04 §1):

| Field | Value |
|---|---|
| Budget amount | Monthly estimate from `03-cost-analysis.md` × 1.20 (20% tolerance, per doc 04 §1) |
| Threshold 1 | 50% of budget, **actual** spend |
| Threshold 2 | 80% of budget, **actual** spend |
| Threshold 3 | 100% of budget, **actual** spend |
| Threshold 4 | 100% of budget, **forecasted** spend (the valuable one — fires mid-month) |
| Evaluation | Daily (AWS Budgets / GCP Billing Budgets both re-evaluate daily; there is no sub-daily granularity on billing data, unlike the 5-minute Prometheus evaluation window) |
| Destination | Same Slack channel and webhook already used for operational alerts: `#alert-devops`, `https://hooks.slack.com/services/T0B1G99PVQA/B0BDBEMNQ4Q/...` (redacted here; see `alertmanager-config.yaml` for the live value) |

**AWS** — `aws budgets create-budget` (abbreviated JSON, the four thresholds above as separate `NotificationWithSubscribers` blocks):
```json
{
  "Budget": {
    "BudgetName": "cloud-cartographer-prod-monthly",
    "BudgetLimit": { "Amount": "459.00", "Unit": "EUR" },
    "TimeUnit": "MONTHLY",
    "BudgetType": "COST"
  },
  "NotificationsWithSubscribers": [
    { "Notification": { "NotificationType": "ACTUAL", "ComparisonOperator": "GREATER_THAN", "Threshold": 50 },
      "Subscribers": [{ "SubscriptionType": "SNS", "Address": "arn:aws:sns:eu-north-1:ACCOUNT:budget-alerts-slack" }] },
    { "Notification": { "NotificationType": "ACTUAL", "ComparisonOperator": "GREATER_THAN", "Threshold": 80 },
      "Subscribers": [{ "SubscriptionType": "SNS", "Address": "arn:aws:sns:eu-north-1:ACCOUNT:budget-alerts-slack" }] },
    { "Notification": { "NotificationType": "ACTUAL", "ComparisonOperator": "GREATER_THAN", "Threshold": 100 },
      "Subscribers": [{ "SubscriptionType": "SNS", "Address": "arn:aws:sns:eu-north-1:ACCOUNT:budget-alerts-slack" }] },
    { "Notification": { "NotificationType": "FORECASTED", "ComparisonOperator": "GREATER_THAN", "Threshold": 100 },
      "Subscribers": [{ "SubscriptionType": "SNS", "Address": "arn:aws:sns:eu-north-1:ACCOUNT:budget-alerts-slack" }] }
  ]
}
```
The `budget-alerts-slack` SNS topic routes to the same `#alert-devops` channel via AWS Chatbot (or a one-function Lambda posting to the existing webhook) — cost alerts land next to `NodeHighMemory` and every other operational alert, on the principle stated in doc 04 §1: cost anomalies are operational incidents.

**GCP** — `gcloud billing budgets create` (one command per environment; thresholds as repeated flags):
```bash
gcloud billing budgets create \
  --billing-account=BILLING_ACCOUNT_ID \
  --display-name="cloud-cartographer-prod-monthly" \
  --budget-amount=EUR372 \
  --threshold-rule=percent=0.5,basis=current-spend \
  --threshold-rule=percent=0.8,basis=current-spend \
  --threshold-rule=percent=1.0,basis=current-spend \
  --threshold-rule=percent=1.0,basis=forecasted-spend \
  --notifications-rule-pubsub-topic=projects/PROJECT_ID/topics/budget-alerts-slack
```
Same pattern: the Pub/Sub topic feeds a Cloud Function that posts to the identical Slack webhook.

**Standing response** (unchanged from doc 04 §1): a 100%-forecast alert on `test` triggers same-day identification and shutdown of the responsible resource, not a sprint-end fix.

---

## 2. Monthly Cost-Review Cadence

| Cadence | Activity | Who |
|---|---|---|
| Weekly (twice-weekly for the first month post-migration) | 15-minute review of Cost Explorer / Cloud Billing reports, grouped by service and by the `component` tag/label, against `cost-comparison-filled.xlsx` (doc 04 §1) | Infra owner |
| Monthly | Full line-by-line reconciliation: every row in the AWS/GCP sheets compared against the actual bill for that category; discrepancies >10% get a note in the workbook's Notes column explaining the delta, not silently absorbed | Infra owner |
| Monthly | Re-check the free-tier dependencies in the `Hidden Costs & Free Tier` sheet — specifically the GKE cluster-fee credit (risk R-5 in `Risk-Assessment-Management-Plan.md`), since it is the one free-tier item actually load-bearing in the steady-state total | Infra owner |
| Quarterly | Revisit the 1,000-user linear extrapolation (doc 01 §4) against real traffic, if/when real production traffic exists; update the node-group sizing assumptions if the linear model no longer holds | Infra owner |

The first month's twice-weekly cadence exists specifically because doc 01 §5–6 flags data transfer and storage growth as the categories modeled with the least measured evidence — that is where reconciliation errors surface first.

---

## 3. Automated Cleanup Policy

| Resource | Policy | Mechanism |
|---|---|---|
| Container registry images (ECR / Artifact Registry) | Keep the last 10 images per repository; delete untagged images older than 7 days | ECR lifecycle policy (`rulePriority`/`countType: imageCountMoreThan`) / Artifact Registry cleanup policy (`gcloud artifacts repositories set-cleanup-policies`) — already noted as a control in doc 04 §2, this section makes it an executable policy rather than a stated intent |
| Test cluster node pools | Scale to 0 outside 07:00–19:00 weekdays (≈65% of test compute-hours removed, doc 04 §2) | AWS: scheduled Application Auto Scaling action on the node group. GCP: Cloud Scheduler → Cloud Function calling `gcloud container clusters resize --num-nodes=0` / restore |
| Test database | Stop on the same 07:00–19:00 schedule (storage continues to bill, compute does not) | RDS: `aws rds stop-db-instance` / `start-db-instance` on a schedule. Cloud SQL: `gcloud sql instances patch --activation-policy=NEVER` / `ALWAYS` |
| Idle resources (unattached volumes, unassociated public IPs, idle LBs, old snapshots) | Monthly sweep; anything untagged (missing the 5-tag schema from doc 04 §4) in the `test` account is a candidate for automatic termination after a warning to `owner` | Scriptable via provider CLIs (`aws resourcegroupstaggingapi get-resources` filtered for missing tags / `gcloud asset search-all-resources`); doc 04 §1 already specifies this as a guardrail, this is the concrete script target |
| Prometheus TSDB | Enforce the configured 1-month retention so the volume cannot grow unbounded (doc 04 §2) | `--storage.tsdb.retention.time=30d` on the Prometheus StatefulSet — already the design assumption in doc 01 §5, stated here as the enforcement mechanism |
| Log archive (S3/GCS) | Lifecycle transition to infrequent-access/Nearline after 30 days (doc 04 §2) | S3 Lifecycle rule / GCS lifecycle rule, `age: 30` → `STANDARD_IA` / `NEARLINE` |

---

## 4. Cloud-Environment Testing Checklist (Post-Deploy Smoke Test)

Modeled directly on `automation-alchemy/verify.sh`'s structure — colored PASS/FAIL output, a `pass()`/`fail()` counter, one `section()` per component, a final tally — extended with the checks that only apply once the workload is actually running in a cloud account rather than Minikube, and explicitly including the **NetworkPolicy-enforcement check that risk R-9 exists precisely because Minikube's default CNI doesn't enforce it.**

```bash
#!/bin/bash
# verify-cloud.sh — post-deploy smoke test for the cloud target environment
# Modeled on automation-alchemy/verify.sh (same PASS/FAIL/section structure)
set -uo pipefail

RED='\033[0;31m'; GREEN='\033[0;32m'; CYAN='\033[0;36m'; NC='\033[0m'
PASS=0; FAIL=0
pass() { echo -e "  ${GREEN}✅ PASS${NC}  $1"; ((PASS++)); }
fail() { echo -e "  ${RED}❌ FAIL${NC}  $1"; ((FAIL++)); }
section() { echo ""; echo -e "${CYAN}━━━ $1 ━━━${NC}"; }

EXTERNAL_LB_URL="https://<frontend-external-lb-hostname>"
INTERNAL_LB_URL="https://<grafana-internal-lb-hostname>"   # reached over VPN
DB_HOST="<managed-db-private-endpoint>"

echo ""
echo -e "${CYAN}=================================================${NC}"
echo -e "${CYAN}  Cloud Cartographer — Cloud Verification Suite  ${NC}"
echo -e "${CYAN}=================================================${NC}"

section "TLS"
if curl -sf -o /dev/null -w '%{http_code}' "$EXTERNAL_LB_URL" | grep -q '200\|301\|302'; then
  pass "External LB serves HTTPS (addresses risk R-2: current environment had no TLS)"
else
  fail "External LB HTTPS check failed"
fi
if openssl s_client -connect "${EXTERNAL_LB_URL#https://}:443" -servername "${EXTERNAL_LB_URL#https://}" </dev/null 2>/dev/null | grep -q "Verify return code: 0"; then
  pass "Certificate chain verifies (provider-managed cert)"
else
  fail "Certificate verification failed"
fi

section "Application"
if curl -sf "$EXTERNAL_LB_URL/health" | grep -q "healthy"; then
  pass "Backend /health returns healthy"
else
  fail "Backend /health failed"
fi

section "Database HA"
if [ "$(aws rds describe-db-instances --db-instance-identifier cloud-cartographer-prod --query 'DBInstances[0].MultiAZ' --output text 2>/dev/null)" = "True" ]; then
  pass "RDS Multi-AZ confirmed active"
else
  fail "RDS Multi-AZ not confirmed - re-run with correct instance identifier / provider CLI"
fi

section "NetworkPolicy enforcement (added because risk R-9: Minikube's default CNI did not enforce this)"
kubectl run netpol-test-src --image=busybox --rm -i --restart=Never --namespace=app -- \
  wget -qO- --timeout=3 http://backend-service.app.svc.cluster.local:8080/health >/tmp/netpol_allowed.out 2>&1
if grep -q "healthy" /tmp/netpol_allowed.out; then
  pass "Allowed path (frontend-labeled pod -> backend) still works"
else
  fail "Allowed path broken - NetworkPolicy is over-restrictive"
fi
kubectl run netpol-test-deny --image=busybox --rm -i --restart=Never --namespace=default -- \
  wget -qO- --timeout=3 http://backend-service.app.svc.cluster.local:8080/health >/tmp/netpol_denied.out 2>&1
if ! grep -q "healthy" /tmp/netpol_denied.out; then
  pass "Denied path (pod outside app namespace -> backend) correctly blocked - NetworkPolicy is ENFORCED"
else
  fail "Denied path succeeded - NetworkPolicy is defined but NOT ENFORCED (this is exactly the Minikube gap from risk R-9; on EKS confirm VPC CNI NetworkPolicy support is enabled, on GKE confirm it was enabled at cluster creation)"
fi

section "VPN-only access to private services"
if ! curl -sf --max-time 5 -o /dev/null "$INTERNAL_LB_URL" 2>/dev/null; then
  pass "Grafana/internal LB is NOT reachable without VPN (expected)"
else
  fail "Internal LB reachable without VPN - private-services requirement violated"
fi

section "ArgoCD sync health"
if [ "$(kubectl get application sorcery-app -n argocd -o jsonpath='{.status.sync.status}' 2>/dev/null)" = "Synced" ]; then
  pass "ArgoCD Application is Synced"
else
  fail "ArgoCD Application not Synced - check kubectl get application sorcery-app -n argocd -o yaml"
fi

section "Budget alert wiring"
if aws budgets describe-budget --account-id ACCOUNT_ID --budget-name cloud-cartographer-prod-monthly >/dev/null 2>&1; then
  pass "Production budget exists and is queryable"
else
  fail "Production budget not found - see section 1 of 05-cost-control-operations.md"
fi

echo ""
echo -e "${CYAN}=================================================${NC}"
TOTAL=$((PASS + FAIL))
echo -e "  Results: ${GREEN}${PASS} passed${NC} / ${RED}${FAIL} failed${NC} / ${TOTAL} total"
if [[ "$FAIL" -eq 0 ]]; then
  echo -e "  ${GREEN}🎉 All checks passed!${NC}"
else
  echo -e "  ${RED}💥 ${FAIL} check(s) failed${NC}"
fi
echo -e "${CYAN}=================================================${NC}"
echo ""
exit "$FAIL"
```

**Placeholders to fill in before running:** `EXTERNAL_LB_URL`, `INTERNAL_LB_URL`, `DB_HOST`, AWS `ACCOUNT_ID` / RDS instance identifier (or the equivalent `gcloud sql instances describe` check on GCP, not shown — mirror the RDS block). This script does not exist as a runnable file anywhere yet; it is provided here as the exact checklist to implement as `verify-cloud.sh` once a cloud account exists to run it against, the same relationship `automation-alchemy/verify.sh` has to the Vagrant-based Phase 3 environment.
