# Risk Assessment & Management Plan
### Phase 6 — Cloud Cost Analysis

Following this project's own Engineering Notes tradition (Sherlock Logs, Kubernetes Migration) of naming a failure mode plainly rather than glossing over it — the difference here is these are risks identified *before* they happen, not bugs already hit and fixed.

---

## Risk Register

| # | Risk | Likelihood | Impact | Mitigation | Owner |
|---|---|---|---|---|---|
| 1 | Cloud costs exceed the €741.38/mo (AWS) / €541.37/mo (GCP) estimate due to unmetered traffic growth | Medium | High | Billing budget + alerts at 80%/100% of budget (see Cost-Control-Operations.md); monthly Cost Explorer / Cost Table review against the original workbook estimate | You |
| 2 | Single-instance components (test DB, self-managed GitLab VM) fail with no failover | Medium | Medium | Accepted risk for test/shared environments per the brief's "use your best judgement" allowance for test — documented explicitly here rather than silently absent from the report | You |
| 3 | No TLS on any current endpoint (`sorcery.local` and all prior-phase services are plain HTTP) | High (as-is today) | High | Add ACM (AWS) / Google-managed certificate (GCP) on the external load balancer before any production traffic — low cost, should be resolved pre-launch, not treated as optional | You |
| 4 | GKE free-tier credit ($74.40/mo) expires, is revoked, or terms change | Low | Low | Re-verify in the GCP billing console before final submission; on-demand fallback price (€67.16/mo) is already in the workbook, so the cost impact if it disappears is known and small | You |
| 5 | ArgoCD's `selfHeal: true` silently reverts a manual emergency fix applied directly to the cluster during an incident | Low | Medium | Document a "pause auto-sync" step as the first action in any incident runbook, before making a manual change; resume sync once the fix is committed to Git properly | You |
| 6 | Spot instance interruption during a test-environment CI run | Medium | Low | Acceptable by design — Jenkins retries failed builds automatically; Spot is never used for production, only test-cluster nodes | You |
| 7 | Vault / External Secrets Operator outage blocks secret rotation or new pod startup (GitOps Galaxy's secrets pattern) | Low | Medium | Not yet mitigated — Vault has no documented HA configuration in this project. Flagged here as an open gap rather than assumed away | You |
| 8 | Free-tier / on-demand pricing assumptions go stale between report submission and actual migration | Medium | Medium | Every workbook row cites an official pricing URL and a stated pricing date (2026-07-18) specifically so prices can be re-verified before actual spend commitment | You |
| 9 | Public IPv4 hourly charges (a 2024 AWS pricing change) or equivalent GCP charges are missed in a future resource addition | Low | Low | Flagged explicitly in the workbook as "a classic hidden cost" and pulled into the consolidated Hidden Costs & Free Tier sheet, specifically so it isn't forgotten when new public-facing resources are added later | You |
| 10 | Local (Minikube) behavior doesn't match real cloud CNI/storage behavior after migration | Medium | Medium | Directly precedented — Phase 5 found Minikube's default CNI doesn't enforce NetworkPolicy, and Phase 4 found `fallocate` behaves differently under ZFS. Testing methodology (see Cost-Control-Operations.md) explicitly includes a NetworkPolicy-enforcement check for this exact reason | You |

---

## Management Approach

Risks are reviewed on the same monthly cadence as the cost-tracking review (see `Cost-Control-Operations.md`), so risk review and cost review happen in the same sitting rather than as separate forgotten processes. New risks are added to this table as they're identified, following the same pattern already used for infrastructure bugs in the Engineering Notes sections throughout this project: name the failure mode, name the fix, don't wait for it to actually happen first if it's foreseeable now.

**Severity triage:** any risk marked **High** impact gets addressed before production go-live, regardless of likelihood (risk #3, TLS, is the clearest current example — high impact, currently unmitigated, and cheap to fix). **Medium/Low** risks are tracked and reviewed monthly but don't block launch.

**What's genuinely still open, stated plainly:** risk #3 (TLS) and risk #7 (Vault HA) are the two items on this table with no mitigation yet in progress — everything else either has an active mitigation or is an accepted, documented trade-off for the test/shared environments specifically.
