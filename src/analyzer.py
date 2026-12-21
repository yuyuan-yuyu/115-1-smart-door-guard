"""歷史環境資料統計與趨勢畫圖模組（可在無硬體環境下模擬展示）。"""

import math
import os
from datetime import datetime, timedelta
from storage import (
    DEFAULT_CSV_PATH,
    append_env_record,
    calc_daily_stats,
    load_env_records,
    save_stats_json,
)


def generate_demo_csv(csv_path=DEFAULT_CSV_PATH, hours=24):
    """在無硬體連線時產生一組模擬環境資料供統計與繪圖驗證。

    Args:
        csv_path (str): 輸出 CSV 路徑。
        hours (int): 產生幾小時的範例資料。

    Returns:
        int: 實際寫入的筆數。
    """
    if os.path.exists(csv_path):
        os.remove(csv_path)
    base_time = datetime.now() - timedelta(hours=hours)
    count = 0
    for i in range(hours):
        ts = (base_time + timedelta(hours=i)).strftime("%Y-%m-%d %H:%M:%S")
        temp = round(24.5 + 3.2 * math.sin(i / 4.0), 1)
        hum = round(68.0 - 6.0 * math.sin(i / 4.0), 1)
        gas = int(190 + 35 * (i % 6))
        if append_env_record({"timestamp": ts, "device": "esp32_door_lock", "temp": temp, "hum": hum, "gas": gas}, csv_path):
            count += 1
    return count


def plot_env_trend(csv_path=DEFAULT_CSV_PATH, output_png="docs/env_trend.png"):
    """讀取環境 CSV 並繪製溫度與瓦斯濃度變化趨勢圖。

    Args:
        csv_path (str): 來源 CSV 路徑。
        output_png (str): 輸出圖檔路徑。

    Returns:
        bool: 繪圖成功回傳 True，資料不足或缺少套件回傳 False。
    """
    records = load_env_records(csv_path)
    if not records:
        print("目前沒有可用的環境資料，請先收集或產生範例資料。")
        return False

    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        print("尚未安裝 matplotlib，請先執行 uv sync。")
        return False

    labels = [r["timestamp"][11:16] for r in records]
    temps = [r["temp"] for r in records]
    gases = [r["gas"] for r in records]

    stats = calc_daily_stats(records)
    save_stats_json(stats)

    os.makedirs(os.path.dirname(output_png) or ".", exist_ok=True)
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(8, 5.2), sharex=True)

    ax1.plot(labels, temps, marker="o", color="#2563eb", linewidth=1.8, label="Temp (C)")
    ax1.set_ylabel("Temp (C)")
    ax1.set_title("Smart Door Guard - Environment Log Trend (Simulated Demo Data)")
    ax1.grid(True, linestyle="--", alpha=0.4)
    ax1.legend(loc="upper left")

    ax2.plot(labels, gases, marker="s", color="#d97706", linewidth=1.8, label="MQ-2 Gas (ADC)")
    ax2.axhline(2500, color="#dc2626", linestyle="--", linewidth=1.2, label="Threshold (2500)")
    ax2.set_ylabel("Gas (0-4095)")
    ax2.set_xlabel("Time (HH:MM)")
    ax2.grid(True, linestyle="--", alpha=0.4)
    ax2.legend(loc="upper left")

    # 避免 X 軸標籤過密
    step = max(1, len(labels) // 8)
    ax2.set_xticks(range(0, len(labels), step))
    ax2.set_xticklabels([labels[i] for i in range(0, len(labels), step)], rotation=25)

    plt.tight_layout()
    plt.savefig(output_png, dpi=150)
    plt.close(fig)
    print(f"趨勢圖已輸出到：{output_png}")
    return True


if __name__ == "__main__":
    n = generate_demo_csv()
    print(f"已產生 {n} 筆模擬資料")
    plot_env_trend()
