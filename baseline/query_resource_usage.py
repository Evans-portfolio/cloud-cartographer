import json
import urllib.request
import urllib.parse
import sys
from datetime import datetime, timezone

PROM = "http://localhost:9090"
START = 1784390589
END = 1784392400
RANGE_S = END - START + 20  # small buffer
TIME = END + 5

QUERIES = {
    "avg_cpu_cores": f'avg_over_time(sum by (namespace,pod) (rate(container_cpu_usage_seconds_total{{namespace!="",pod!=""}}[1m]))[{RANGE_S}s:15s])',
    "max_cpu_cores": f'max_over_time(sum by (namespace,pod) (rate(container_cpu_usage_seconds_total{{namespace!="",pod!=""}}[1m]))[{RANGE_S}s:15s])',
    "avg_mem_bytes": f'avg_over_time(sum by (namespace,pod) (container_memory_working_set_bytes{{namespace!="",pod!=""}})[{RANGE_S}s:15s])',
    "max_mem_bytes": f'max_over_time(sum by (namespace,pod) (container_memory_working_set_bytes{{namespace!="",pod!=""}})[{RANGE_S}s:15s])',
}

def query(promql):
    params = urllib.parse.urlencode({"query": promql, "time": str(TIME)})
    url = f"{PROM}/api/v1/query?{params}"
    with urllib.request.urlopen(url, timeout=30) as resp:
        data = json.loads(resp.read())
    if data.get("status") != "success":
        print(f"QUERY FAILED: {promql}\n{data}", file=sys.stderr)
        return {}
    out = {}
    for item in data["data"]["result"]:
        ns = item["metric"].get("namespace", "?")
        pod = item["metric"].get("pod", "?")
        val = float(item["value"][1])
        out[(ns, pod)] = val
    return out

results = {name: query(q) for name, q in QUERIES.items()}

pods = set()
for d in results.values():
    pods.update(d.keys())

rows = []
for (ns, pod) in pods:
    avg_cpu = results["avg_cpu_cores"].get((ns, pod), 0.0) * 1000  # millicores
    max_cpu = results["max_cpu_cores"].get((ns, pod), 0.0) * 1000
    avg_mem = results["avg_mem_bytes"].get((ns, pod), 0.0) / (1024 * 1024)  # MiB
    max_mem = results["max_mem_bytes"].get((ns, pod), 0.0) / (1024 * 1024)
    rows.append((ns, pod, avg_cpu, max_cpu, avg_mem, max_mem))

rows.sort(key=lambda r: r[3], reverse=True)  # sort by peak cpu desc

start_iso = datetime.fromtimestamp(START, tz=timezone.utc).isoformat()
end_iso = datetime.fromtimestamp(END, tz=timezone.utc).isoformat()

lines = []
lines.append("Performance Baseline - Resource Usage Report")
lines.append(f"Test window: {start_iso}  ->  {end_iso}  ({RANGE_S}s)")
lines.append(f"Covers: pgbench run + k6 30-min ramp load test (10->200 VUs)")
lines.append("")
header = f"{'NAMESPACE':<12} {'POD':<45} {'AVG_CPU(mcores)':>16} {'PEAK_CPU(mcores)':>17} {'AVG_MEM(MiB)':>13} {'PEAK_MEM(MiB)':>14}"
lines.append(header)
lines.append("-" * len(header))
for ns, pod, avg_cpu, max_cpu, avg_mem, max_mem in rows:
    lines.append(f"{ns:<12} {pod:<45} {avg_cpu:>16.2f} {max_cpu:>17.2f} {avg_mem:>13.2f} {max_mem:>14.2f}")

lines.append("")
lines.append("Per-namespace totals:")
ns_totals = {}
for ns, pod, avg_cpu, max_cpu, avg_mem, max_mem in rows:
    t = ns_totals.setdefault(ns, [0.0, 0.0, 0.0, 0.0])
    t[0] += avg_cpu
    t[1] += max_cpu
    t[2] += avg_mem
    t[3] += max_mem
for ns, (a_c, m_c, a_m, m_m) in sorted(ns_totals.items(), key=lambda x: -x[1][1]):
    lines.append(f"  {ns:<12} avg_cpu={a_c:>9.2f}mc  peak_cpu={m_c:>9.2f}mc  avg_mem={a_m:>9.2f}MiB  peak_mem={m_m:>9.2f}MiB")

report = "\n".join(lines)
print(report)

with open("/home/devops/perf-baseline/resource_usage_report.txt", "w") as f:
    f.write(report + "\n")

with open("/home/devops/perf-baseline/resource_usage_raw.json", "w") as f:
    json.dump({
        "start_epoch": START, "end_epoch": END, "range_seconds": RANGE_S,
        "rows": [{"namespace": ns, "pod": pod, "avg_cpu_millicores": ac, "peak_cpu_millicores": mc,
                  "avg_mem_mib": am, "peak_mem_mib": mm} for ns, pod, ac, mc, am, mm in rows]
    }, f, indent=2)
