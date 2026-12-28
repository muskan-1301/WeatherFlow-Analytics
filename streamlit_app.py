"""Interactive preview of the WeatherFlow forecast pipeline."""
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.error import HTTPError

import streamlit as st

from weatherflow import CITIES, fetch, preview, publish, read_landing, sample

SAMPLE = "Sample revisions"
LIVE = "Live forecast"


@st.cache_data(ttl=600, show_spinner=False)
def run_pipeline(mode, city):
    with TemporaryDirectory(prefix="weatherflow-") as folder:
        landing = Path(folder)
        captured_at = datetime.now(timezone.utc)
        if mode == SAMPLE:
            sample(landing)
        else:
            publish(landing, city, fetch(city), captured_at)
        _, captures, readings = read_landing(landing)
        return len(captures), len(readings), preview(landing), captured_at


st.set_page_config(page_title="WeatherFlow Analytics", page_icon="🌦️")
st.title("WeatherFlow Analytics")
st.write("Daily summaries from hourly forecast captures, with coverage shown in UTC.")

mode = st.radio("Data source", [SAMPLE, LIVE], horizontal=True)
city = "chandigarh"
effective_mode = mode
if mode == LIVE:
    city = st.selectbox("City", list(CITIES), format_func=lambda key: CITIES[key][0])
    st.caption("Forecast data from [Open-Meteo](https://open-meteo.com/).")
    if st.button("Fetch forecast", type="primary"):
        try:
            with st.spinner("Fetching forecast…"):
                st.session_state[f"live_{city}"] = run_pipeline(LIVE, city)
            st.session_state.pop(f"failure_{city}", None)
        except (OSError, ValueError) as error:
            limited = isinstance(error, HTTPError) and error.code == 429
            st.session_state[f"failure_{city}"] = (
                "Open-Meteo is rate-limiting live requests." if limited
                else "The live forecast could not be retrieved."
            )

    result = st.session_state.get(f"live_{city}")
    failure = st.session_state.get(f"failure_{city}")
    if result is None:
        effective_mode = SAMPLE
        if failure:
            st.warning(f"{failure} Showing synthetic Chandigarh sample data below.")
        else:
            st.info("Fetch the live forecast above. The Chandigarh sample is shown below.")
    elif failure:
        st.warning(f"{failure} Showing the last successful forecast for this session.")
else:
    result = None

if effective_mode == SAMPLE:
    result = run_pipeline(SAMPLE, "chandigarh")
    st.subheader("Chandigarh sample")
    st.caption("Synthetic inputs with overlapping forecast hours.")
else:
    st.subheader(f"{CITIES[city][0]} forecast")
    st.caption(f"Fetched {result[3]:%d %b %Y at %H:%M UTC}.")

captures, raw_hours, daily, _ = result
a, b, c = st.columns(3)
a.metric("Captures", captures)
b.metric("Raw forecast rows", raw_hours)
c.metric("Distinct city-hours", sum(row["forecast_hours"] for row in daily))
st.subheader("Daily forecast summary")
st.dataframe(daily, hide_index=True)
st.caption("A daily rain total requires 24 hours with precipitation values.")
st.caption("This dashboard runs the project's SQLite preview pipeline.")
