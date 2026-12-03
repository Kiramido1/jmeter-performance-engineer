#!/usr/bin/env python3
"""Analyze an Apache JMeter CSV results file (JTL) from the raw samples.

    analyze-results.py RESULTS.jtl [--criteria FILE] [--exclude-rampup SEC]
                       [--target-rps N] [--compare BASELINE.jtl]
                       [--md OUT.md] [--json OUT.json] [--scenario NAME]

What it does
  * overall, per-request and per-transaction statistics; percentiles are computed
    from the underlying samples (nearest-rank), never by averaging percentiles
  * error breakdown by category (HTTP 4xx/5xx, auth, assertion, timeouts, DNS, TLS, ...)
  * time series and a first-third vs last-third degradation check
  * PASS / FAIL / INCONCLUSIVE against approved criteria, or OBSERVATIONAL without
  * optional comparison with a baseline run, including a comparability check

Criteria file (.properties): max_avg_ms, max_p95_ms, max_p99_ms, max_error_pct,
min_throughput_rps, and per label: label.<Label>.max_p95_ms (same metric names).

Exit codes: 0 PASS or OBSERVATIONAL, 1 FAIL, 2 usage/input error, 3 INCONCLUSIVE.
Standard library only.
"""
import argparse
import csv
import json
import math
import os
import sys
from collections import Counter, defaultdict

TX_MARKER = "Number of samples in transaction"
REQUIRED = ("timeStamp", "elapsed", "label", "responseCode", "success")
MIN_SAMPLES_FOR_VERDICT = 100


def pct(sorted_vals, p):
    """Nearest-rank percentile on an ascending list."""
    if not sorted_vals:
        return None
    k = max(0, math.ceil(p / 100.0 * len(sorted_vals)) - 1)
    return sorted_vals[k]


class Bucket:
    __slots__ = ("elapsed", "errors", "first", "last", "bytes", "sent", "latency", "connect", "threads")

    def __init__(self):
        self.elapsed = []
        self.errors = 0
        self.first = None
        self.last = None
        self.bytes = 0
        self.sent = 0
        self.latency = 0
        self.connect = 0
        self.threads = 0

    def add(self, r):
        self.elapsed.append(r["elapsed"])
        if not r["ok"]:
            self.errors += 1
        ts = r["ts"]
        self.first = ts if self.first is None or ts < self.first else self.first
        self.last = ts if self.last is None or ts > self.last else self.last
        self.bytes += r["bytes"]
        self.sent += r["sent"]
        self.latency += r["latency"]
        self.connect += r["connect"]
        if r["threads"] > self.threads:
            self.threads = r["threads"]

    def stats(self, span_sec=None):
        n = len(self.elapsed)
        if n == 0:
            return {"samples": 0}
        s = sorted(self.elapsed)
        if span_sec is None:
            span_sec = (self.last - self.first) / 1000.0
        rps = n / span_sec if span_sec and span_sec > 0 else None
        return {
            "samples": n,
            "errors": self.errors,
            "error_pct": round(100.0 * self.errors / n, 3),
            "avg_ms": round(sum(s) / n, 1),
            "min_ms": s[0],
            "median_ms": pct(s, 50),
            "p90_ms": pct(s, 90),
            "p95_ms": pct(s, 95),
            "p99_ms": pct(s, 99),
            "max_ms": s[-1],
            "throughput_rps": round(rps, 2) if rps is not None else None,
            "avg_bytes": round(self.bytes / n, 1),
            "avg_sent_bytes": round(self.sent / n, 1),
            "recv_kb_per_sec": round(self.bytes / 1024.0 / span_sec, 2) if span_sec and span_sec > 0 else None,
            "avg_latency_ms": round(self.latency / n, 1),
            "avg_connect_ms": round(self.connect / n, 1),
            "max_threads": self.threads,
        }


