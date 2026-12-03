#!/usr/bin/env python3
"""Stop-condition watchdog for a running JMeter CLI test.

Tails the CSV JTL while JMeter runs. When the error rate or p95 of the most
recent window breaches the agreed limit for N consecutive checks, it writes a
flag file with the reason and asks JMeter to stop (graceful "Shutdown" first,
then "StopTestNow", then SIGTERM).

Started by run-jmeter.sh; not normally invoked by hand. Standard library only.
JMeter buffers JTL writes, so detection lags reality by a few seconds.
"""
import argparse
import csv
import io
import math
import os
import signal
import socket
import sys
import time


def alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def send(port, message):
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.sendto(message.encode("ascii"), ("127.0.0.1", port))
    except OSError as exc:
        print(f"[watchdog] could not send {message}: {exc}", file=sys.stderr)


def stop_jmeter(pid, port):
    send(port, "Shutdown")
    for _ in range(30):
        if not alive(pid):
            return
        time.sleep(1)
    send(port, "StopTestNow")
    for _ in range(15):
        if not alive(pid):
            return
        time.sleep(1)
    try:
        os.kill(pid, signal.SIGTERM)
    except OSError:
        pass


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--jtl", required=True)
    ap.add_argument("--pid", type=int, required=True)
    ap.add_argument("--port", type=int, default=4445)
    ap.add_argument("--flag-file", required=True)
    ap.add_argument("--error-pct", type=float)
    ap.add_argument("--p95-ms", type=float)
    ap.add_argument("--window", type=int, default=30, help="evaluation window in seconds")
    ap.add_argument("--consecutive", type=int, default=2, help="breaching checks required before stopping")
    ap.add_argument("--min-samples", type=int, default=20, help="ignore windows with fewer samples")
    ap.add_argument("--interval", type=float, default=5.0, help="seconds between checks")
    a = ap.parse_args()
    if a.error_pct is None and a.p95_ms is None:
        return 0

    window = []            # (timestamp_ms, elapsed_ms, ok)
    header = None
    pos = 0
    pending = ""
    breaches = 0

    while alive(a.pid):
        time.sleep(a.interval)
        try:
            with open(a.jtl, "r", encoding="utf-8", errors="replace", newline="") as fh:
                fh.seek(pos)
                chunk = fh.read()
                pos = fh.tell()
        except FileNotFoundError:
            continue
        data = pending + chunk
        cut = data.rfind("\n")
        if cut < 0:
            pending = data
            continue
        pending = data[cut + 1:]
        for row in csv.reader(io.StringIO(data[:cut + 1])):
            if header is None:
                header = {name: i for i, name in enumerate(row)}
                if not {"timeStamp", "elapsed", "success"} <= set(header):
                    print("[watchdog] JTL has no timeStamp/elapsed/success columns; watchdog disabled", file=sys.stderr)
                    return 0
                continue
            msg_i = header.get("responseMessage")
            if msg_i is not None and msg_i < len(row) and row[msg_i].startswith("Number of samples in transaction"):
                continue   # Transaction Controller rows would double-count their children
            try:
                window.append((int(row[header["timeStamp"]]), int(row[header["elapsed"]]),
                               row[header["success"]].strip().lower() == "true"))
            except (ValueError, IndexError):
                continue   # partial or multi-line row; skip
        if not window:
            continue
        newest = max(w[0] for w in window)
        window = [w for w in window if w[0] >= newest - a.window * 1000]
        n = len(window)
        if n < a.min_samples:
            breaches = 0
            continue
        err_pct = 100.0 * sum(1 for w in window if not w[2]) / n
        lat = sorted(w[1] for w in window)
        p95 = lat[max(0, math.ceil(0.95 * n) - 1)]
        reasons = []
        if a.error_pct is not None and err_pct > a.error_pct:
            reasons.append(f"error rate {err_pct:.1f}% > {a.error_pct:g}%")
        if a.p95_ms is not None and p95 > a.p95_ms:
            reasons.append(f"p95 {p95} ms > {a.p95_ms:g} ms")
        if not reasons:
            breaches = 0
            continue
        breaches += 1
        print(f"[watchdog] breach {breaches}/{a.consecutive}: {'; '.join(reasons)} "
              f"(last {a.window}s, {n} samples)", file=sys.stderr)
        if breaches >= a.consecutive:
            reason = (f"{'; '.join(reasons)} over the last {a.window}s ({n} samples), "
                      f"{breaches} consecutive checks, at {time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}")
            with open(a.flag_file, "w", encoding="utf-8") as fh:
                fh.write(reason + "\n")
            print(f"[watchdog] STOP CONDITION MET - stopping JMeter: {reason}", file=sys.stderr)
            stop_jmeter(a.pid, a.port)
            return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
