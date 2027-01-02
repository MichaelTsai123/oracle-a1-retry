# Oracle A1 Capacity Retry

Retries launching Oracle Cloud Always Free instances in Osaka
(`ap-osaka-1`) via GitHub Actions until capacity is available.

## What it grabs

- **VM.Standard.A1.Flex** — 2 OCPU / 12 GB first; if only a half-size
  1 OCPU / 6 GB fits, it grabs that and keeps retrying for a second
  1 OCPU / 6 GB until the A1 total reaches 2 OCPU. Ubuntu 24.04
  Minimal (aarch64), 50 GB boot volume, public IP.
- **VM.Standard.E2.1.Micro** x2 — Ubuntu 24.04 Minimal (x86),
  50 GB boot volume each, public IP.

Uses the image default boot volume (typically 50 GB); four machines use up to the 200 GB free storage allowance. Existing volumes in the root compartment are checked before launch. Verify other compartments and tenancy-wide usage separately. No account upgrade is performed.

## How it works

```mermaid
flowchart TD
    A[GitHub Actions schedule<br/>every 5 minutes] --> B[Long loop run<br/>about 5h40m, next run queued]
    B --> C[Check what already exists]
    C --> D{Anything missing?}
    D -- No --> E[Disable workflow]
    D -- Yes --> F[Try one launch<br/>full A1, half A1, then Micro]
    F -- No capacity --> G[Wait 60-90s<br/>429 backoff 120/240/600s]
    G --> C
    F -- Grabbed --> H[Open GitHub Issue]
    H --> C
    F -- Auth error 401/403 --> I[Fail immediately]
```

- `try_launch.py` — one attempt: checks what already exists, then
  tries to launch whatever is missing. Credentials come only from
  environment variables. Logs never print OCIDs or account info.
  Availability domain / subnet / image lookups are cached in a local
  file for the duration of a run (gitignored; it contains OCIDs).
- `.github/workflows/oracle-a1-retry.yml` — a schedule fires every
  5 minutes, but each run loops for about 5h40m (GitHub often delays
  or drops scheduled runs), and the concurrency group queues the next
  run to take over. Only one launch per attempt, rotating full A1, half A1, then Micro while both are missing. Attempts wait 60-90 seconds; consecutive 429s back off 120 -> 240 -> 600 seconds plus jitter. Invalid configuration stops the run without retrying that request. Auth
  errors (401/403) fail immediately, other errors wait 120 seconds
  and stop the run after 10 in a row; a crash or unrecognized result
  counts as an error, never as no-capacity.
- A GitHub Issue is opened as soon as any machine (Micro or A1) is
  grabbed. The workflow only disables itself once everything is in:
  A1 total 2 OCPU **and** both Micro machines.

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

- Public repositories use standard hosted runner allowances, subject to GitHub Actions usage policies. Secrets stay hidden.
- GitHub scheduled runs can be delayed or dropped; the long loop and
  the queued next run cover that. A code change takes effect on the
  next run that starts, not in a run already in progress.
- To stop: disable the workflow in the Actions tab, and delete the
  API key in the Oracle console.

---

# Oracle A1 搶容量（中文版）

用 GitHub Actions 在大阪（`ap-osaka-1`）持續重試建立 Oracle Cloud
Always Free 免費機器，直到有容量為止。

## 搶什麼

- **VM.Standard.A1.Flex** — 先搶 2 OCPU / 12 GB；如果只有半台
  1 OCPU / 6 GB 進得去，就先拿半台，再繼續搶第二台 1 OCPU / 6 GB，
  直到 A1 總量滿 2 OCPU。Ubuntu 24.04 Minimal（aarch64）、
  50 GB 硬碟、公開 IP。
- **VM.Standard.E2.1.Micro** 兩台 — Ubuntu 24.04 Minimal（x86）、
  各 50 GB 硬碟、公開 IP。

採映像預設開機磁碟（通常 50 GB）；四台最多用完 200 GB 免費空間。建立前檢查根 compartment 已有磁碟；其他 compartment 的使用量需另外確認。不升級帳號。

## 怎麼運作

```mermaid
flowchart TD
    A[GitHub Actions 排程<br/>每 5 分鐘觸發] --> B[長迴圈一輪約 5 小時 40 分<br/>下一輪排隊接力]
    B --> C[檢查哪些機器已存在]
    C --> D{還有缺的嗎?}
    D -- 沒有 --> E[停用 workflow]
    D -- 有 --> F[試一次建立<br/>完整 A1、半台 A1、Micro 輪替]
    F -- 沒容量 --> G[等 60-90 秒<br/>429 退避 120/240/600 秒]
    G --> C
    F -- 搶到 --> H[開 GitHub Issue 通知]
    H --> C
    F -- 認證錯誤 401/403 --> I[立刻失敗]
```

- `try_launch.py` — 試一次：先確認哪些機器已存在，再補搶缺的。
  憑證只從環境變數讀，log 不印 OCID 和帳號資訊。可用區／子網路／
  映像查詢結果會快取在本機檔案，同一輪內不用重複查（該檔已
  gitignore，裡面有 OCID，不要提交）。
- `.github/workflows/oracle-a1-retry.yml` — 排程每 5 分鐘觸發，
  但每一輪自己迴圈約 5 小時 40 分（GitHub 排程常延遲或被丟棄），
  下一輪會排隊接力。每輪最多一次建立請求，依序輪替完整 A1、半台 A1、Micro；平常間隔 60–90 秒，連續 429 退避 120 → 240 → 600 秒（另加抖動）；無效設定立即停止該輪。認證錯誤（401/403）立刻失敗，其他錯誤等 120 秒、
  連續 10 次停下這一輪；程式崩潰或結果看不懂一律算錯誤，
  不會被當成沒容量。
- 搶到任何一台（Micro 或 A1）就立刻開 Issue 通知。全部到齊才
  停用自己：A1 總量滿 2 OCPU **而且**兩台 Micro 都在。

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

- 公開 repo 的標準 runner 額度仍受 GitHub Actions 使用政策約束，Secrets 不會被公開。
- GitHub 排程有時延遲或被丟棄，靠長迴圈和排隊接力補上。
  改版只對之後新開始的輪次生效，正在跑的那輪不受影響。
- 想停：Actions 分頁把 workflow Disable，
  Oracle 主控台把那組 API 金鑰刪掉。