def classify_error(code, message, failure):
    text = f"{code} {message} {failure}".lower()
    if code.isdigit():
        c = int(code)
        if c in (401, 403):
            return "Authentication/authorization (HTTP 401/403)"
        if c == 429:
            return "Rate limited (HTTP 429)"
        if 400 <= c < 500:
            return "HTTP 4xx client error"
        if 500 <= c < 600:
            return "HTTP 5xx server error"
        return "Assertion / application-level failure"
    if "unknownhost" in text or "name or service not known" in text:
        return "DNS resolution error"
    if "bindexception" in text or "cannot assign requested address" in text or "too many open files" in text:
        return "Load generator resource exhaustion (ports / file descriptors)"
    if "ssl" in text or "tls" in text or "certificate" in text or "handshake" in text:
        return "TLS/SSL error"
    if "connecttimeout" in text or "connect timed out" in text or "connection timed out" in text:
        return "Connection timeout"
    if "read timed out" in text or "sockettimeout" in text:
        return "Read (response) timeout"
    if "connection refused" in text or "httphostconnect" in text:
        return "Connection refused"
    if "connection reset" in text or "broken pipe" in text or "nohttpresponse" in text or "socketexception" in text \
            or "connectionclosed" in text or "failed to respond" in text:
        return "Connection reset / dropped"
    if not code.strip() and failure:
        return "Assertion / application-level failure"
    return "Other non-HTTP error"


def to_int(row, idx, default=0):
    if idx is None:
        return default
    try:
        return int(row[idx])
    except (ValueError, IndexError):
        return default


def load(path, skip_start=0, skip_end=0):
    """Returns (rows, meta). Rows are dicts with normalised fields."""
    rows, bad = [], 0
    try:
        fh = open(path, "r", encoding="utf-8", errors="replace", newline="")
    except OSError as exc:
        raise SystemExit(f"ERROR: cannot read {path}: {exc}")
    with fh:
        first = fh.read(1)
        fh.seek(0)
        if first == "<":
            print("ERROR: this JTL is XML. Re-run with -Jjmeter.save.saveservice.output_format=csv "
                  "(run-jmeter.sh does this for you).", file=sys.stderr)
            sys.exit(2)
        reader = csv.reader(fh)
        try:
            header = next(reader)
        except StopIteration:
            print(f"ERROR: {path} is empty", file=sys.stderr)
            sys.exit(2)
        col = {name.strip(): i for i, name in enumerate(header)}
        missing = [c for c in REQUIRED if c not in col]
        if missing:
            print(f"ERROR: {path} has no header row with columns {missing}. "
                  "Save results with jmeter.save.saveservice.print_field_names=true.", file=sys.stderr)
            sys.exit(2)
        g = col.get
        for row in reader:
            try:
                rows.append({
                    "ts": int(row[col["timeStamp"]]),
                    "elapsed": int(row[col["elapsed"]]),
                    "label": row[col["label"]],
                    "code": row[col["responseCode"]].strip(),
                    "ok": row[col["success"]].strip().lower() == "true",
                    "msg": row[g("responseMessage")] if g("responseMessage") is not None and g("responseMessage") < len(row) else "",
                    "fail": row[g("failureMessage")] if g("failureMessage") is not None and g("failureMessage") < len(row) else "",
                    "bytes": to_int(row, g("bytes")),
                    "sent": to_int(row, g("sentBytes")),
                    "latency": to_int(row, g("Latency")),
                    "connect": to_int(row, g("Connect")),
                    "threads": to_int(row, g("allThreads")),
                })
            except (ValueError, IndexError):
                bad += 1
    meta = {"file": path, "unparseable_rows": bad, "rows_total": len(rows),
            "has_thread_counts": "allThreads" in col, "has_connect": "Connect" in col}
    if rows:
        t0 = min(r["ts"] for r in rows)
        t1 = max(r["ts"] for r in rows)
        meta["first_ts"], meta["last_ts"] = t0, t1
        if skip_start or skip_end:
            lo, hi = t0 + skip_start * 1000, t1 - skip_end * 1000
            rows = [r for r in rows if lo <= r["ts"] <= hi]
        meta["rows_analyzed"] = len(rows)
    return rows, meta


