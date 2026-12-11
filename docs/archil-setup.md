# Archil setup (5 minutes)

The agent needs exactly one Archil disk and one API key.

## 1. Create the disk

```bash
pip install archil
python - <<'PY'
import archil  # needs ARCHIL_API_KEY + ARCHIL_REGION from step 2
disk = archil.create_disk(name="nightshift-memory")
print("disk:", disk.disk.id)
PY
```

Or click **Disks → Create** in [the console](https://console.archil.com) and
name it `nightshift-memory`. Note the disk ID (`dsk-…`) if you want to pin it
via `ARCHIL_DISK_ID`; by default the orchestrator looks the disk up by name.

## 2. Create an API key

In the console, go to **API keys → Create API key**, choose the region closest
to you (`aws-us-east-1` / `aws-us-west-2` / `aws-eu-west-1`), and store it
safely — the value is shown once.

```bash
export ARCHIL_API_KEY=key-...
export ARCHIL_REGION=aws-us-east-1
```

For the scheduled workflow, add it as the `ARCHIL_API_KEY` secret in
**Settings → Secrets and variables → Actions**.

## 3. Verify

```bash
python - <<'PY'
import archil
dsk = archil.get_disk("<your dsk-…>")
print(dsk.exec("echo hi > /mnt/archil/hello.txt && cat /mnt/archil/hello.txt").stdout)
PY
```

`hi` means the disk mounts at `/mnt/archil` inside the exec microVM and you
are ready for the night shift.

## Pricing notes (Developer plan, 2026-12)

Each nightly run is one serverless exec of a few seconds. The disk is
Archil-managed storage. Both fall comfortably inside the Developer plan's
included usage; there is no per-run fixed cost.
