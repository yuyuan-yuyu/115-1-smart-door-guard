# 全能智慧型門禁管家（115-1 基礎程式設計期末專題）

一套結合 **ESP32 (MicroPython)**、**MQTT (Mosquitto)**、**Node-RED Dashboard** 與 **Python 地端統計／人臉辨識模組** 的主動防護門禁與環境安全系統。

## 1. 解決的情境（使用者故事）
> 身為獨居／宿舍學生，我希望在**有人試圖撬門、門口有異常逗留、或室內發生瓦斯煙霧與高溫**時立刻收到警示並自動開門逃生，同時能遠端查詢環境紀錄與修改密碼，因為**傳統機械門鎖無法主動通知危險，也沒有進出與環境追蹤能力**。

## 2. 硬體清單與接線表

| 元件名稱 | 元件腳位 | ESP32 腳位 | 電壓 | 備註 |
| :--- | :--- | :--- | :--- | :--- |
| SW-420 震動感測器 | DO | GPIO 18 | 3.3V | 3 秒平均判定異常震動 |
| HC-SR501 人體紅外線 | OUT | GPIO 5 | 5V (VIN) | 冷卻 15 秒避免洗頻 |
| MQ-2 煙霧／瓦斯 | AO | GPIO 35 (ADC1) | 5V (VIN) | `ATTN_11DB`，開機預熱 20 秒 |
| DHT11 溫濕度模組 | DATA | GPIO 19 | 3.3V | 每 5 秒讀取，含逾時容錯 |
| 4 顆實體按鍵 (1–4) | 一端接地 | GPIO 26, 25, 33, 32 | 3.3V | `Pin.PULL_UP` |
| LCD1602 I2C 螢幕 | SDA / SCL | GPIO 21 / 22 | 5V (VIN) | SoftI2C 顯示狀態與數值 |
| ISD1820 語音模組 | P-E | GPIO 23 | 3.3V | 50ms 觸發播放歡迎語音 |
| 伺服馬達 SG90/MG90S | 黃色訊號線 | GPIO 4 (PWM) | 4.8V 獨立電池 | 需與 ESP32 共地 |
| 紅燈 / 綠燈 / 蜂鳴器 | 正極 | GPIO 14 / 12 / 27 | 3.3V | 狀態與警報提示 |

## 3. 系統架構圖與裝置爆炸圖
- 系統架構圖：`docs/architecture.png`（待放入最終圖檔）
- 裝置設備爆炸圖：`docs/exploded_view.png`（待放入最終圖檔）
- 環境趨勢圖：`docs/env_trend.png`（可由 `src/analyzer.py` 自動產生）

## 4. MQTT Topic 規劃表
詳細規劃與 QoS／Retain 選擇理由請見 [`docs/topics.md`](docs/topics.md)。

## 5. 安裝與執行步驟

```bash
# 1. 安裝電腦端 Python 相依套件（使用 uv）
uv sync

# 2. 執行自動化測試驗證核心函式
uv run python tests/test_core.py

# 3. 啟動電腦端控制台（支援無硬體模擬、統計畫圖與 MQTT 萬用字元監控）
uv run python src/main.py
```

ESP32 端：
1. 複製 `esp32/wifi_config.example.py` 為 `esp32/wifi_config.py`，填入你的 Wi-Fi 與 Mac IP。
2. 將 `esp32/wifi_config.py` 與 `esp32/main.py` 透過 Thonny 上傳到 ESP32。
3. 在 Node-RED（`http://127.0.0.1:1880`）匯入 `node-red/flow.json` 並開啟 Dashboard（`/ui`）。

## 6. 已知問題與未來工作
- 已知問題：`ESP32-CAM` 的 `:81/stream` 一次僅支援單一連線，因此電腦端人臉辨識改採輪詢 `/capture`。
- 未來工作：加入 LINE／Telegram 推播通知、把珍珠板門框升級為 3D 列印固定外殼。

## 7. 參考資料與 AI 使用聲明
- 參考資料：MicroPython 官方文件、Node-RED Dashboard 文件、Mosquitto 文件。
- AI 使用聲明：本專題於**除錯、程式架構重整與文件草稿**階段使用 AI 輔助工具；所有硬體接線、實機測試、資料驗證與最終程式碼理解均由本人完成。