def bucket_size(span_sec):
    for size in (1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 1800, 3600):
        if span_sec / size <= 40:
            return size
    return 3600


def analyze(rows, meta, target_rps=None):
    tx_rows = [r for r in rows if r["msg"].startswith(TX_MARKER)]
    req_rows = [r for r in rows if not r["msg"].startswith(TX_MARKER)]
    parent_mode = False
    if not req_rows and tx_rows:
        # Transaction Controllers in "generate parent sample" mode: only parents are recorded.
        req_rows, parent_mode = tx_rows, True

    overall = Bucket()
    by_label = defaultdict(Bucket)
    by_tx = defaultdict(Bucket)
    errors = Counter()
    error_examples = {}
    for r in req_rows:
        overall.add(r)
        by_label[r["label"]].add(r)
        if not r["ok"]:
            cat = classify_error(r["code"], r["msg"], r["fail"])
            detail = (r["fail"] or r["msg"] or "").strip().replace("\n", " ")[:160]
            key = (cat, r["label"], r["code"] or "-")
            errors[key] += 1
            error_examples.setdefault(key, detail)
    if not parent_mode:
        for r in tx_rows:
            by_tx[r["label"]].add(r)

    result = {"meta": meta, "parent_sample_mode": parent_mode}
    if not req_rows:
        result["overall"] = {"samples": 0}
        return result
    span = (overall.last - overall.first) / 1000.0
    result["window"] = {"first_ts_ms": overall.first, "last_ts_ms": overall.last, "duration_sec": round(span, 1)}
    result["overall"] = overall.stats(span)
    # per-label throughput uses the overall window so shares add up
    result["requests"] = {k: v.stats(span) for k, v in sorted(by_label.items())}
    result["transactions"] = {k: v.stats(span) for k, v in sorted(by_tx.items())}

    cat_totals = Counter()
    for (cat, _l, _c), n in errors.items():
        cat_totals[cat] += n
    result["errors_by_category"] = dict(cat_totals.most_common())
    result["errors_top"] = [
        {"category": k[0], "label": k[1], "code": k[2], "count": n, "example": error_examples[k]}
        for k, n in errors.most_common(15)
    ]

    # ---- time series
    size = bucket_size(max(span, 1))
    series = defaultdict(Bucket)
    for r in req_rows:
        series[(r["ts"] - overall.first) // (size * 1000)].add(r)
    ts_out = []
    for idx in sorted(series):
        st = series[idx].stats(size)
        ts_out.append({"t_sec": idx * size, "samples": st["samples"], "rps": st["throughput_rps"], "avg_ms": st["avg_ms"],
                       "p95_ms": st["p95_ms"], "error_pct": st["error_pct"], "threads": st["max_threads"]})
    result["timeseries"] = {"bucket_sec": size, "points": ts_out}

    # ---- degradation: first third vs last third of the analyzed window
    third = span / 3.0
    if span >= 60 and len(req_rows) >= 300:
        a, b = Bucket(), Bucket()
        for r in req_rows:
            off = (r["ts"] - overall.first) / 1000.0
            if off <= third:
                a.add(r)
            elif off >= 2 * third:
                b.add(r)
        sa, sb = a.stats(third), b.stats(third)
        if sa["samples"] >= 50 and sb["samples"] >= 50:
            def change(x, y):
                return round(100.0 * (y - x) / x, 1) if x else None
            deg = {
                "first_third": {k: sa[k] for k in ("samples", "avg_ms", "p95_ms", "error_pct", "throughput_rps", "max_threads")},
                "last_third": {k: sb[k] for k in ("samples", "avg_ms", "p95_ms", "error_pct", "throughput_rps", "max_threads")},
                "p95_change_pct": change(sa["p95_ms"], sb["p95_ms"]),
                "avg_change_pct": change(sa["avg_ms"], sb["avg_ms"]),
                "throughput_change_pct": change(sa["throughput_rps"], sb["throughput_rps"]),
            }
            load_changed = sa["max_threads"] and sb["max_threads"] and \
                abs(sb["max_threads"] - sa["max_threads"]) / max(sa["max_threads"], 1) > 0.1
            deg["load_changed_between_thirds"] = bool(load_changed)
            flags = []
            if deg["p95_change_pct"] is not None and deg["p95_change_pct"] > 20:
                flags.append(f"p95 rose {deg['p95_change_pct']}%")
            if deg["throughput_change_pct"] is not None and deg["throughput_change_pct"] < -10:
                flags.append(f"throughput fell {abs(deg['throughput_change_pct'])}%")
            if sb["error_pct"] - sa["error_pct"] > 1.0:
                flags.append(f"error rate rose from {sa['error_pct']}% to {sb['error_pct']}%")
            deg["flags"] = flags
            result["degradation"] = deg

    # ---- observations (symptoms only; attribution needs server-side evidence)
    obs = []
    o = result["overall"]
    if target_rps:
        achieved = o["throughput_rps"] or 0
        ratio = 100.0 * achieved / target_rps
        result["target_rps"] = {"target": target_rps, "achieved": achieved, "achieved_pct": round(ratio, 1)}
        if ratio < 90:
            obs.append(f"Achieved throughput is {ratio:.0f}% of the {target_rps:g} req/s target. Either the system "
                       "under test could not keep up, or the load generator had too few threads / was saturated. "
                       "Check load-generator CPU and the thread arithmetic before attributing this to the server.")
    if meta.get("has_connect") and o["avg_ms"] and o["avg_connect_ms"] / o["avg_ms"] > 0.3 and o["avg_connect_ms"] > 20:
        obs.append(f"Connection setup averages {o['avg_connect_ms']} ms ({100 * o['avg_connect_ms'] / o['avg_ms']:.0f}% of response "
                   "time): connections are probably not being reused (keep-alive off, TLS handshakes, or an exhausted pool).")
    if o["max_ms"] and o["p99_ms"] and o["max_ms"] > 5 * o["p99_ms"] and o["max_ms"] > 1000:
        obs.append(f"Max ({o['max_ms']} ms) is far above p99 ({o['p99_ms']} ms): isolated stalls (GC pause, lock, cold cache, "
                   "retry) rather than general slowness.")
    if "Load generator resource exhaustion (ports / file descriptors)" in result["errors_by_category"]:
        obs.append("Errors indicate the LOAD GENERATOR ran out of ports or file descriptors; results above that point "
                   "describe the client, not the server.")
    if result.get("degradation", {}).get("flags"):
        d = result["degradation"]
        extra = " (thread count differed between the two periods, so this may simply reflect load)" \
            if d["load_changed_between_thirds"] else " at comparable load"
        obs.append("Degradation over time: " + "; ".join(d["flags"]) + extra + ".")
    if meta.get("unparseable_rows"):
        obs.append(f"{meta['unparseable_rows']} row(s) could not be parsed and were ignored.")
    result["observations"] = obs
    return result


def read_criteria(path):
    crit = {"overall": {}, "labels": defaultdict(dict)}
    valid = {"max_avg_ms", "max_p95_ms", "max_p99_ms", "max_error_pct", "min_throughput_rps"}
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            s = line.strip()
            if not s or s[0] in "#!" or "=" not in s:
                continue
            k, v = (x.strip() for x in s.split("=", 1))
            if not v:
                continue
            try:
                val = float(v)
            except ValueError:
                raise SystemExit(f"ERROR: criteria value is not a number: {s}")
            if k.startswith("label."):
                label, _, metric = k[len("label."):].rpartition(".")
                if metric not in valid or not label:
                    raise SystemExit(f"ERROR: unknown criteria key: {k}")
                crit["labels"][label][metric] = val
            elif k in valid:
                crit["overall"][k] = val
            else:
                raise SystemExit(f"ERROR: unknown criteria key: {k} (valid: {', '.join(sorted(valid))})")
    return crit


def evaluate(result, crit):
    """Adds result['verdict'] and result['criteria_checks']."""
    checks = []
    metric_map = {"max_avg_ms": ("avg_ms", "<="), "max_p95_ms": ("p95_ms", "<="), "max_p99_ms": ("p99_ms", "<="),
                  "max_error_pct": ("error_pct", "<="), "min_throughput_rps": ("throughput_rps", ">=")}

    def run(scope, stats, rules):
        for key, limit in rules.items():
            field, op = metric_map[key]
            actual = stats.get(field)
            if actual is None:
                checks.append({"scope": scope, "criterion": key, "limit": limit, "actual": None, "status": "INCONCLUSIVE"})
                continue
            ok = actual <= limit if op == "<=" else actual >= limit
            checks.append({"scope": scope, "criterion": key, "limit": limit, "actual": actual, "status": "PASS" if ok else "FAIL"})

    overall = result.get("overall", {})
    has_rules = crit and (crit["overall"] or crit["labels"])
    if not has_rules:
        result["verdict"] = "OBSERVATIONAL"
        result["verdict_reason"] = "No approved acceptance criteria were supplied; results are a baseline/observation, not a pass/fail."
        result["criteria_checks"] = []
        return
    if overall.get("samples", 0) == 0:
        result["verdict"] = "INCONCLUSIVE"
        result["verdict_reason"] = "No samples in the analyzed window."
        result["criteria_checks"] = []
        return
    run("overall", overall, crit["overall"])
    for label, rules in crit["labels"].items():
        stats = result["requests"].get(label) or result["transactions"].get(label)
        if stats is None:
            checks.append({"scope": label, "criterion": "(label present)", "limit": None, "actual": None, "status": "INCONCLUSIVE"})
        else:
            run(label, stats, rules)
    result["criteria_checks"] = checks
    statuses = {c["status"] for c in checks}
    if overall["samples"] < MIN_SAMPLES_FOR_VERDICT:
        result["verdict"] = "INCONCLUSIVE"
        result["verdict_reason"] = (f"Only {overall['samples']} samples; at least {MIN_SAMPLES_FOR_VERDICT} are needed for "
                                    "stable p95/p99 estimates.")
    elif "FAIL" in statuses:
        result["verdict"] = "FAIL"
        result["verdict_reason"] = "One or more approved criteria were not met."
    elif "INCONCLUSIVE" in statuses:
        result["verdict"] = "INCONCLUSIVE"
        result["verdict_reason"] = "At least one criterion could not be evaluated."
    else:
        result["verdict"] = "PASS"
        result["verdict_reason"] = "All approved criteria were met."


def compare(cur, base):
    """Comparability check + deltas between two analysis results."""
    out = {"comparable": True, "reasons": []}
    co, bo = cur["overall"], base["overall"]
    if not co.get("samples") or not bo.get("samples"):
        return {"comparable": False, "reasons": ["one of the runs has no samples"]}
    cl, bl = set(cur["requests"]), set(base["requests"])
    if cl != bl:
        out["comparable"] = False
        out["reasons"].append(f"different request sets (only in current: {sorted(cl - bl) or '-'}; only in baseline: {sorted(bl - cl) or '-'})")
    if co["max_threads"] and bo["max_threads"]:
        if abs(co["max_threads"] - bo["max_threads"]) / bo["max_threads"] > 0.10:
            out["comparable"] = False
            out["reasons"].append(f"peak threads differ: {co['max_threads']} vs {bo['max_threads']}")
    if co["throughput_rps"] and bo["throughput_rps"]:
        if abs(co["throughput_rps"] - bo["throughput_rps"]) / bo["throughput_rps"] > 0.15:
            out["reasons"].append(f"throughput differs by more than 15% ({co['throughput_rps']} vs {bo['throughput_rps']} req/s); "
                                  "latency deltas mix load and performance effects")
    cd, bd = cur["window"]["duration_sec"], base["window"]["duration_sec"]
    if bd and abs(cd - bd) / bd > 0.25:
        out["reasons"].append(f"durations differ ({cd}s vs {bd}s)")

    def delta(a, b):
        return round(100.0 * (a - b) / b, 1) if b else None
    fields = ("avg_ms", "p95_ms", "p99_ms", "error_pct", "throughput_rps")
    out["overall"] = {f: {"current": co[f], "baseline": bo[f],
                          "delta_pct": delta(co[f], bo[f]) if f != "error_pct" else None,
                          "delta_abs": round(co[f] - bo[f], 3) if co[f] is not None and bo[f] is not None else None}
                      for f in fields}
    out["requests"] = {}
    for label in sorted(cl & bl):
        c, b = cur["requests"][label], base["requests"][label]
        out["requests"][label] = {"p95_current": c["p95_ms"], "p95_baseline": b["p95_ms"], "p95_delta_pct": delta(c["p95_ms"], b["p95_ms"]),
                                  "error_pct_current": c["error_pct"], "error_pct_baseline": b["error_pct"]}
    return out


def fmt(v, suffix=""):
    if v is None:
        return "n/a"
    if isinstance(v, float):
        return f"{v:,.2f}{suffix}" if abs(v) < 100 else f"{v:,.1f}{suffix}"
    return f"{v:,}{suffix}"


def signed(v):
    return "n/a" if v is None else f"{v:+.1f}%"


def stats_table(title, table):
    lines = [f"### {title}", "",
             "| Label | Samples | Errors | Error % | Avg | Median | p90 | p95 | p99 | Min | Max | Req/s | Avg bytes |",
             "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for label, s in table.items():
        lines.append(f"| {label.replace('|', '/')} | {fmt(s['samples'])} | {fmt(s['errors'])} | {fmt(s['error_pct'])} | {fmt(s['avg_ms'])} | "
                     f"{fmt(s['median_ms'])} | {fmt(s['p90_ms'])} | {fmt(s['p95_ms'])} | {fmt(s['p99_ms'])} | {fmt(s['min_ms'])} | "
                     f"{fmt(s['max_ms'])} | {fmt(s['throughput_rps'])} | {fmt(s['avg_bytes'])} |")
    return lines + [""]


def to_markdown(result, scenario, cmp_result=None):
    o = result["overall"]
    L = [f"# JMeter results analysis - {scenario}", "",
         f"- Source: `{result['meta']['file']}`",
         f"- Rows analyzed: {fmt(result['meta'].get('rows_analyzed', 0))} of {fmt(result['meta']['rows_total'])}"]
    if o.get("samples", 0) == 0:
        L += ["", "**No samples in the analyzed window.** Verdict: " + result["verdict"], ""]
        return "\n".join(L)
    w = result["window"]
    L += [f"- Analyzed window: {w['duration_sec']} s",
          f"- Peak active threads: {fmt(o['max_threads']) if result['meta']['has_thread_counts'] else 'not recorded'}",
          "- Times in milliseconds. Percentiles: nearest-rank on raw samples (JMeter's HTML dashboard uses a different "
          "estimator, so values may differ slightly).",
          "- Overall figures count request samples only; Transaction Controller samples are reported separately."
          if not result["parent_sample_mode"] else
          "- Only Transaction Controller parent samples were recorded (generate-parent-sample mode); figures are per transaction.",
          "", f"## Verdict: {result['verdict']}", "", result["verdict_reason"], ""]
    if result["criteria_checks"]:
        L += ["| Scope | Criterion | Limit | Actual | Status |", "|---|---|---:|---:|---|"]
        for c in result["criteria_checks"]:
            L.append(f"| {c['scope']} | {c['criterion']} | {fmt(c['limit'])} | {fmt(c['actual'])} | {c['status']} |")
        L.append("")
    L += ["## Summary", "",
          "| Scenario | Samples | Throughput | Average | p95 | p99 | Error % | Status |",
          "|---|---:|---:|---:|---:|---:|---:|---|",
          f"| {scenario} | {fmt(o['samples'])} | {fmt(o['throughput_rps'])} req/s | {fmt(o['avg_ms'])} ms | {fmt(o['p95_ms'])} ms | "
          f"{fmt(o['p99_ms'])} ms | {fmt(o['error_pct'])} | {result['verdict']} |", "",
          f"Successful: {fmt(o['samples'] - o['errors'])}, failed: {fmt(o['errors'])}. Median {fmt(o['median_ms'])} ms, p90 {fmt(o['p90_ms'])} ms, "
          f"min {fmt(o['min_ms'])} ms, max {fmt(o['max_ms'])} ms. Average response size {fmt(o['avg_bytes'])} bytes "
          f"({fmt(o['recv_kb_per_sec'])} KB/s received). Average latency (time to first byte) {fmt(o['avg_latency_ms'])} ms, "
          f"average connect {fmt(o['avg_connect_ms'])} ms.", ""]
    if "target_rps" in result:
        t = result["target_rps"]
        L += [f"Target rate {t['target']:g} req/s; achieved {fmt(t['achieved'])} req/s ({t['achieved_pct']}%).", ""]
    L += stats_table("Per request", result["requests"])
    if result["transactions"]:
        L += stats_table("Per transaction (Transaction Controller)", result["transactions"])
    L += ["## Errors", ""]
    if not result["errors_top"]:
        L += ["No failed samples.", ""]
    else:
        L += ["| Category | Count | Share of errors |", "|---|---:|---:|"]
        total = sum(result["errors_by_category"].values())
        for cat, n in result["errors_by_category"].items():
            L.append(f"| {cat} | {fmt(n)} | {100.0 * n / total:.1f}% |")
        L += ["", "| Category | Label | Code | Count | Example message |", "|---|---|---|---:|---|"]
        for e in result["errors_top"]:
            L.append(f"| {e['category']} | {e['label'].replace('|', '/')} | {e['code']} | {fmt(e['count'])} | {e['example'].replace('|', '/')} |")
        L.append("")
    ts = result["timeseries"]
    L += [f"## Over time ({ts['bucket_sec']} s buckets)", "",
          "| t (s) | Threads | Samples | Req/s | Avg | p95 | Error % |", "|---:|---:|---:|---:|---:|---:|---:|"]
    for p in ts["points"]:
        L.append(f"| {p['t_sec']} | {p['threads']} | {fmt(p['samples'])} | {fmt(p['rps'])} | {fmt(p['avg_ms'])} | {fmt(p['p95_ms'])} | {fmt(p['error_pct'])} |")
    L.append("")
    if "degradation" in result:
        d = result["degradation"]
        L += ["### First third vs last third", "",
              "| Period | Samples | Threads | Req/s | Avg | p95 | Error % |", "|---|---:|---:|---:|---:|---:|---:|"]
        for name, key in (("First third", "first_third"), ("Last third", "last_third")):
            s = d[key]
            L.append(f"| {name} | {fmt(s['samples'])} | {s['max_threads']} | {fmt(s['throughput_rps'])} | {fmt(s['avg_ms'])} | {fmt(s['p95_ms'])} | {fmt(s['error_pct'])} |")
        L += ["", f"p95 change {signed(d['p95_change_pct'])}, average change {signed(d['avg_change_pct'])}, "
                  f"throughput change {signed(d['throughput_change_pct'])}.", ""]
    L += ["## Observations (symptoms, not root causes)", ""]
    L += [f"- {x}" for x in result["observations"]] or ["- Nothing notable detected by the automatic checks."]
    L += ["", "Client-side results alone cannot attribute a bottleneck. Correlate with server metrics (CPU, memory, "
              "connection pools, database, GC, logs) before naming a cause.", ""]
    if cmp_result:
        L += ["## Comparison with baseline", ""]
        if not cmp_result["comparable"]:
            L += ["**NOT COMPARABLE - do not draw regression conclusions from these deltas.**", ""]
        L += [f"- {r}" for r in cmp_result["reasons"]]
        if cmp_result["reasons"]:
            L.append("")
        if "overall" in cmp_result:
            L += ["| Metric | Baseline | Current | Change |", "|---|---:|---:|---:|"]
            for f, v in cmp_result["overall"].items():
                change = f"{v['delta_abs']:+.2f} pts" if f == "error_pct" and v["delta_abs"] is not None else signed(v["delta_pct"])
                L.append(f"| {f} | {fmt(v['baseline'])} | {fmt(v['current'])} | {change} |")
            L += ["", "| Request | p95 baseline | p95 current | Change | Error % baseline | Error % current |", "|---|---:|---:|---:|---:|---:|"]
            for label, v in cmp_result["requests"].items():
                L.append(f"| {label.replace('|', '/')} | {fmt(v['p95_baseline'])} | {fmt(v['p95_current'])} | {signed(v['p95_delta_pct'])} | "
                         f"{fmt(v['error_pct_baseline'])} | {fmt(v['error_pct_current'])} |")
            L.append("")
        L += ["A comparison is only meaningful when plan, data, workload, environment and build differ in exactly one "
              "known respect. Confirm that before reporting a regression or improvement.", ""]
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("jtl", help="JMeter CSV results file")
    ap.add_argument("--criteria", help="approved acceptance criteria (.properties)")
    ap.add_argument("--exclude-rampup", type=int, default=0, metavar="SEC", help="ignore the first SEC seconds")
    ap.add_argument("--exclude-tail", type=int, default=0, metavar="SEC", help="ignore the last SEC seconds")
    ap.add_argument("--target-rps", type=float, help="intended request rate, to report achieved vs target")
    ap.add_argument("--compare", metavar="BASELINE.jtl", help="baseline run to compare against")
    ap.add_argument("--scenario", default=None, help="scenario name for headings (default: file name)")
    ap.add_argument("--md", metavar="FILE", help="write the Markdown analysis to FILE instead of stdout")
    ap.add_argument("--json", metavar="FILE", help="also write the full analysis as JSON")
    a = ap.parse_args()

    for f in (a.jtl, a.criteria, a.compare):
        if f and not os.path.isfile(f):
            print(f"ERROR: file not found: {f}", file=sys.stderr)
            return 2
    for f in (a.md, a.json):
        if f and os.path.exists(f):
            print(f"ERROR: refusing to overwrite existing file: {f}", file=sys.stderr)
            return 2

    rows, meta = load(a.jtl, a.exclude_rampup, a.exclude_tail)
    result = analyze(rows, meta, a.target_rps)
    crit = read_criteria(a.criteria) if a.criteria else None
    evaluate(result, crit)
    cmp_result = None
    if a.compare:
        brow, bmeta = load(a.compare, a.exclude_rampup, a.exclude_tail)
        base = analyze(brow, bmeta)
        cmp_result = compare(result, base)
        result["comparison"] = cmp_result

    scenario = a.scenario or os.path.basename(os.path.dirname(os.path.abspath(a.jtl))) or os.path.basename(a.jtl)
    md = to_markdown(result, scenario, cmp_result)
    if a.md:
        with open(a.md, "w", encoding="utf-8") as fh:
            fh.write(md + "\n")
        print(f"analysis written to {a.md}  (verdict: {result['verdict']})")
    else:
        print(md)
    if a.json:
        with open(a.json, "w", encoding="utf-8") as fh:
            json.dump(result, fh, indent=2)
    return {"PASS": 0, "OBSERVATIONAL": 0, "FAIL": 1, "INCONCLUSIVE": 3}[result["verdict"]]


if __name__ == "__main__":
    sys.exit(main())
