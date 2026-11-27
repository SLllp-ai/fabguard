# GitHub + Render 雲端部署教學

本專案已預先設定好 `requirements.txt`、`Procfile`、`render.yaml` 與 `wsgi.py`，照以下步驟即可取得永久 `https://...onrender.com` 網址（電腦關機也保持上線）。

## 步驟 1：把程式上傳到 GitHub（免裝 Git 指令）

1. 登入 https://github.com/ （若尚未註冊請先免費建立帳號）。
2. 點擊右上角 **`+`** → **`New repository`**：
   - **Repository name**：填入 `fabguard`
   - 權限選 **Public**（或 Private 皆可）
   - 點擊 **`Create repository`**
3. 在新建立的頁面點擊藍色連結 **`uploading an existing file`**。
4. 打開電腦資料夾 `C:\Users\USER\.gemini\antigravity\scratch\fabguard_github`，**全選裡面所有檔案與資料夾（`Ctrl + A`）**，直接拖曳到 GitHub 網頁的上傳框中。
   > 注意：請務必上傳 `fabguard_github` 裡面的檔案（不要上傳 `.venv` 或 `fabguard.db`）。
5. 等待上傳條跑完後，點擊下方綠色按鈕 **`Commit changes`**。

## 步驟 2：串接 Render 自動部署上線

1. 前往 https://render.com/ ，點擊 **Get Started for Free**，選擇 **Sign in with GitHub**。
2. 登入後點擊上方 **`New +`** → **`Web Service`**（若要直接套用 `render.yaml`，也可選 **Blueprint**）。
3. 連結您剛剛的 GitHub Repository **`fabguard`**（首次使用請點 **Configure GitHub App** 授權讀取該專案）。
4. 確認設定值如下（Render 通常會自動偵測）：
   - **Language / Runtime**：`Python 3`
   - **Build Command**：`pip install -r requirements.txt`
   - **Start Command**：`gunicorn wsgi:application --bind 0.0.0.0:$PORT --workers 1 --threads 4`
   - **Instance Type**：選 **Free**（`$0/month`）
5. 點擊最下方 **`Deploy Web Service`**，等待約 2–3 分鐘建置完成。
6. 畫面出現綠色的 **`Live`** 標籤後，點擊頁面上方的 **`https://fabguard-xxxx.onrender.com`** 即可永久開啟！

> **免費方案小提醒**：
> - Render 免費方案在超過 15 分鐘無人瀏覽時會進入休眠，下次打開需等約 30–50 秒喚醒。
> - 休眠重啟後，SQLite 資料庫（`fabguard.db`）會自動重建並回到初始示範資料（若未來需要永久保留雲端新增紀錄，需升級掛載 Disk 或改接 PostgreSQL）。
