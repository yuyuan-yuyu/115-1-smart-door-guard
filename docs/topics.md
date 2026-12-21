# MQTT Topic 規劃表

| Topic | 方向 | Payload 範例 | QoS | Retain | 說明 |
| :--- | :--- | :--- | :---: | :---: | :--- |
| `door/env` | ESP32 → Broker → Node-RED / PC | `{"temp":25,"hum":68,"gas":195}` | 0 | 否 | 每 5 秒上報溫濕度與瓦斯濃度 |
| `door/alarm` | ESP32 → Broker → Node-RED / PC | `⚠️ 警告：門鎖遭受異常震動！` | 0 | 否 | 異常震動、靠近、火災、鎖定警報 |
| `door/pin` | ESP32 → Broker → Node-RED / PC | `1234` | 0 | 否 | 實體按鍵輸入 4 碼後的紀錄 |
| `door/status` | ESP32 → Broker（含 LWT） | `ONLINE` / `OFFLINE` | 1 | 是 | 裝置上線與斷線遺囑狀態 |
| `door/cmd` | Dashboard / PC → ESP32 | `OPEN` / `LOCK` / `PIN:5678` / `GAS_TH:2200` | 0 | 否 | 雙向控制指令 |
| `door/#` | Broker → PC Python | 萬用字元 | 0 | 否 | 電腦端同時監看所有子主題與多節點 |

## 設計理由與失效處理
- **為何 `door/status` 用 QoS 1 + Retain = 是**：確保 Dashboard 或監控程式晚開時，也能立刻看見裝置最後已知是在線還是已離線（LWT）。
- **為何 `door/env` 用 Retain = 否**：環境數值屬於即時串流，每 5 秒會更新一次，不希望重新連線時誤把很久以前的舊數值當成現在狀態。
- **斷線失效處理**：
  - ESP32 開機連網最多等 5 秒，連不上直接進入離線模式，實體按鈕開鎖與火災開門照常運作，每 15 秒背景重連。
  - 警報與密碼紀錄會放進 `offline_queue`（最多 20 筆），網路恢復後補傳。
  - DHT11 逾時（`ETIMEDOUT`）時用 `try...except OSError` 沿用上一筆數值，不讓主迴圈崩潰。
  - 電腦端 MQTT 斷線時以遞迴 `retry_backoff_delay()` 做指數退避重試。
