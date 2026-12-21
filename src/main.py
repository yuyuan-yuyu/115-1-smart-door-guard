"""電腦端主程式：支援 CLI 互動、MQTT 萬用字元多裝置監控與歷史統計。"""

import json
import time
from analyzer import generate_demo_csv, plot_env_trend
from storage import (
    DEFAULT_CSV_PATH,
    append_env_record,
    calc_daily_stats,
    collect_files_recursive,
    is_danger_env,
    load_env_records,
    retry_backoff_delay,
    validate_pin,
)


def parse_env_payload(raw_text):
    """解析 MQTT 傳來的 JSON 環境數值，格式錯誤時安全回傳 None。

    Args:
        raw_text (str): MQTT payload 字串。

    Returns:
        dict | None: 解析成功的數值字典，失敗回傳 None。
    """
    try:
        data = json.loads(raw_text)
        return {
            "temp": float(data["temp"]),
            "hum": float(data["hum"]),
            "gas": int(data["gas"]),
        }
    except (ValueError, KeyError, TypeError):
        return None


def start_mqtt_monitor(broker_ip, topic="door/#", gas_threshold=2500):
    """使用萬用字元 topic 訂閱多個節點並即時寫入 CSV。

    Args:
        broker_ip (str): Mosquitto Broker IP 位址。
        topic (str): MQTT 訂閱主題（預設 door/# 監看所有子節點）。
        gas_threshold (int): 瓦斯警報門檻。
    """
    try:
        import paho.mqtt.client as mqtt
    except ImportError:
        print("找不到 paho-mqtt，請先執行 uv sync。")
        return

    def on_connect(client, userdata, flags, rc):
        if rc == 0:
            print(f"[連線成功] 訂閱主題：{topic}")
            client.subscribe(topic)
        else:
            print(f"[連線失敗] 代碼：{rc}")

    def on_message(client, userdata, msg):
        text = msg.payload.decode("utf-8", errors="ignore").strip()
        if msg.topic.endswith("/status"):
            print(f"[裝置狀態] {msg.topic} -> {text}")
        elif msg.topic.endswith("/env"):
            parsed = parse_env_payload(text)
            if parsed is not None:
                parsed["device"] = msg.topic.split("/")[0]
                append_env_record(parsed)
                alert = "【危險】" if is_danger_env(parsed["temp"], parsed["gas"], gas_threshold) else "正常"
                print(
                    f"[環境] 溫度={parsed['temp']:.1f}°C "
                    f"濕度={parsed['hum']:.1f}% 瓦斯={parsed['gas']:d} 狀態={alert}"
                )
        else:
            print(f"[訊息] {msg.topic}: {text}")

    client = mqtt.Client()
    client.on_connect = on_connect
    client.on_message = on_message

    attempt = 0
    while True:
        try:
            client.connect(broker_ip, 1883, keepalive=30)
            client.loop_forever()
            break
        except KeyboardInterrupt:
            print("\n已手動停止監控。")
            break
        except OSError as err:
            wait_sec = retry_backoff_delay(attempt)
            print(f"[連線異常] {err}，{wait_sec:.1f} 秒後重試（第 {attempt + 1} 次）")
            time.sleep(wait_sec)
            attempt += 1


def show_stats_report():
    """在終端機印出每日溫濕度與瓦斯的統計報表。"""
    records = load_env_records(DEFAULT_CSV_PATH)
    if not records:
        print("目前沒有紀錄，請先選「2」產生模擬資料或用「1」收實機資料。")
        return
    stats = calc_daily_stats(records)
    for day, info in stats.items():
        print(
            f"{day}（共 {info['count']} 筆）｜"
            f"溫度均={info['temp_avg']:.1f}°C（最低 {info['temp_min']:.1f} / 最高 {info['temp_max']:.1f}）｜"
            f"濕度均={info['hum_avg']:.1f}%｜"
            f"瓦斯均={info['gas_avg']:.0f}（峰值 {info['gas_max']}）"
        )


def prompt_menu():
    """互動式 CLI 選單，提供輸入驗證與離線演示功能。"""
    print("=== 全能智慧型門禁管家（電腦端控制台）===")
    print("1. 啟動 MQTT 萬用字元監控（door/#，會自動寫入 CSV）")
    print("2. 離線產生 24 小時模擬資料＋統計報表＋趨勢圖")
    print("3. 查詢現有 CSV 每日統計")
    print("4. 驗證新密碼格式（示範 input 驗證）")
    print("5. 遞迴掃描 snapshots/ 或 docs/ 檔案清單")
    print("0. 離開")

    choice = input("請輸入選項（0–5）：").strip()
    if choice == "1":
        broker = input("請輸入 Broker IP（直接 Enter 使用 172.20.10.8）：").strip()
        if not broker:
            broker = "172.20.10.8"
        start_mqtt_monitor(broker)
    elif choice == "2":
        n = generate_demo_csv()
        print(f"已寫入 {n} 筆模擬資料到 {DEFAULT_CSV_PATH}")
        show_stats_report()
        plot_env_trend()
    elif choice == "3":
        show_stats_report()
    elif choice == "4":
        pin = input("請輸入想測試的 4 碼新密碼：").strip()
        if validate_pin(pin):
            print(f"密碼格式合法：{pin}（可送往 MQTT door/cmd：PIN:{pin}）")
        else:
            print("格式錯誤，密碼必須是剛好 4 位純數字。")
    elif choice == "5":
        target = input("請輸入要遞迴掃描的資料夾（預設 docs）：").strip() or "docs"
        files = collect_files_recursive(target)
        print(f"在 {target} 下共找到 {len(files)} 個檔案：")
        for fp in files:
            print(f" - {fp}")
    elif choice == "0":
        print("已離開。")
    else:
        print("無效的選項，請輸入 0 到 5。")


if __name__ == "__main__":
    prompt_menu()
