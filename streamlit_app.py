"""Interactive preview of the WeatherFlow ingestion and reporting pipeline."""
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

import streamlit as st

from weatherflow import CITIES, fetch, preview, publish, read_landing, sample

st.set_page_config(page_title="WeatherFlow Analytics", page_icon="🌦️")
st.title("WeatherFlow Analytics")
st.write("Inspect hourly forecast captures and daily reporting in UTC.")

mode = st.radio("Data source", ["Sample revisions", "Live forecast"], horizontal=True)
if mode == "Sample revisions":
    st.caption("Synthetic Chandigarh data with overlapping forecast hours.")
    city = "chandigarh"
else:
    city = st.selectbox("City", list(CITIES), format_func=lambda key: CITIES[key][0])
    st.caption("Live forecast provided by [Open-Meteo](https://open-meteo.com/).")

@st.cache_data(ttl=600, show_spinner=False)
def run_pipeline(mode, city):
    with TemporaryDirectory(prefix="weatherflow-") as folder:
        landing = Path(folder)
        if mode == "Sample revisions":
            sample(landing)
        else:
            publish(landing, city, fetch(city), datetime.now(timezone.utc))
        _, captures, readings = read_landing(landing)
        return len(captures), len(readings), preview(landing)

try:
    if mode == "Sample revisions" or st.button("Fetch forecast"):
        with st.spinner("Processing forecasts…"):
            captures, raw_hours, daily = run_pipeline(mode, city)
        a, b, c = st.columns(3)
        a.metric("Captures", captures)
        b.metric("Raw forecast rows", raw_hours)
        c.metric("Distinct city-hours", sum(row["forecast_hours"] for row in daily))
        st.subheader("Daily forecast summary")
        st.dataframe(daily, hide_index=True)
        st.caption("A daily rain total requires 24 hours with precipitation values.")
except (OSError, ValueError) as error:
    st.error(f"The forecast could not be processed. {error}")

st.caption("This dashboard runs the project's SQLite preview pipeline.")
