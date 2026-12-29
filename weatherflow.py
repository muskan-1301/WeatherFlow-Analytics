"""Capture, validate and preview hourly weather forecast revisions."""
import argparse
from contextlib import closing
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
import json
import logging
import math
from pathlib import Path
import sqlite3
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import urlopen
from uuid import uuid4

CITIES = {
    "chandigarh": ("Chandigarh", 30.74, 76.79),
    "new-delhi": ("New Delhi", 28.61, 77.21),
    "mumbai": ("Mumbai", 19.08, 72.88),
}
MEASURES = {
    "temperature_2m": "°C",
    "relative_humidity_2m": "%",
    "precipitation": "mm",
}
SQL = Path(__file__).with_name("sql")
STAMP = "%Y%m%dT%H%M%S%fZ"


def decode(raw):
    """Return normalized rows with ISO UTC hour keys and nullable measures."""
    data = json.loads(raw)
    if not isinstance(data, dict) or data.get("utc_offset_seconds") != 0:
        raise ValueError("Expected forecast data with UTC offset zero.")
    hourly, units = data.get("hourly"), data.get("hourly_units")
    if not isinstance(hourly, dict) or not isinstance(units, dict):
        raise ValueError("Expected hourly values and units.")
    if any(units.get(name) != unit for name, unit in MEASURES.items()):
        raise ValueError("Expected °C, percent humidity and mm precipitation.")
    hours = hourly.get("time")
    if not isinstance(hours, list) or not hours:
        raise ValueError("Expected at least one forecast hour.")
    columns = [hourly.get(name) for name in MEASURES]
    if any(not isinstance(column, list) or len(column) != len(hours) for column in columns):
        raise ValueError("Each measure must align with the forecast hours.")
    seen = set()
    rows = []
    for hour, measures in zip(hours, zip(*columns)):
        if not isinstance(hour, str):
            raise ValueError("Forecast hours must be timestamps.")
        stamp = datetime.strptime(hour, "%Y-%m-%dT%H:%M")
        if stamp.strftime("%Y-%m-%dT%H:%M") != hour or stamp.minute or hour in seen:
            raise ValueError("Expected unique whole UTC hours.")
        temperature, humidity, rain = measures
        for value in measures:
            if value is not None and (type(value) not in (float, int) or not math.isfinite(value)):
                raise ValueError("Measures must be finite numbers or null.")
        if humidity is not None and not 0 <= humidity <= 100:
            raise ValueError("Humidity must be between 0 and 100 percent.")
        if rain is not None and rain < 0:
            raise ValueError("Precipitation cannot be negative.")
        seen.add(hour)
        rows.append((hour, *[float(value) if value is not None else None for value in measures]))
    return rows


def retry_delay(header, attempt):
    if not header:
        return 2 ** attempt
    try:
        return max(0, int(header))
    except ValueError:
        try:
            until = parsedate_to_datetime(header)
            return max(0, (until - datetime.now(timezone.utc)).total_seconds())
        except (TypeError, ValueError, OverflowError):
            return 2 ** attempt


def fetch(city, opener=urlopen, sleep=time.sleep, *, attempts=3, timeout=15):
    _, latitude, longitude = CITIES[city]
    query = urlencode({
        "latitude": latitude, "longitude": longitude, "hourly": ",".join(MEASURES),
        "timezone": "UTC", "forecast_days": 2,
    })
    for attempt in range(attempts):
        try:
            with opener(f"https://api.open-meteo.com/v1/forecast?{query}", timeout=timeout) as response:
                raw = response.read()
            decode(raw)
            return raw
        except HTTPError as error:
            header = error.headers.get("Retry-After") if error.headers else None
            error.close()
            if error.code not in {408, 429, 500, 502, 503, 504} or attempt == attempts - 1:
                raise
            delay = retry_delay(header, attempt)
            if delay > 60:
                raise
        except (URLError, TimeoutError, ConnectionError):
            if attempt == attempts - 1:
                raise
            delay = retry_delay(None, attempt)
        logging.warning("Retrying %s after %.1f seconds", city, delay)
        sleep(delay)


def publish(root, city, raw, captured_at, suffix=None):
    """A marker is published after the complete, validated file is closed."""
    decode(raw)
    folder = root / city
    folder.mkdir(parents=True, exist_ok=True)
    stamp = captured_at.astimezone(timezone.utc).strftime(STAMP)
    path = folder / f"{stamp}_{suffix or uuid4().hex}.json"
    with path.open("xb") as output:
        output.write(raw)
    path.with_suffix(".ready").touch()
    return path


