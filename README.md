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

---

# Oracle A1 搶容量（中文版）

用 GitHub Actions 在大阪（`ap-osaka-1`）持續重試建立 Oracle Cloud
Always Free 免費機器，直到有容量為止。

## 搶什麼

- **VM.Standard.A1.Flex** 一台 — 先搶 2 OCPU / 12 GB，搶不到退
  1 OCPU / 6 GB。Ubuntu 24.04 Minimal（aarch64）、50 GB 硬碟、公開 IP。
- **VM.Standard.E2.1.Micro** 兩台 — Ubuntu 24.04 Minimal（x86）、
  各 50 GB 硬碟、公開 IP。

全部在 Always Free 免費額度內（硬碟合計上限 200 GB），
不選付費資源、不升級帳號。

## 怎麼運作

- `try_launch.py` — 試一次：先確認哪些機器已存在，再補搶缺的。
  憑證只從環境變數讀，log 不印 OCID 和帳號資訊。
- `.github/workflows/oracle-a1-retry.yml` — 每 5 分鐘啟動一輪，
  裡面每 30 秒試一次、連試約 4 分半。搶到 Micro 會開 Issue 通知；
  A1 建好也會開 Issue 通知，然後把自己停用。

## 設定步驟

1. 在 Oracle 主控台新增 API 金鑰：右上角頭像 → My profile →
   API keys → Add API key → Generate API key pair →
   下載 private key → 按 Add。設定預覽裡有
   `user=`、`tenancy=`、`fingerprint=` 三行。
2. 到這個 repo 的 Settings → Secrets and variables → Actions，
   新增四個 Secrets：
   - `OCI_USER_OCID` — `user=` 後面那串
   - `OCI_TENANCY_OCID` — `tenancy=` 後面那串
   - `OCI_FINGERPRINT` — `fingerprint=` 後面那串
   - `OCI_PRIVATE_KEY` — 下載的 private key 檔案全部內容
3. 把 `try_launch.py` 裡的 `SSH_PUBLIC_KEY` 換成自己的公鑰。
4. 到 Actions 分頁按一次 Run workflow 測試。綠色勾勾就是通了；
   沒容量是正常結果，會繼續自動重試。

## 注意

- 公開 repo 的 Actions 免費無上限，Secrets 不會被看到。
- GitHub 排程有時延遲幾分鐘，正常。
- 想停：Actions 分頁把 workflow Disable，
  Oracle 主控台把那組 API 金鑰刪掉。
