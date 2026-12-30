# Oracle A1 搶容量（GitHub Actions 版）

為什麼搬：阿芙這邊的連線代理會擋「建立機器」的請求（查詢正常、一送建立就被中斷），
排程跑了等於沒在搶。GitHub Actions 沒有這個代理問題。

## 這包裡有什麼

- `try_launch.py` — 跟現在排程同一支邏輯：先確認機器不存在，再試 2 OCPU/12GB、
  不行試 1 OCPU/6GB（大阪、Ubuntu 24.04 Minimal ARM、50GB boot、公開 IP、
  SSH 公鑰已內建）。只用 Always Free 規格，不升級帳號、不選付費資源。
  Log 不印 OCID 和帳號資訊。
- `.github/workflows/oracle-a1-retry.yml` — 每 30 分鐘跑一次；沒容量就安靜結束、
  下一輪再試；機器建好（或已存在）會自己開一則 Issue 通知主人，
  然後把自己停用，不會一直空跑。

## 主人要做的（約 5 分鐘，私鑰不經過聊天室）

1. 在 Oracle 主控台幫自己**新增一組 API 金鑰**（不要用舊的那組，舊私鑰在阿芙這邊）：
   右上角頭像 → My profile → API keys → Add API key → Generate API key pair →
   下載 private key，再按 Add。畫面會顯示一段設定文字，裡面有
   `user=`、`tenancy=`、`fingerprint=` 三行，等下要用。
2. 到這個 repo 的 Settings → Secrets and variables → Actions → New repository secret，
   依序加四個（值直接貼進 GitHub，不要貼聊天室）：
   - `OCI_USER_OCID` — 設定文字裡 `user=` 後面那串
   - `OCI_TENANCY_OCID` — `tenancy=` 後面那串
   - `OCI_FINGERPRINT` — `fingerprint=` 後面那串
   - `OCI_PRIVATE_KEY` — 剛下載的 private key 檔案**全部內容**（含開頭結尾那兩行）
3. 到 Actions 分頁，手動按一次 Run workflow 測試。看到綠色勾勾就是通了；
   之後每 30 分鐘自動跑，不用管它。

## 注意

- repo 改 **public**：公開 repo 的 Actions 免費無上限，才能狂 call。
  腳本裡沒有帳號和私鑰（都在 Secrets，公開也看不到）。
- 狂 call 版：每 5 分鐘啟動一輪，裡面每 30 秒試一次、連試約 4 分半。
  A1（2/12 優先、退 1/6）＋兩台 Micro 都搶，搶到開 Issue 通知。
- GitHub 排程有時會延遲幾分鐘，正常。
- 啟用這支之後，告訴阿芙一聲，阿芙會把自己那邊每 30 分鐘的舊排程停掉，
  避免兩邊同時搶。
- 之後想停：Actions 分頁把 workflow Disable 即可；Oracle 那組新 API 金鑰
  也可以在主控台刪掉。
