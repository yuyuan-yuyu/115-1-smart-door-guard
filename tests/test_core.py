"""核心邏輯自動化測試（使用原生 assert 對拍驗證）。"""

import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from storage import (
    append_env_record,
    calc_daily_stats,
    collect_files_recursive,
    is_danger_env,
    load_env_records,
    retry_backoff_delay,
    validate_pin,
)


def test_validate_pin():
    assert validate_pin("1234") is True
    assert validate_pin("0000") is True
    assert validate_pin("123") is False
    assert validate_pin("12345") is False
    assert validate_pin("12ab") is False
    assert validate_pin("") is False


def test_is_danger_env():
    assert is_danger_env(25.0, 180) is False
    assert is_danger_env(25.0, 2600) is True
    assert is_danger_env(52.0, 100) is True
    assert is_danger_env(25.0, 1800, gas_threshold=1500) is True


def test_retry_backoff_delay_recursive():
    assert retry_backoff_delay(0, base_delay=1.0, max_delay=16.0) == 1.0
    assert retry_backoff_delay(1, base_delay=1.0, max_delay=16.0) == 2.0
    assert retry_backoff_delay(3, base_delay=1.0, max_delay=16.0) == 8.0
    assert retry_backoff_delay(10, base_delay=1.0, max_delay=16.0) == 16.0


def test_collect_files_recursive():
    with tempfile.TemporaryDirectory() as tmp:
        nested = os.path.join(tmp, "a", "b")
        os.makedirs(nested, exist_ok=True)
        f1 = os.path.join(tmp, "root.txt")
        f2 = os.path.join(nested, "leaf.txt")
        with open(f1, "w", encoding="utf-8") as f:
            f.write("1")
        with open(f2, "w", encoding="utf-8") as f:
            f.write("2")
        found = collect_files_recursive(tmp)
        assert len(found) == 2
        assert f1 in found and f2 in found
        assert collect_files_recursive(os.path.join(tmp, "missing")) == []


def test_csv_roundtrip_and_daily_stats():
    with tempfile.TemporaryDirectory() as tmp:
        csv_path = os.path.join(tmp, "env.csv")
        assert append_env_record({"timestamp": "2026-12-21 10:00:00", "device": "esp32", "temp": 24.0, "hum": 60.0, "gas": 200}, csv_path) is True
        assert append_env_record({"timestamp": "2026-12-21 11:00:00", "device": "esp32", "temp": 26.0, "hum": 64.0, "gas": 400}, csv_path) is True
        rows = load_env_records(csv_path)
        assert len(rows) == 2
        stats = calc_daily_stats(rows)
        assert stats["2026-12-21"]["count"] == 2
        assert stats["2026-12-21"]["temp_avg"] == 25.0
        assert stats["2026-12-21"]["temp_min"] == 24.0
        assert stats["2026-12-21"]["temp_max"] == 26.0
        assert stats["2026-12-21"]["gas_max"] == 400


if __name__ == "__main__":
    tests = [
        test_validate_pin,
        test_is_danger_env,
        test_retry_backoff_delay_recursive,
        test_collect_files_recursive,
        test_csv_roundtrip_and_daily_stats,
    ]
    for fn in tests:
        fn()
        print(f"PASS: {fn.__name__}")
    print(f"\n全部 {len(tests)} 項測試通過！")
