#!/usr/bin/env python3
"""Feed clock for the Helio Desk price feed.

GitHub's own scheduler has been starting daily-prices hours late, so this keeps
time instead: each hop waits until the next target time, dispatches daily-prices
on main, and the workflow then starts the next hop. Stdlib only, no secrets: it
uses the run's own GITHUB_TOKEN.

Targets (America/Toronto, weekdays): 8:08 AM, 3:08 PM, 4:23 PM.
"""
import datetime as dt
import os
import subprocess
import sys
import time
from zoneinfo import ZoneInfo

TZ = ZoneInfo("America/Toronto")
TARGETS = [(8, 8), (15, 8), (16, 23)]
GRACE = 30 * 60            # still fire a target up to 30 min late
MAX_SLEEP = 330 * 60       # stay under the 6 h job limit
TIMER_HOP = 20 * 60        # a hop that started this long after dispatch had an environment wait timer
TIMER_WINDOW = 40 * 60     # with a wait timer on, only sleep when a target is this close


def target_times(now):
    d0 = dt.datetime.fromtimestamp(now, TZ).date()
    out = []
    for k in range(-1, 6):
        d = d0 + dt.timedelta(days=k)
        if d.weekday() >= 5:
            continue
        for h, m in TARGETS:
            out.append(int(dt.datetime(d.year, d.month, d.day, h, m, tzinfo=TZ).timestamp()))
    return sorted(out)


def fmt(t):
    return dt.datetime.fromtimestamp(t, TZ).strftime("%a %b %d %H:%M %Z")


def main():
    now = time.time()
    last = int(os.environ.get("LAST_TARGET") or 0)
    queued = int(os.environ.get("QUEUED_AT") or 0)
    timer_on = queued > 0 and now - queued >= TIMER_HOP
    due = [t for t in target_times(now) if t > last and t >= now - GRACE]
    target = due[0]
    print(f"now {fmt(now)}, next target {fmt(target)}, last fired {fmt(last) if last else 'none'}, wait timer {'on' if timer_on else 'off'}")
    if target > now:
        wait = target - now
        if timer_on and wait > TIMER_WINDOW:
            print("target not close yet; next hop")
            return emit(last)
        nap = min(wait, MAX_SLEEP)
        print(f"sleeping {nap/60:.1f} min")
        time.sleep(nap)
        if time.time() < target - 5:
            print("hop limit reached before the target; next hop")
            return emit(last)
    repo = os.environ["REPO"]
    r = subprocess.run(["gh", "api", "-X", "POST",
                        f"repos/{repo}/actions/workflows/daily-prices.yml/dispatches",
                        "-f", "ref=main"], capture_output=True, text=True)
    if r.returncode != 0:
        print("dispatch failed:", r.stderr.strip())
        emit(last)
        sys.exit(1)
    print(f"dispatched daily-prices on main for {fmt(target)}")
    emit(target)


def emit(last):
    with open(os.environ["GITHUB_OUTPUT"], "a") as f:
        f.write(f"last_target={last}\n")


if __name__ == "__main__":
    main()
