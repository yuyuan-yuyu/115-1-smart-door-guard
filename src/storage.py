"""資料存取、統計計算與遞迴工具模組。"""

import csv
import json
import os
from datetime import datetime


DEFAULT_CSV_PATH = "data/env_log.csv"
FIELDNAMES = ["timestamp", "device", "temp", "hum", "gas"]


def validate_pin(pin_str):
    """驗證密碼是否為 4 位數純數字。

    Args:
        pin_str (str): 使用者輸入的密碼字串。

    Returns:
        bool: 合法回傳 True，否則回傳 False。
    """
    return isinstance(pin_str, str) and len(pin_str) == 4 and pin_str.isdigit()


def is_danger_env(temp, gas, gas_threshold=2500, temp_threshold=50):
    """判斷當下環境讀值是否達到火災或瓦斯警報門檻。

    Args:
        temp (float): 溫度（攝氏）。
        gas (int): MQ-2 類比讀值（0–4095）。
        gas_threshold (int): 瓦斯警報門檻。
        temp_threshold (float): 高溫警報門檻。

    Returns:
        bool: 需要觸發緊急開門回傳 True。
    """
    return gas > gas_threshold or temp >= temp_threshold


def retry_backoff_delay(attempt, base_delay=1.0, max_delay=16.0):
    """使用遞迴計算 MQTT 斷線重連的指數退避等待秒數。

    終止條件：當 attempt <= 0 時直接回傳 base_delay；
    若計算結果超過 max_delay，回傳上限值避免無限等待。

    Args:
        attempt (int): 第幾次重試（從 0 開始）。
        base_delay (float): 初始等待秒數。
        max_delay (float): 最大等待秒數上限。

    Returns:
        float: 這次重連應等待的秒數。
    """
    if attempt <= 0:
        return base_delay
    prev = retry_backoff_delay(attempt - 1, base_delay, max_delay)
    next_delay = prev * 2.0
    if next_delay > max_delay:
        return max_delay
    return next_delay


def collect_files_recursive(folder_path):
    """遞迴走訪資料夾，列出底下所有檔案的完整路徑。

    終止條件：資料夾不存在、或走訪到一般檔案（非資料夾）時停止遞迴。

    Args:
        folder_path (str): 要掃描的根資料夾路徑。

    Returns:
        list[str]: 所有找到的檔案路徑串列。
    """
    if not os.path.exists(folder_path):
        return []
    found = []
    try:
        entries = sorted(os.listdir(folder_path))
    except OSError:
        return []
    for name in entries:
        full_path = os.path.join(folder_path, name)
        if os.path.isdir(full_path):
            found.extend(collect_files_recursive(full_path))
        else:
            found.append(full_path)
    return found


def append_env_record(record, csv_path=DEFAULT_CSV_PATH):
    """將一筆感測環境資料附加寫入 CSV 檔案。

    Args:
        record (dict): 包含 device、temp、hum、gas 的資料字典。
        csv_path (str): 目標 CSV 路徑。

    Returns:
        bool: 寫入成功回傳 True，失敗回傳 False。
    """
    try:
        parent = os.path.dirname(csv_path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        file_exists = os.path.exists(csv_path)
        row = {
            "timestamp": record.get("timestamp", datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
            "device": record.get("device", "esp32_door_lock"),
            "temp": float(record.get("temp", 0.0)),
            "hum": float(record.get("hum", 0.0)),
            "gas": int(record.get("gas", 0)),
        }
        with open(csv_path, "a", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=FIELDNAMES)
            if not file_exists:
                writer.writeheader()
            writer.writerow(row)
        return True
    except (OSError, ValueError, TypeError) as err:
        print(f"[寫入失敗] {err}")
        return False


def load_env_records(csv_path=DEFAULT_CSV_PATH):
    """從 CSV 讀出所有環境歷史紀錄，檔案不存在或損毀時回傳空串列。

    Args:
        csv_path (str): 來源 CSV 路徑。

    Returns:
        list[dict]: 歷史紀錄串列。
    """
    if not os.path.exists(csv_path):
        return []
    records = []
    try:
        with open(csv_path, "r", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                try:
                    records.append({
                        "timestamp": row["timestamp"],
                        "device": row["device"],
                        "temp": float(row["temp"]),
                        "hum": float(row["hum"]),
                        "gas": int(row["gas"]),
                    })
                except (KeyError, ValueError, TypeError):
                    continue
    except OSError as err:
        print(f"[讀取失敗] {err}")
    return records


def calc_daily_stats(records):
    """計算每日溫度、濕度、瓦斯的平均值、最大值與最小值。

    Args:
        records (list[dict]): 環境歷史紀錄串列。

    Returns:
        dict: 以日期字串 (YYYY-MM-DD) 為 key 的統計結果字典。
    """
    grouped = {}
    for rec in records:
        day = str(rec.get("timestamp", ""))[:10]
        if not day:
            continue
        if day not in grouped:
            grouped[day] = {"temp": [], "hum": [], "gas": []}
        grouped[day]["temp"].append(float(rec["temp"]))
        grouped[day]["hum"].append(float(rec["hum"]))
        grouped[day]["gas"].append(int(rec["gas"]))

    stats = {}
    for day, cols in sorted(grouped.items()):
        stats[day] = {
            "count": len(cols["temp"]),
            "temp_avg": sum(cols["temp"]) / len(cols["temp"]),
            "temp_min": min(cols["temp"]),
            "temp_max": max(cols["temp"]),
            "hum_avg": sum(cols["hum"]) / len(cols["hum"]),
            "gas_avg": sum(cols["gas"]) / len(cols["gas"]),
            "gas_max": max(cols["gas"]),
        }
    return stats


def save_stats_json(stats, json_path="data/daily_stats.json"):
    """將每日統計結果另存成 JSON 檔。

    Args:
        stats (dict): calc_daily_stats 產生的統計字典。
        json_path (str): 輸出 JSON 路徑。

    Returns:
        bool: 成功回傳 True。
    """
    try:
        parent = os.path.dirname(json_path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        with open(json_path, "w", encoding="utf-8") as f:
            json.dump(stats, f, ensure_ascii=False, indent=2)
        return True
    except OSError as err:
        print(f"[JSON 存檔失敗] {err}")
        return False
