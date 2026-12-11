#!/usr/bin/env python3
"""
Agent Night Shift — unattended nightly scan for startup/student support programs,
hackathons, and credit programs. Runs entirely inside an Archil serverless exec
(a fresh microVM) against the persistent Archil disk as long-term memory.

Design rules:
  * Python stdlib only — every run starts in a fresh microVM, so nothing is
    installed on "the machine". The script itself lives on the disk.
  * Long-term memory = append-only ledgers on the Archil disk
    (memory/seen.jsonl, memory/items.jsonl). A fresh microVM 2 seconds later
    still sees everything written by previous nights.
  * Output = a dated morning report on the disk (reports/YYYY-MM-DD.md)
    plus a stdout summary the orchestrator captures.

Usage:
  python3 nightshift.py            # full nightly run
  python3 nightshift.py --dry      # fetch+report, do not touch ledgers
  python3 nightshift.py --status   # show memory stats only
"""
from __future__ import annotations

import hashlib
import html
import json
import os
import re
import sys
import time
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

DISK_ROOT = "/mnt/archil"  # Archil disk mount inside a serverless exec
HERE = os.path.dirname(os.path.abspath(__file__)) or DISK_ROOT
MEMORY_DIR = os.path.join(DISK_ROOT, "memory")
REPORTS_DIR = os.path.join(DISK_ROOT, "reports")

# Public feeds only — no API keys, so the same file is safe in a public repo.
SOURCES = [
    ("dev.to/hackathon", "https://dev.to/feed/tag/hackathon"),
    ("dev.to/startups", "https://dev.to/feed/tag/startups"),
    ("aws-startups-blog", "https://aws.amazon.com/blogs/startups/feed/"),
    ("github-blog", "https://github.blog/feed/"),
    ("google-dev-blog", "https://developers.googleblog.com/feed/"),
    ("techcrunch", "https://techcrunch.com/feed/"),
    ("hacker-news-front", "https://hnrss.org/frontpage?points=150"),
]

# A hit on any of these keywords makes an item a candidate.
KEYWORDS = [
    "hackathon", "credit", "credits", "grant", "grants", "startup program",
    "accelerator", "incubator", "prize", "award", "funding", "developer program",
    "free tier", "promo code", "launch program", "student program",
    "scholarship", "fellowship", "competition", "challenge", "bounty",
]

# Items older than this many days are skipped (feeds like the AWS startups
# blog ship their whole archive). Keep the morning report fresh.
LOOKBACK_DAYS = 14
# Cap on entries in the morning report (top-scored first).
REPORT_MAX = 12

MONTHS = {m.lower(): i + 1 for i, m in enumerate(
    ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"])}
MONTHS.update({m.lower(): i + 1 for i, m in enumerate(
    ["January", "February", "March", "April", "June", "July", "August",
     "September", "October", "November", "December"])})
MONTHS["sept"] = 9

UA = "Mozilla/5.0 (compatible; nightshift/0.1; +https://github.com/insightflo)"


# ---------------------------------------------------------------- feed parsing
def fetch(url: str, timeout: int = 20) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def parse_feed(raw: bytes):
    """Yield (guid, title, link, published) from RSS 2.0 or Atom."""
    try:
        root = ET.fromstring(raw)
    except ET.ParseError:
        return
    if root.tag.endswith("feed"):  # Atom
        ns = "{http://www.w3.org/2005/Atom}"
        for e in root.findall(f"{ns}entry"):
            yield (
                (e.findtext(f"{ns}id") or "").strip(),
                html.unescape(e.findtext(f"{ns}title") or "").strip(),
                (e.findtext(f"{ns}link") or "").strip(),
                e.findtext(f"{ns}updated") or e.findtext(f"{ns}published") or "",
            )
    else:  # RSS 2.0
        for item in root.iter("item"):
            yield (
                (item.findtext("guid") or item.findtext("link") or "").strip(),
                html.unescape(item.findtext("title") or "").strip(),
                (item.findtext("link") or "").strip(),
                item.findtext("pubDate") or "",
            )


def parse_published(s: str) -> datetime | None:
    s = s.strip()
    if not s:
        return None
    try:  # RFC 822 (RSS pubDate)
        return parsedate_to_datetime(s)
    except Exception:
        pass
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})T", s)  # ISO 8601 (Atom)
    if m:
        try:
            return datetime(int(m[1]), int(m[2]), int(m[3]), tzinfo=timezone.utc)
        except ValueError:
            return None
    return None


