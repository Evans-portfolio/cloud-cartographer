# Cloud Provider Comparison — AWS vs. Google Cloud Platform

**Project:** Cloud Cartographer — cloud migration cost analysis
**Regions compared:** AWS `eu-north-1` (Stockholm) · GCP `europe-north1` (Hamina, Finland)
**Note on figures:** This document compares service structures, free tiers, and pricing *models*. The concrete monthly figures live in `costs/cost-comparison.xlsx` and `03-cost-analysis.md`; every claim here carries the official pricing page it should be verified against, since list prices and free-tier terms change without notice.

---

## 1. Why These Two Providers

The brief requires two of the three leading providers by market share. By infrastructure-cloud market share the ranking is AWS (~30%), Microsoft Azure (~20–25%), and Google Cloud (~10–12%); AWS and GCP were selected, and the choice is deliberate rather than default.

AWS is the market leader with the broadest service catalog and the most mature managed-Kubernetes and managed-PostgreSQL offerings — as the incumbent benchmark, any comparison that excludes it is incomplete. GCP was chosen over Azure for three workload-specific reasons. First, Kubernetes provenance: this is a Kubernetes-native migration, GKE is widely regarded as the most polished managed Kubernetes (Google originated Kubernetes), and GKE Standard maps exactly onto the brief's cluster requirements. Second, geography: GCP operates an in-country region — `europe-north1` in Hamina, Finland — offering the lowest possible latency to the Finnish user base and in-country data residency, where Azure's nearest regions (Sweden Central, or the announced Finnish region) are either equivalent to AWS's Stockholm position or not yet generally comparable. Third, pricing-model contrast: GCP's automatic sustained-use discounts and per-second billing make it the most structurally different pricing philosophy from AWS, which makes the comparison genuinely informative rather than two near-identical quotes. Azure remains a credible third option, particularly for organizations with Microsoft enterprise agreements — a consideration that does not apply here.

