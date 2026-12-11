#!/usr/bin/env python3
"""
Orchestrator for the Agent Night Shift.

Call this from anywhere (laptop, GitHub Actions, cron). It:
  1. finds the Archil disk (by ARCHIL_DISK_ID or by name),
  2. self-syncs nightshift.py onto the disk — the disk holds both the agent's
     memory AND its own code, so updating the repo updates the agent,
  3. runs the night scan inside a fresh Archil microVM (serverless exec),
  4. downloads today's morning report to ./morning-report.md.

Environment:
  ARCHIL_API_KEY   required — create one in the Archil console (API keys page)
  ARCHIL_REGION    default aws-us-east-1
  ARCHIL_DISK_ID   optional — defaults to looking up DISK_NAME below
  NIGHTSHIFT_DISK_NAME  default nightshift-memory
"""
from __future__ import annotations

import os
import sys
from datetime import datetime, timezone

import archil

DISK_NAME = os.environ.get("NIGHTSHIFT_DISK_NAME", "nightshift-memory")
HERE = os.path.dirname(os.path.abspath(__file__))


def find_disk():
    disk_id = os.environ.get("ARCHIL_DISK_ID")
    if disk_id:
        return archil.get_disk(disk_id)
    for d in archil.list_disks():
        if getattr(d, "name", "") == DISK_NAME:
            return archil.get_disk(d.id)
    created = archil.create_disk(name=DISK_NAME)
    return archil.get_disk(created.disk.id)


def main() -> int:
    dsk = find_disk()
    print(f"disk: {dsk.id} ({DISK_NAME})")

    # 1. self-sync the agent's own code onto its disk
    with open(os.path.join(HERE, "nightshift.py"), "rb") as f:
        dsk.put_object("nightshift.py", f.read())
    print("synced nightshift.py → disk")

    # 2. run the scan in a fresh microVM next to the data
    res = dsk.exec("cd /mnt/archil && python3 nightshift.py")
    sys.stdout.write(res.stdout or "")
    sys.stderr.write(res.stderr or "")
    if res.exit_code != 0:
        print(f"nightshift exited {res.exit_code}", file=sys.stderr)
        return res.exit_code

    # 3. pull today's morning report
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    report = dsk.get_object(f"reports/{today}.md")
    with open("morning-report.md", "wb") as f:
        f.write(report)
    print(f"morning report → morning-report.md ({today})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