def read_landing(root):
    bronze, captures, readings = [], [], []
    for marker in sorted(root.glob("*/*.ready")):
        if marker.parent.name not in CITIES:
            raise ValueError(f"Unknown city folder for {marker}")
        path = marker.with_suffix(".json")
        try:
            stamp = datetime.strptime(path.stem.split("_", 1)[0], STAMP)
            stamp = stamp.replace(tzinfo=timezone.utc).isoformat(timespec="microseconds")
            raw = path.read_bytes()
            rows = decode(raw)
        except (ValueError, OSError) as error:
            raise ValueError(f"Invalid completed capture {path}: {error}") from error
        city = path.parent.name
        key = f"{city}/{path.stem}"
        bronze.append((key, city, stamp, raw.decode("utf-8")))
        captures.append((key, city, stamp))
        readings.extend((key, *row) for row in rows)
    return bronze, captures, readings


def sample(root):
    """Seed two deterministic synthetic captures with overlapping UTC hours."""
    midnight = datetime(2026, 1, 1, tzinfo=timezone.utc)
    for revision in range(2):
        start = revision * 12
        values = list(range(start, 24 + start))
        hourly = {
            "time": [(midnight + timedelta(hours=hour)).strftime("%Y-%m-%dT%H:%M") for hour in values],
            "temperature_2m": [float(12 + hour % 12 + revision) for hour in values],
            "relative_humidity_2m": [float(60 + hour % 5) for hour in values],
            "precipitation": [None if hour == 18 else 0.2 for hour in values],
        }
        raw = json.dumps({"utc_offset_seconds": 0, "hourly_units": MEASURES, "hourly": hourly}).encode()
        folder = root / "chandigarh"
        captured = midnight + timedelta(minutes=revision)
        stem = f"{captured.strftime(STAMP)}_demo"
        path = folder / f"{stem}.json"
        if path.exists():
            if path.read_bytes() != raw:
                raise ValueError(f"Existing sample file differs: {path}")
            path.with_suffix(".ready").touch()
        else:
            publish(root, "chandigarh", raw, captured, suffix="demo")


def preview(root, *, include_hourly=False):
    """Run the SQLite preview and optionally return its selected hourly rows."""
    _, captures, readings = read_landing(root)
    with closing(sqlite3.connect(":memory:")) as db:
        db.row_factory = sqlite3.Row
        db.executescript("""
            CREATE TABLE city_dim (city TEXT PRIMARY KEY, city_name TEXT, latitude REAL, longitude REAL);
            CREATE TABLE silver_capture (capture_id TEXT PRIMARY KEY, city TEXT, captured_at TEXT);
            CREATE TABLE silver_hour (capture_id TEXT, valid_hour TEXT, temp_c REAL, humidity REAL, rain_mm REAL,
                                      PRIMARY KEY (capture_id, valid_hour));
        """)
        db.executemany("INSERT INTO city_dim VALUES (?, ?, ?, ?)", [(city, *info) for city, info in CITIES.items()])
        db.executemany("INSERT INTO silver_capture VALUES (?, ?, ?)", captures)
        db.executemany("INSERT INTO silver_hour VALUES (?, ?, ?, ?, ?)", readings)
        db.execute(f"CREATE VIEW hourly_fact AS {(SQL / 'latest.sql').read_text()}")
        daily = [dict(row) for row in db.execute((SQL / "daily.sql").read_text() + " ORDER BY f.utc_date, f.city")]
        if include_hourly:
            hourly = [dict(row) for row in db.execute("SELECT * FROM hourly_fact ORDER BY valid_hour, city")]
            return daily, hourly
        return daily


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("sample", "live", "replay"))
    parser.add_argument("--landing", type=Path)
    parser.add_argument("--cities", nargs="+", choices=tuple(CITIES), default=list(CITIES))
    args = parser.parse_args()
    root = args.landing or Path("demo_landing" if args.mode == "sample" else "landing")
    logging.basicConfig(level=logging.INFO)
    try:
        if args.mode == "sample":
            sample(root)
        failures = []
        if args.mode == "live":
            for city in dict.fromkeys(args.cities):
                try:
                    raw = fetch(city)
                    publish(root, city, raw, datetime.now(timezone.utc))
                except (OSError, ValueError) as error:
                    failures.append(city)
                    logging.error("%s: %s", city, error)
        print(json.dumps(preview(root), indent=2))
        return int(bool(failures))
    except (OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    raise SystemExit(main())