Both selected regions happen to be among the *cheapest* European regions of their respective providers (Nordic power costs; Hamina is one of Google's most energy-efficient sites), which the cost analysis exploits.

---

## 2. Service Mapping

Every component of the target specification (doc 01, section 10) maps to a managed service on both providers with no functional gaps:

| Requirement | AWS | GCP | Notes |
|---|---|---|---|
| Kubernetes (Standard mode mandated) | EKS Standard | GKE Standard | Auto Mode / Autopilot excluded by the brief on both sides |
| Cluster nodes | EC2 (t3 family) in managed node groups | Compute Engine (e2 family) in node pools | Same 3-pool layout (main / monitoring / tools) on both |
| Managed PostgreSQL + HA + PITR | RDS for PostgreSQL, Multi-AZ | Cloud SQL for PostgreSQL, HA configuration | Structural billing difference — see §5 |
| Object storage (1-yr log archive) | S3 (+ lifecycle to S3-IA) | Cloud Storage (+ lifecycle to Nearline) | Equivalent durability and API model |
| Block storage (PVCs, TSDB) | EBS gp3 | Persistent Disk (balanced) | Both encrypted at rest by default/flag |
| Private container registry | ECR | Artifact Registry | Both support lifecycle/cleanup policies |
| Private networking | VPC, private subnets | VPC, private clusters | GCP VPCs are global; AWS VPCs are regional |
| Outbound from private subnets | NAT Gateway (per AZ) | Cloud NAT (regional) | Structural cost difference — see §5 |
| External load balancer (public frontend) | Application Load Balancer | External Application Load Balancer | AWS bills LCUs; GCP bills forwarding rules + data — see §5 |
| Internal load balancer (private services) | Internal ALB | Internal Application Load Balancer | Same pattern both sides |
| Client VPN into private network | AWS Client VPN (managed) | No managed client VPN → WireGuard on an e2-micro | Genuine service-catalog gap on GCP — see §5 |
| DNS (public + private zones) | Route 53 | Cloud DNS | Both bill per zone + per query |
| TLS certificates | ACM (free for LB-attached certs) | Google-managed certificates (free on LBs) | No cost on either side |
| Workload identity for pods | IRSA (IAM Roles for Service Accounts) | Workload Identity | Equivalent; both replace static keys |
| Budgets & cost anomaly detection | AWS Budgets, Cost Anomaly Detection | Cloud Billing budgets, anomaly alerts | Free on both; used in doc 04's controls |
| Account/environment isolation | AWS Organizations, 3 accounts | 3 GCP projects (one folder) | GCP projects are lighter-weight than AWS accounts |

Official pricing indexes: AWS — https://aws.amazon.com/pricing/ · GCP — https://cloud.google.com/pricing (service-specific URLs are attached to each line item in the cost workbook).

---

## 3. Free Tier Analysis

*Free-tier terms are the least stable part of any provider comparison — AWS in particular restructured its free tier for new accounts in 2025 toward a credits-based model. The terms below reflect the published structure at time of writing and must be re-verified at https://aws.amazon.com/free/ and https://cloud.google.com/free before being relied on.*

**AWS.** Historically three mechanisms: 12-month free allowances for new accounts (e.g., 750 hrs/month of a micro instance, 750 hrs of a micro RDS instance, small S3/EBS allowances), always-free allowances (e.g., 1M Lambda requests/month), and short service-specific trials; newer accounts instead receive a time-limited credit pool. The decisive fact for this project: **EKS has no free tier — the ~$0.10/hour cluster fee applies from the first minute**, and the t3.medium/t3.small nodes this design uses are larger than the free-tier instance class. Realistically, AWS free-tier value for this architecture is limited to modest first-year S3/EBS/data-transfer allowances and the standing 100 GB/month free internet egress (aggregate, all services). Usage caps mean none of it changes the steady-state monthly picture; the free tier is a rounding error here, and the cost analysis deliberately ignores it rather than flattering year-one numbers.

**GCP.** Two mechanisms: a $300 credit valid 90 days for new accounts, and always-free allowances. The always-free items relevant here: **the GKE free tier credits $74.40/month per billing account against cluster management fees — enough to fully cover one zonal or Autopilot cluster's fee** (a regional prod cluster still pays; the zonal *test* cluster's fee can be covered — this is reflected in the workbook's GCP test-cluster row), plus small always-free amounts of Cloud Storage (5 GB, US regions only — not applicable to europe-north1) and an e2-micro instance (US regions only — not applicable). The $300 credit would cover roughly the first month of this deployment but is transient and excluded from steady-state figures.

**Free-tier verdict.** Duration-limited credits distort year-one comparisons and are excluded from the cost model on both sides. The only *structural* free-tier difference that survives into steady state is GKE's monthly cluster-fee credit versus EKS's unconditional cluster fee — worth ~€67/month in GCP's favor for the test cluster. Both providers' free tiers carry the same practical limitations: caps sized for hobby workloads, region restrictions on the GCP always-free items, and terms that change; nothing in either free tier alters an architecture decision for this project.

---

## 4. Pricing Model Comparison

**On-demand.** Pay-per-use with no commitment, per-second billing (60-second minimum) on both providers for the instance families used here. The baseline pricing model for production's first validation months, per the sequencing strategy in doc 04.

**Spot / Spot VMs.** Both providers sell reclaimable spare capacity at deep discounts — typically 60–90% off on-demand, with a ~2-minute (AWS) / 30-second (GCP) reclaim warning. AWS spot prices float with supply and demand per AZ; GCP Spot VM prices are more stable (adjusted at most monthly). Applied identically on both sides of this design: the entire test cluster, never production. AWS: https://aws.amazon.com/ec2/spot/pricing/ · GCP: https://cloud.google.com/spot-vms/pricing

**Long-term commitments.** This is where the providers' philosophies diverge most. AWS offers Reserved Instances and the more flexible Savings Plans (1 or 3 years; no-upfront / partial / all-upfront; ~30–40% savings at 1-year no-upfront; RDS has its own RI program). GCP offers Committed Use Discounts of similar magnitude — but **additionally applies Sustained Use Discounts automatically**: any e2/n1-class instance running a large fraction of the month earns up to ~20–30% off with no commitment, no purchase, and no planning. For a workload like this one — small, always-on, owned by a team without procurement overhead — automatic discounts have real practical value: GCP's effective on-demand price for the 24×7 production pools already sits meaningfully below list, while AWS's list price is what you pay until someone actively buys a commitment. The workbook's Reserved column captures committed pricing on both sides; the sustained-use effect is noted on the GCP rows. AWS: https://aws.amazon.com/savingsplans/pricing/ · GCP: https://cloud.google.com/compute/docs/sustained-use-discounts

**Storage pricing.** Both bill object storage per GB-month by tier with retrieval charges on colder tiers, and block storage per provisioned GB-month. Model-identical; the lifecycle strategy (hot → infrequent-access/Nearline after 30 days for the log archive) works the same on both. AWS: https://aws.amazon.com/s3/pricing/ · GCP: https://cloud.google.com/storage/pricing

**Data transfer.** The shared model: ingress free, egress to the internet billed per GB after a free allowance (AWS: 100 GB/month aggregate; GCP: allowance varies by destination tier — verify current terms), and **inter-AZ/zone traffic billed ~$0.01/GB** on both. Egress pricing is where cloud bills most often surprise; both providers' egress is priced similarly enough that it does not differentiate them for this workload — it simply must be modelled, which the workbook does explicitly. AWS: https://aws.amazon.com/ec2/pricing/on-demand/#Data_Transfer · GCP: https://cloud.google.com/vpc/network-pricing

**Load balancing and DNS.** AWS ALB bills hours plus **LCUs** (Load Balancer Capacity Units — a blended metric of new connections, active connections, processed bytes, and rule evaluations; at this project's ~500 req/s peak, LCU charges are small but nonzero and are estimated from the k6 numbers). GCP bills a flat hourly rate covering the first five forwarding rules plus per-GB data processing — simpler to predict at low scale. DNS: Route 53 $0.50/zone/month, Cloud DNS $0.20/zone/month, both plus per-query charges that are negligible at this traffic. AWS: https://aws.amazon.com/elasticloadbalancing/pricing/ · GCP: https://cloud.google.com/vpc/network-pricing · https://aws.amazon.com/route53/pricing/ · https://cloud.google.com/dns/pricing

---

## 5. Structural Differences That Matter for This Workload

Four asymmetries surfaced during modelling that change the shape (not just the level) of the two bills. These are the findings a per-service price list hides.

**NAT topology: per-AZ vs. regional.** AWS NAT Gateways are zonal — an HA production design needs one per AZ (three), each billing ~€30/month plus data processing, before a single byte of useful work. GCP's Cloud NAT is a regional service: one gateway covers all zones, billed per attached VM-hour plus data. For a three-AZ deployment this is a recurring, architecture-driven cost advantage to GCP of roughly 2× on the NAT line. (AWS mitigation exists — a single shared NAT — but reintroduces a cross-AZ single point of failure and cross-AZ data charges, i.e., it trades away exactly the HA the requirements mandate.)

**HA database billing: opaque multiplier vs. explicit 2×.** RDS Multi-AZ is priced as a distinct (higher) rate for the instance — the standby is baked into the Multi-AZ price. Cloud SQL HA bills transparently as 2× the instance *and* 2× the storage. Neither is inherently cheaper — it depends on the instance class — but they must be quoted carefully: comparing an AWS Single-AZ price against a GCP HA price (an easy calculator mistake) misstates the comparison by roughly half.

**Cluster management fees.** Identical list price (~$0.10/hour ≈ €67/month per cluster) — but GKE's free-tier credit (§3) covers one zonal cluster, which this design's test cluster is. Net effect: AWS pays two cluster fees, GCP effectively pays one.

**Managed client VPN.** AWS Client VPN exists as a managed service (billed per endpoint-association-hour plus per connection-hour — the per-connection component makes it surprisingly expensive for always-on use). GCP has no managed *client* VPN (Cloud VPN is site-to-site), so this design substitutes a self-managed WireGuard instance on an e2-micro — cheaper in euros, but it shifts patching and key management onto the team. This is the one place in the mapping where a requirement is met by different *kinds* of solution on the two providers, and it is a fair example of the managed-vs-self-managed tradeoff in miniature.

---

## 6. CI/CD: GitLab Deployment Options

The brief mandates GitLab for Git and CI and asks for an explicit managed-vs-self-managed comparison.

**Managed (GitLab.com SaaS).** Zero infrastructure cost and zero maintenance. The Free tier includes 400 compute minutes/month on shared runners and 5 GB storage per namespace — workable for this project's pipeline volume (test + build + Trivy scan per push) only at low activity; a busy week exhausts it. Paid tiers (Premium, per-user/month) raise limits and add features this project does not need. Hosted shared runners bill by compute-minute beyond included quotas.

**Self-managed (the modelled choice).** One VM in the shared account (t3.large / e2-standard-2 — GitLab's documented minimum is ~4 GB RAM plus swap, comfortable at 8 GB) runs the GitLab instance, exactly as Gitea runs on the current Hetzner host. CI runners then cost nothing marginal: **GitLab Kubernetes runners execute in the existing `tools` node pool, which is already paid for** — the same pattern as the current infrastructure's Jenkins k8s runners. Self-managed also keeps source code inside the private network (consistent with this project's private-by-default posture) and has no per-user or per-minute metering.

**Verdict.** For a team already operating a self-hosted Git server, self-managed GitLab plus in-cluster runners is the cost-optimal and operationally familiar choice, and is what the workbook prices. The honest counterweight: it adds one more system to patch and back up, and GitLab.com's free tier would genuinely suffice for a low-activity month — an organization without existing self-hosting experience should weigh the maintenance burden more heavily than the euro difference. Reference: https://about.gitlab.com/pricing/ · https://docs.gitlab.com/ee/install/requirements.html

**ArgoCD** (mandated for CD) is open-source and runs in-cluster on both providers at zero license cost; its footprint is inside the `tools` pool already sized in doc 01.

---

## 7. Supplementary and Hidden Costs

Charges that appear on real bills but rarely in first estimates — each carried as an explicit workbook line or noted here as monitored-but-negligible:

**Public IPv4 addresses.** Both providers now charge for public IPv4 (~$0.005/hour ≈ €3.3/month per address on AWS; GCP charges for in-use external IPs). Small per-address, but the industry-wide shift to billing IPv4 is recent enough that older cost guides omit it entirely. Workbook line on both sheets.

**NAT data processing.** The per-GB processing charge on NAT traffic (image pulls, package updates, external API calls) routinely exceeds the NAT hourly charge itself and is the single most-cited "surprise" line on small-cluster bills. Workbook line, sized from baseline network observations.

**Cross-AZ replication and pod traffic.** Multi-AZ HA is not only an instance cost: RDS Multi-AZ replication and any pod-to-pod traffic crossing AZ boundaries bills per GB. Workbook line.

**Backup and snapshot accumulation.** 30 daily backups plus PITR logs bill beyond the included allowance (AWS includes backup storage up to 100% of provisioned DB storage; GCP bills backup storage separately). Old EBS/PD snapshots persist until deleted — covered by doc 04's lifecycle sweep. Workbook line for DB backups.

**Monitoring and logging platform charges.** Because the brief mandates *self-hosted* Grafana/Prometheus/Loki, the large hidden cost most cloud migrations hit here — per-GB CloudWatch Logs / Cloud Logging ingestion — is structurally avoided. Residual exposure: control-plane audit logs and the default log streams of managed services, which flow into CloudWatch/Cloud Logging regardless. At this scale they sit within free allowances; they are monitored (doc 04 anomaly detection) rather than modelled.

**API request pricing.** S3/GCS per-request charges, ECR/Artifact Registry data transfer on image pulls, Route 53/Cloud DNS per-query billing: all real, all fractions of a euro monthly at this workload. Acknowledged, monitored, not itemized.

**Management-service floors.** The unavoidable per-existence charges this architecture accepts: two cluster management fees (one on GCP net of credit), per-zone DNS fees, and the VPN endpoint (AWS) — the "cost of the scaffolding" that §4 of doc 01 identified as the true driver of this workload's bill.

---

## 8. Comparison Verdict

The filled cost model (`costs/cost-comparison.xlsx`, analysed in `03-cost-analysis.md`) settles the question the structural analysis in §3–5 raised. At 1-year committed rates the target infrastructure costs **€655/month on AWS versus €436/month on GCP (~33% difference)**, and the gap decomposes exactly along the asymmetries identified above: GCP's regional Cloud NAT versus AWS's per-AZ NAT gateways (≈ €86/month), the GKE free-tier credit erasing the test cluster's management fee, and the self-managed WireGuard VPN versus AWS Client VPN (≈ €67/month, with the caveat that the difference is partly paid in self-management effort rather than euros). AWS wins one category outright — the HA database, ≈ €67/month cheaper, because Cloud SQL's explicit 2× HA billing outweighs RDS Multi-AZ pricing at this instance size — but the network effect dominates at this workload's scale. **GCP is therefore the recommended provider on cost**, reinforced by the in-country europe-north1 region; the full reasoning, caveats, and purchasing sequence are in `03-cost-analysis.md` §6.
