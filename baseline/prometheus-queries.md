# Prometheus Queries Used for Baseline Evidence

Test window: `2026-07-18T16:03:09Z` to `2026-07-18T16:33:20Z` (UTC), the k6 ramp
load test (10→200 VUs).

## Why raw PromQL instead of the stock Kubernetes dashboards

The stock `kubernetes-mixin` dashboards (`Kubernetes / Compute Resources /
Namespace (Pods)`, `Kubernetes / Compute Resources / Pod`) filter on
`container!=""`. This cluster's cAdvisor/kubelet metrics do not populate a
`container` label on `container_cpu_usage_seconds_total` or
`container_memory_working_set_bytes` for pods in the `app` namespace — those
panels render "No data". Confirmed via:

```
container_cpu_usage_seconds_total{namespace="app",container!=""}  -> empty result set
```

All panels below were built in Grafana Explore / ad-hoc dashboard panels using
queries that aggregate by `pod` only, which the metrics do support.

## CPU per pod (`app` namespace)

```promql
sum by (pod) (rate(container_cpu_usage_seconds_total{namespace="app"}[1m]))
```

## Memory (working set) per pod (`app` namespace)

```promql
sum by (pod) (container_memory_working_set_bytes{namespace="app"})
```

## Node network throughput (per-pod network metrics are unavailable — see below)

`container_network_receive_bytes_total` / `container_network_transmit_bytes_total`
do not exist anywhere in this Prometheus's metric catalog (checked via
`/api/v1/label/__name__/values`) — likely dropped by the kube-prometheus-stack
kubelet ServiceMonitor's `metricRelabelings` to control cardinality. Node-level
throughput on the primary interface is used as a proxy instead:

```promql
rate(node_network_receive_bytes_total{device="eth0"}[1m])
rate(node_network_transmit_bytes_total{device="eth0"}[1m])
```

## CPU by namespace (cost-analysis context)

```promql
sum by (namespace) (rate(container_cpu_usage_seconds_total[1m]))
```

Confirms `logging` (pre-Loki, Elasticsearch+Kibana) and `kube-system` dominated
cluster CPU while `app`/`database` stayed low even at 200 VUs — see
[resource_usage_report.txt](resource_usage_report.txt) for the full per-pod
breakdown.

## Per-pod peak/average CPU and memory over the exact test window

Used to generate `resource_usage_report.txt` / `resource_usage_raw.json` — see
[query_resource_usage.py](query_resource_usage.py) for the exact subquery-based
avg/max PromQL run at `time=<window end>`.
