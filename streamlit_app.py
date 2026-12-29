"""WeatherFlow Analytics interactive dashboard."""
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.error import HTTPError

import altair as alt
import pandas as pd
import streamlit as st

from weatherflow import CITIES, fetch, preview, publish, read_landing, sample

SAMPLE = "Sample data"
LIVE = "Live forecast"
CACHE_MINUTES = 15
HOUR_LABELS = {"valid_hour": "Hour (UTC)", "temp_c": "Temperature (°C)", "humidity": "Humidity (%)",
               "rain_mm": "Rainfall (mm)", "captured_at": "Capture time (UTC)", "capture_id": "Capture ID"}
DAILY_LABELS = {"utc_date": "Date (UTC)", "high_c": "High (°C)", "low_c": "Low (°C)",
                "mean_humidity": "Mean humidity (%)", "full_day_rain_mm": "Daily rainfall (mm)",
                "forecast_hours": "Forecast hours", "rain_hours": "Hours with rain data"}


def summarize(landing, provider, captured_at):
    _, captures, readings = read_landing(landing)
    daily, hourly = preview(landing, include_hourly=True)
    return {"provider": provider, "captured_at": captured_at, "captures": len(captures),
            "input_rows": len(readings), "daily": daily, "hourly": hourly}


@st.cache_data(show_spinner=False)
def load_sample():
    with TemporaryDirectory(prefix="weatherflow-sample-") as folder:
        landing = Path(folder)
        sample(landing)
        return summarize(landing, "Synthetic sample", None)


@st.cache_data(ttl=CACHE_MINUTES * 60, show_spinner=False)
def load_live(city):
    """Share forecasts and upstream failure status across visitors for a short window."""
    try:
        raw = fetch(city, attempts=1, timeout=8)
        captured_at = datetime.now(timezone.utc)
        with TemporaryDirectory(prefix="weatherflow-") as folder:
            landing = Path(folder)
            publish(landing, city, raw, captured_at)
            return summarize(landing, "Open-Meteo", captured_at), None
    except HTTPError as error:
        if error.code == 429:
            return None, "Open-Meteo is limiting requests (HTTP 429)."
        return None, f"Open-Meteo returned HTTP {error.code}."
    except OSError:
        return None, "The request to Open-Meteo timed out or could not connect."
    except ValueError:
        return None, "Open-Meteo returned forecast data that the pipeline could not validate."


def export_table(frame, label_map, source, name, slug):
    table = frame[list(label_map)].rename(columns=label_map)
    st.dataframe(table, hide_index=True, width="stretch")
    export = table.assign(Source=source)
    st.download_button(f"Download {name} CSV", export.to_csv(index=False).encode("utf-8"), slug, "text/csv")


def forecast_chart(hourly):
    metric = st.segmented_control("Chart measure", ["Temperature", "Humidity", "Rainfall"],
                                  default="Temperature", selection_mode="single")
    metric = metric or "Temperature"
    field, label, color = {
        "Temperature": ("temp_c", "Temperature (°C)", "#168bc4"),
        "Humidity": ("humidity", "Humidity (%)", "#0b937f"),
        "Rainfall": ("rain_mm", "Rainfall (mm)", "#5975ce"),
    }[metric]
    source = hourly.assign(hour_utc=pd.to_datetime(hourly["valid_hour"], utc=True),
                           hour_label=hourly["valid_hour"].str.replace("T", " ", regex=False))
    base = alt.Chart(source).encode(
        x=alt.X("hour_utc:T", title="Forecast hour (UTC)", scale=alt.Scale(type="utc"),
                axis=alt.Axis(format="%d %b %H:%M", labelAngle=0)),
        y=alt.Y(f"{field}:Q", title=label, scale=alt.Scale(zero=metric != "Temperature")),
        tooltip=[alt.Tooltip("hour_label:N", title="Hour (UTC)"),
                 alt.Tooltip(f"{field}:Q", title=label, format=".1f")],
    )
    chart = base.mark_bar(color=color) if metric == "Rainfall" else base.mark_line(color=color, point=True, invalid="break-paths-show-domains")
    st.altair_chart(chart.properties(height=290), width="stretch")
    if metric == "Rainfall" and hourly["rain_mm"].isna().any():
        st.caption("Missing rainfall readings are left blank.")


