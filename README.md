# FabGuard 智慧設備監控與故障預警系統

針對半導體晶圓廠高精密設備（曝光機、蝕刻機、薄膜沉積設備、檢測設備）所設計的設備監控、異常預警、故障紀錄、維修管理與數據分析平台。

## 系統架構與開發工具

- **後端框架**：Python + Flask (`app.py`, `analyzer.py`, `database.py`)
- **資料庫**：SQLite (`fabguard.db`，自動初始化並建立晶圓廠設備與模擬歷史資料)
- **前端介面**：HTML / CSS / JavaScript (`templates/index.html`, `static/css/style.css`, `static/js/app.js`)
- **統計與趨勢圖表**：Chart.js (`static/vendor/chart.umd.min.js`)

## 核心功能模組

1. **設備即時監控**：即時呈現各製程設備之溫度、震動、壓力、運作狀態、健康指數與趨勢風險等級，並支援自動週期採樣與即時曲線圖表。
2. **設備異常預警**：結合門檻值判斷（預警 / 嚴重）與最近感測序列的斜率趨勢分析（AI 趨勢預警），於異常擴大前主動發出警告並支援自訂門檻。
3. **設備故障紀錄**：完整保存異常發生時間、設備名稱、異常類型、量測數值、門檻與處理狀態，提供多條件篩選與關鍵字查詢。
4. **維修管理功能**：集中記錄故障原因、維修方式、負責工程師、停機時間與完成狀態；維修結案後自動解決關聯異常並恢復設備正常監控。
5. **設備數據分析**：利用歷史資料統計各設備異常次數、常見故障類型分布、累計停機時間與平均修復時間 (MTTR)，並自動產生維護改善建議。

## 啟動方式

```powershell
cd C:\Users\USER\.gemini\antigravity\scratch\fabguard
.\.venv\Scripts\python.exe app.py
```

啟動後請於瀏覽器開啟 `http://127.0.0.1:5000`。

## 執行測試

```powershell
.\.venv\Scripts\python.exe -m pytest -v
```
