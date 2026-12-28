from datetime import datetime, timezone
from io import BytesIO
import json
from pathlib import Path
import tempfile
import unittest
from urllib.error import HTTPError, URLError
from unittest.mock import Mock

from weatherflow import MEASURES, decode, fetch, preview, publish, read_landing, sample


def payload(temperature=13, hour="2026-01-01T12:00"):
    return json.dumps({
        "utc_offset_seconds": 0,
        "hourly_units": MEASURES,
        "hourly": {"time": [hour], "temperature_2m": [temperature],
                   "relative_humidity_2m": [50], "precipitation": [0]},
    }).encode()


class ForecastTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def test_partial_files_ignored_and_bad_completed_files_rejected(self):
        path = self.root / "chandigarh" / "20260101T000000000000Z_partial.json"
        path.parent.mkdir()
        path.write_text("{")
        self.assertEqual(preview(self.root), [])
        path.with_suffix(".ready").touch()
        with self.assertRaisesRegex(ValueError, "partial.json"):
            preview(self.root)

    def test_source_bytes_retained_and_tie_broken_by_capture_id(self):
        instant = datetime(2026, 1, 1, tzinfo=timezone.utc)
        raw = payload(28)
        path = publish(self.root, "chandigarh", raw, instant, "b")
        publish(self.root, "chandigarh", payload(15), instant, "a")
        self.assertEqual(path.read_bytes(), raw)
        self.assertEqual(len(read_landing(self.root)[2]), 2)
        self.assertEqual(preview(self.root)[0]["high_c"], 28)

    def test_revisions_and_replay_keep_36_unique_hours(self):
        sample(self.root)
        first = preview(self.root)
        self.assertEqual([row["forecast_hours"] for row in first], [24, 12])
        self.assertEqual(first[0]["high_c"], 24)
        self.assertEqual(first[0]["rain_hours"], 23)
        self.assertIsNone(first[0]["full_day_rain_mm"])
        sample(self.root)
        self.assertEqual(first, preview(self.root))
        self.assertEqual(len(read_landing(self.root)[0]), 2)

    def test_full_day_reports_zero_rain(self):
        values = json.loads(payload())
        values["hourly"] = {
            "time": [f"2026-01-01T{hour:02}:00" for hour in range(24)],
            "temperature_2m": [None] * 24, "relative_humidity_2m": [70] * 24,
            "precipitation": [0] * 24,
        }
        publish(self.root, "chandigarh", json.dumps(values).encode(), datetime.now(timezone.utc))
        row = preview(self.root)[0]
        self.assertEqual(row["full_day_rain_mm"], 0)
        self.assertIsNone(row["high_c"])

    def test_validation_rejects_misalignment_wrong_hours_and_invalid_values(self):
        values = json.loads(payload())
        values["hourly"]["temperature_2m"] = [2, 4]
        examples = [json.dumps(values), payload(hour="2026-01-01T12:30"), payload(float("inf"))]
        for raw in examples:
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                decode(raw)

    def test_transient_errors_retry_and_permanent_errors_stop(self):
        limit = HTTPError("https://example.test", 429, "slow", {"Retry-After": "2"}, None)
        opener = Mock(side_effect=[limit, URLError("timeout"), BytesIO(payload())])
        sleep = Mock()
        self.assertEqual(fetch("mumbai", opener, sleep), payload())
        self.assertEqual([call.args[0] for call in sleep.call_args_list], [2, 2])
        bad_request = HTTPError("https://example.test", 400, "bad parameters", {}, None)
        opener = Mock(side_effect=bad_request)
        with self.assertRaises(HTTPError):
            fetch("mumbai", opener, sleep)
        opener.assert_called_once()


if __name__ == "__main__":
    unittest.main()