st.set_page_config(page_title="WeatherFlow Analytics", page_icon="🌦️", layout="wide")
st.markdown("""
<style>
.block-container { max-width: 1280px; padding-top: 2.6rem; }
h1, h2, h3 { letter-spacing: -.035em; }
[data-testid="stMetric"] {
  padding: .9rem 1rem; min-height: 6.4rem; border-radius: .8rem;
  background: color-mix(in srgb, #258ac0 9%, transparent);
  border: 1px solid color-mix(in srgb, #258ac0 26%, transparent);
}
</style>
""", unsafe_allow_html=True)

st.title("WeatherFlow Analytics")
st.caption("Hourly forecasts, daily summaries, and data coverage in UTC")

with st.container(border=True):
    mode_col, city_col, action_col = st.columns([1.4, 1.2, 1], vertical_alignment="bottom")
    with mode_col:
        mode = st.radio("Data source", [SAMPLE, LIVE], horizontal=True)
    with city_col:
        city = st.selectbox("City", list(CITIES) if mode == LIVE else ["chandigarh"],
                            format_func=lambda key: CITIES[key][0], disabled=mode == SAMPLE)
    with action_col:
        refresh = st.button("Fetch live forecast", type="primary", width="stretch", disabled=mode == SAMPLE)

result = None
failure = None
if mode == LIVE:
    reports = st.session_state.setdefault("live_reports", {})
    failures = st.session_state.setdefault("live_failures", {})
    if refresh:
        with st.spinner(f"Fetching the forecast for {CITIES[city][0]}…"):
            latest, message = load_live(city)
        if latest is not None:
            reports[city] = latest
            failures.pop(city, None)
        else:
            failures[city] = message
    result = reports.get(city)
    failure = failures.get(city)
    if failure and result:
        st.warning(f"{failure} Showing the last successful forecast for {CITIES[city][0]}.")
    elif failure:
        st.warning(f"{failure} Showing synthetic Chandigarh data until a live forecast is available.")
    elif result is None:
        st.info(f"Click **Fetch live forecast** to load {CITIES[city][0]}.")
        st.caption(f"Live source: [Open-Meteo](https://open-meteo.com/). Forecast requests are shared for {CACHE_MINUTES} minutes.")
        st.stop()

if result is None:
    result = load_sample()
city_name = result["daily"][0]["city_name"]
st.header(city_name)
if result["captured_at"]:
    captured = result["captured_at"].strftime("%d %b %Y, %H:%M UTC")
    st.caption(f"Live source: [Open-Meteo](https://open-meteo.com/) · Retrieved {captured} · {CACHE_MINUTES}-minute request cache")
else:
    st.caption("Synthetic sample · Two overlapping revisions from January 2026")

hourly = pd.DataFrame(result["hourly"])
daily = pd.DataFrame(result["daily"])
temperature = hourly["temp_c"].dropna()
humidity = hourly["humidity"].dropna()
first, second, third, fourth = st.columns(4)
first.metric("Highest forecast", f"{temperature.max():.1f} °C" if len(temperature) else "—")
second.metric("Lowest forecast", f"{temperature.min():.1f} °C" if len(temperature) else "—")
third.metric("Mean humidity", f"{humidity.mean():.0f}%" if len(humidity) else "—")
fourth.metric("Forecast hours", len(hourly))

hourly_tab, daily_tab, coverage_tab = st.tabs(["Hourly forecast", "Daily summary", "Data coverage"])
with hourly_tab:
    forecast_chart(hourly)
    with st.expander("View hourly data"):
        export_table(hourly, HOUR_LABELS, result["provider"], "hourly", "weatherflow-hourly.csv")
with daily_tab:
    export_table(daily, DAILY_LABELS, result["provider"], "daily", "weatherflow-daily.csv")
    st.caption("A daily rainfall total requires 24 hourly precipitation readings.")
with coverage_tab:
    a, b, c = st.columns(3)
    a.metric("Forecast captures", result["captures"])
    b.metric("Input hour rows", result["input_rows"])
    c.metric("Revisions removed", result["input_rows"] - len(hourly))
    st.write("The dashboard selects the latest capture for each city and forecast hour.")
    st.dataframe(daily[["utc_date", "forecast_hours", "temperature_hours", "humidity_hours", "rain_hours"]]
                 .rename(columns={"utc_date": "Date (UTC)", "forecast_hours": "Forecast hours",
                                  "temperature_hours": "Temperature readings", "humidity_hours": "Humidity readings",
                                  "rain_hours": "Precipitation readings"}), hide_index=True, width="stretch")
