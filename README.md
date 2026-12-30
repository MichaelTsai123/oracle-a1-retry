# Oracle A1 Capacity Retry

Retries launching Oracle Cloud Always Free instances in Osaka
(`ap-osaka-1`) via GitHub Actions until capacity is available.

## What it grabs

- **VM.Standard.A1.Flex** — 2 OCPU / 12 GB first, falls back to
  1 OCPU / 6 GB. Ubuntu 24.04 Minimal (aarch64), 50 GB boot volume,
  public IP.
- **VM.Standard.E2.1.Micro** x2 — Ubuntu 24.04 Minimal (x86),
  50 GB boot volume each, public IP.

All within the Always Free allowance (200 GB total block storage).
No paid resources, no account upgrade.

## How it works

- `try_launch.py` — one attempt: checks what already exists, then
  tries to launch whatever is missing. Credentials come only from
  environment variables. Logs never print OCIDs or account info.
- `.github/workflows/oracle-a1-retry.yml` — starts every 5 minutes,
  retries every 30 seconds for about 4.5 minutes per run.
  Opens a GitHub Issue when a Micro is grabbed, and when the A1
  instance exists (then disables itself).

## Setup

1. In the Oracle console, create an API key:
   avatar → My profile → API keys → Add API key →
   Generate API key pair → download the private key → Add.
   The config preview shows `user=`, `tenancy=`, `fingerprint=`.
2. In this repo, go to Settings → Secrets and variables → Actions
   and add four secrets:
   - `OCI_USER_OCID` — value after `user=`
   - `OCI_TENANCY_OCID` — value after `tenancy=`
   - `OCI_FINGERPRINT` — value after `fingerprint=`
   - `OCI_PRIVATE_KEY` — full contents of the downloaded private key
3. Edit `SSH_PUBLIC_KEY` in `try_launch.py` to your own public key.
4. Actions tab → Run workflow once to test. A green check means it
   works; no capacity is a normal result and it keeps retrying.

## Notes

- Public repo = unlimited free Actions minutes. Secrets stay hidden.
- GitHub scheduled runs can be delayed a few minutes; that is normal.
- To stop: disable the workflow in the Actions tab, and delete the
  API key in the Oracle console.