# ------------------------------------------------------------ deadline mining
def mine_deadline(title: str) -> str | None:
    """Best-effort deadline hint from a headline like 'X hackathon — apply by Dec 15'."""
    t = title.lower()
    if not re.search(r"deadline|by |closes?|apply|마감|due|submi", t):
        return None
    for m in re.finditer(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec"
                         r"|january|february|march|april|june|july|august|september"
                         r"|october|november|december)\.?\s+(\d{1,2})(?:st|nd|rd|th)?"
                         r"(?:,?\s*(\d{4}))?", t):
        mon = MONTHS.get(m[1].rstrip("."))
        day = int(m[2])
        year = int(m[3]) if m[3] else None
        if mon and 1 <= day <= 31:
            return f"{mon:02d}-{day:02d}" + (f"-{year}" if year else "")
    for m in re.finditer(r"\b(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?\b", t):
        mon, day = int(m[1]), int(m[2])
        if 1 <= mon <= 12 and 1 <= day <= 31:
            return f"{mon:02d}-{day:02d}" + (f"-{m[3]}" if m[3] else "")
    return None


# ------------------------------------------------------------------- ledgers
def item_key(link: str, title: str) -> str:
    return hashlib.sha256((link or title).encode()).hexdigest()[:16]


def load_seen() -> set[str]:
    path = os.path.join(MEMORY_DIR, "seen.jsonl")
    keys = set()
    if os.path.exists(path):
        with open(path) as f:
            for line in f:
                try:
                    keys.add(json.loads(line)["k"])
                except Exception:
                    pass
    return keys


def append(path: str, obj: dict) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a") as f:
        f.write(json.dumps(obj, ensure_ascii=False) + "\n")


# ------------------------------------------------------------------- pipeline
def scan() -> list[dict]:
    candidates = []
    for source, url in SOURCES:
        try:
            raw = fetch(url)
        except Exception as e:
            print(f"  ! {source}: {type(e).__name__} {e}", file=sys.stderr)
            continue
        n_items = 0
        for guid, title, link, published in parse_feed(raw):
            if not title:
                continue
            n_items += 1
            pub_dt = parse_published(published)
            if pub_dt is not None:
                age_days = (datetime.now(timezone.utc) - pub_dt).total_seconds() / 86400
                if age_days > LOOKBACK_DAYS:
                    continue
            text = title.lower()
            hits = [k for k in KEYWORDS if k in text]
            if not hits:
                continue
            candidates.append({
                "k": item_key(link, title),
                "source": source,
                "title": title,
                "link": link,
                "published": pub_dt.strftime("%Y-%m-%d") if pub_dt else "",
                "keywords": hits,
                "deadline": mine_deadline(title),
            })
        print(f"  · {source}: {n_items} items scanned")
    return candidates


def score(c: dict) -> int:
    s = 10 * len(c["keywords"])
    if any(k in ("hackathon", "grant", "credits", "credit") for k in c["keywords"]):
        s += 15
    if c["deadline"]:
        s += 5
    return s


def build_report(new: list[dict], run_dt: datetime, total_seen: int) -> str:
    lines = [
        f"# Night Shift Report — {run_dt:%Y-%m-%d}",
        "",
        f"Ran at {run_dt:%Y-%m-%d %H:%M} UTC inside a fresh Archil microVM.",
        f"Memory: **{total_seen} items seen** across previous nights"
        f" ({len(new)} new tonight).",
        "",
    ]
    if not new:
        lines += ["No new support programs / hackathons matched tonight.",
                  "The agent will scan again tomorrow night.", ""]
    for i, c in enumerate(new[:REPORT_MAX], 1):
        dl = f" · deadline hint: `{c['deadline']}`" if c["deadline"] else ""
        lines += [
            f"## {i}. {c['title']}",
            f"- source: {c['source']} · published: {c['published'] or '?'}{dl}",
            f"- matched: {', '.join(c['keywords'])}",
            f"- link: {c['link']}",
            "",
        ]
    return "\n".join(lines)


def main() -> int:
    dry = "--dry" in sys.argv
    status_only = "--status" in sys.argv
    run_dt = datetime.now(timezone.utc)
    seen = load_seen()
    if status_only:
        n_new = sum(1 for _ in ())
        print(f"memory: {len(seen)} items seen so far")
        return 0
    print(f"nightshift {run_dt:%Y-%m-%d %H:%M} UTC — scanning {len(SOURCES)} sources")
    candidates = scan()
    new = [c for c in candidates if c["k"] not in seen]
    new.sort(key=score, reverse=True)
    print(f"= {len(candidates)} keyword hits, {len(new)} NEW (deduped against "
          f"{len(seen)} remembered)")
    report = build_report(new, run_dt, len(seen) + len(new))
    os.makedirs(REPORTS_DIR, exist_ok=True)
    rpath = os.path.join(REPORTS_DIR, f"{run_dt:%Y-%m-%d}.md")
    with open(rpath, "w") as f:
        f.write(report)
    print(f"report → {rpath}")
    if not dry:
        for c in new:
            append(os.path.join(MEMORY_DIR, "seen.jsonl"),
                   {"k": c["k"], "t": run_dt.isoformat()})
            append(os.path.join(MEMORY_DIR, "items.jsonl"),
                   {**c, "first_seen": run_dt.date().isoformat()})
    else:
        print("(dry run — ledgers untouched)")
    print("nightshift done — memory persists on the Archil disk.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
