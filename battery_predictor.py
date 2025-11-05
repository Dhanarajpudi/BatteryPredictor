#!/usr/bin/env python3
"""
battery_predictor.py
Simple macOS battery predictor.
Writes logs to logs/battery_log.txt and prints a short summary.
"""

import subprocess
import time
from datetime import datetime
from pathlib import Path

LOG_PATH = Path(__file__).parent / "logs" / "battery_log.txt"
SAMPLE_WINDOW = 3  # how many recent samples to use to compute discharge rate

def read_pmset():
    """Call `pmset -g batt` and return its output as string."""
    try:
        out = subprocess.check_output(["pmset", "-g", "batt"], text=True)
        return out
    except Exception as e:
        return ""

def parse_pmset(output):
    """
    Parse pmset output example:
    Now drawing from 'Battery Power'
    -InternalBattery-0 (id=1234567)    68%; discharging; 2:45 remaining present: true

    Returns: dict with keys: percent(int), state(str), system_estimate(str or None)
    """
    percent = None
    state = None
    estimate = None
    for line in output.splitlines():
        if "%" in line and ("Battery" in line or "InternalBattery" in line):
            # split by semicolon and spaces
            parts = line.split()
            # find token with '%' sign
            for token in parts:
                if token.endswith("%;") or token.endswith("%"):
                    # remove trailing ; if present, then remove %
                    p = token.rstrip(";").rstrip("%")
                    try:
                        percent = int(p)
                    except:
                        percent = None
                if token.lower().startswith("discharging") or token.lower().startswith("charging") or token.lower().startswith("charged"):
                    # exact state might be 'discharging;' etc
                    state = token.rstrip(";")
            # find "remaining" part, fallback join after ';'
            if "remaining" in line:
                # try to pick xx:yy remaining
                parts2 = line.split("remaining")
                if len(parts2) >= 1:
                    # attempt to extract time like '2:45'
                    import re
                    m = re.search(r"(\d+:\d+)", line)
                    if m:
                        estimate = m.group(1)
    return {"percent": percent, "state": state, "estimate": estimate}

def append_log(entry):
    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(LOG_PATH, "a") as f:
        f.write(entry + "\n")

def minutes_from_time_str(tstr):
    """Convert 'H:MM' string to minutes (int). If None or invalid, return None."""
    if not tstr:
        return None
    try:
        parts = tstr.split(":")
        h = int(parts[0])
        m = int(parts[1])
        return h * 60 + m
    except:
        return None

def estimate_remaining(samples):
    """
    Samples: list of tuples (timestamp_seconds, percent)
    We compute rate = percent drop per minute using last SAMPLE_WINDOW samples.
    If rate <= 0 (charging or stable) return None.
    Return estimated minutes remaining = current_percent / rate_per_minute
    """
    if len(samples) < 2:
        return None
    # use last SAMPLE_WINDOW samples if available
    s = samples[-SAMPLE_WINDOW:]
    # compute linear rate: (p_old - p_new) / minutes_elapsed
    oldest_t, oldest_p = s[0]
    newest_t, newest_p = s[-1]
    delta_p = oldest_p - newest_p
    delta_min = (newest_t - oldest_t) / 60.0
    if delta_min <= 0:
        return None
    rate_per_min = delta_p / delta_min  # percent per minute
    if rate_per_min <= 0:
        return None
    est_minutes = newest_p / rate_per_min
    return int(est_minutes)

def main():
    # load recent samples from log (to get historical samples across runs)
    samples = []
    if LOG_PATH.exists():
        # each log line format: ISO_TIMESTAMP | percent | state
        with open(LOG_PATH, "r") as f:
            for line in f:
                parts = line.strip().split("|")
                if len(parts) >= 3:
                    ts = parts[0].strip()
                    try:
                        dt = datetime.fromisoformat(ts)
                        pct = int(parts[1].strip().rstrip("%"))
                        samples.append((dt.timestamp(), pct))
                    except:
                        pass

    # read current battery status
    out = read_pmset()
    parsed = parse_pmset(out)
    pct = parsed.get("percent")
    state = parsed.get("state") or "unknown"
    system_est = parsed.get("estimate")

    now = datetime.now()
    now_iso = now.isoformat(timespec="seconds")

    if pct is None:
        print("Could not read battery percentage. Make sure pmset works on your mac.")
        return

    # add current sample
    samples.append((now.timestamp(), pct))

    # keep only recent 50 samples max to limit memory
    if len(samples) > 50:
        samples = samples[-50:]

    est_minutes = estimate_remaining(samples)

    # format estimated time
    if est_minutes is None:
        est_str = "N/A"
    else:
        h = est_minutes // 60
        m = est_minutes % 60
        est_str = f"{h}h {m}m"

    # write to log: ISO_TIMESTAMP | percent% | state | est_str | system_estimate
    log_line = f"{now_iso} | {pct}% | {state} | est={est_str} | sys_est={system_est or 'N/A'}"
    append_log(log_line)

    # print summary to terminal
    print(f"Time: {now_iso}")
    print(f"Battery: {pct}%  State: {state}")
    print(f"Predicted remaining (based on history): {est_str}")
    if system_est:
        print(f"System estimate reported by macOS: {system_est}")

if __name__ == "__main__":
    main()

