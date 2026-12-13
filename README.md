# Agent Night Shift 🌙

An AI agent that works the night shift so you don't have to: every night it scans
public developer/startup feeds for **hackathons, credit programs, grants, and
startup competitions**, remembers everything it has ever seen, and leaves a
ranked morning report for the team.

Built for the [Archil Holiday Hackathon](https://archil.com) — and, more
importantly, built the way we actually run it: this is the nightly pipeline
behind our support-program hunting, not a demo toy.

## Demo

A 60-second cut of one night: the agent scans the feeds, dedupes what it finds
against its own memory, and leaves the morning report on the disk.

[![AGENT NIGHT SHIFT](thumbnail-1280x720.jpg)](https://youtu.be/GEudw5dqAbI)

- **60s demo** — [YouTube (unlisted)](https://youtu.be/GEudw5dqAbI); source file `reel-colab/out-60.mp4` is kept out of git
- **15s shortcut** — [YouTube (unlisted)](https://youtu.be/OyGiH6fkTbI); source file `reel-colab/out-15.mp4` is kept out of git
- **Local player** — open `reel-player.html` in a browser: the reel with
  chapter markers, plus the night's summary and morning report alongside
- **Thumbnail** — `thumbnail-1280x720.jpg`
- [x] YouTube link — https://youtu.be/GEudw5dqAbI

## Why Archil is the whole point

The agent has **no server of its own**:

| Piece | Where it lives | What it gives the agent |
|---|---|---|
| Long-term memory | **Archil disk** (`nightshift-memory`) | append-only ledgers — every item ever seen, every report ever written |
| The agent's own code | **the same Archil disk** | the orchestrator self-syncs `nightshift.py` onto the disk each night |
| The nightly run | **Archil serverless exec** | each scan runs in a fresh microVM (≤5 min, network enabled) mounted on the disk |
| The alarm clock | **GitHub Actions cron** | wakes the agent at 23:00 KST; the morning report is committed back to this repo |

The key mechanic: every run is a **brand-new machine** — nothing installed,
nothing cached — yet it remembers months of history, because the memory is the
disk, not the VM. A file written by last night's microVM is read by tonight's.
That's the "night shift" story in one sentence.

## What a night looks like

```text
23:00 KST   GitHub Actions cron fires
            └─ python run_nightshift.py            (orchestrator, ~4 s)
               ├─ sync nightshift.py → Archil disk
               ├─ disk.exec("python3 nightshift.py")  ← fresh microVM on the disk
               │    scan 7 public feeds → keyword filter → dedupe vs ledger
               │    → deadline mining → score → write reports/<date>.md
               └─ download the report, commit reports/nightshift-<date>.md
07:00 KST   the team reads the morning report over coffee
```

Example stdout from the demo workflow run (manually triggered with
`workflow_dispatch`; the same workflow is scheduled for 23:00 KST):

```text
nightshift 2026-12-13 01:05 UTC — scanning 7 sources
  · dev.to/hackathon: 12 items scanned
  · dev.to/startups: 12 items scanned
  · aws-startups-blog: 400 items scanned
  · github-blog: 10 items scanned
  · google-dev-blog: 20 items scanned
  · techcrunch: 20 items scanned
  · hacker-news-front: 8 items scanned
= 6 keyword hits, 1 NEW (deduped against 8 remembered)
report → /mnt/archil/reports/2026-12-13.md
nightshift done — memory persists on the Archil disk.
```

`1 NEW` against `8 remembered` is the proof the memory is real: the fresh
microVM remembered eight earlier items and still found one new one. The memory
ledger in the committed reports grows 4 → 8 → 9 items across 2026-12-11 to
2026-12-13.

## Repo layout

```text
nightshift.py                  the agent itself — Python stdlib ONLY, because
                               every run starts in a fresh microVM; it lives on
                               the Archil disk and is self-synced each night
run_nightshift.py              orchestrator: find disk → sync code → exec →
                               pull report (same file Actions runs)
.github/workflows/nightshift.yml   the alarm clock (cron 23:00 KST + manual)
reports/nightshift-<date>.md   morning reports, committed by the agent
docs/archil-setup.md           how to create the API key + disk (5 minutes)
```

## Run it yourself

You need an Archil account ([console.archil.com](https://console.archil.com)) —
the free plan is enough for one nightly disk.

```bash
# 1. create an API key in the console (region aws-us-east-1), then:
export ARCHIL_API_KEY=key-...
export ARCHIL_REGION=aws-us-east-1

# 2. run one night right now
pip install archil
python run_nightshift.py

# 3. read what it found
cat morning-report.md
```

Run it twice — the second run will report `0 NEW ... deduped against N
remembered` in a fresh microVM. That's the disk doing the remembering.

To schedule it nightly, fork the repo, add the `ARCHIL_API_KEY` secret, and the
included GitHub Actions workflow takes over the alarm clock.

## Design notes

- **Stdlib only.** The microVM is fresh every run; depending on pip would mean
  re-installing every night. `urllib` + `xml.etree` are plenty for feeds.
- **Append-only memory.** `memory/seen.jsonl` and `memory/items.jsonl` are
  never rewritten — the agent's history is auditable and crash-safe.
- **Honest deadline mining.** Headlines like "apply by Dec 15" are regex-mined
  for deadline hints and reported as *hints*, not facts; the link is always
  there for a human to verify.
- **Failure-tolerant sources.** One dead feed prints a warning and the night
  continues with the rest.
- **No secrets in the repo.** The only credential is the `ARCHIL_API_KEY`
  secret in GitHub Actions; the pipeline reads public feeds only.

## Nice-list checklist (Archil Holiday Hackathon)

- [x] Archil platform real use: disk (persistent memory) + serverless exec
      (the nightly scan) — see "Why Archil is the whole point" above
- [x] Public repo with README on what it does and how to run it
- [x] Unattended, real usage: the same pipeline style we use for our daily
      support-program hunting
- [x] Demo video — [60-second cut](https://youtu.be/GEudw5dqAbI)
- [x] X post — [entry post](https://x.com/inflo7777/status/2131954904705143118)
