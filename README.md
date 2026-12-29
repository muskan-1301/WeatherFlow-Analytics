# WeatherFlow Analytics

**Live demo** · [Open WeatherFlow Analytics](https://appapppy-ck5k8sg6qiwpxmqnsu9b9b.streamlit.app/)

A Saras **Data Pipelines with Databricks and Airflow** course project. It collects hourly forecasts for Chandigarh, New Delhi and Mumbai, keeps each published capture, and reports daily conditions using one revision per city and UTC hour.

The hosted dashboard opens to a labeled synthetic sample. Select **Live forecast**, choose a city, and click **Fetch live forecast** to request Open-Meteo data. Live requests are shared across visitors for 15 minutes. If the provider is unavailable, the dashboard explains the failure and shows a labeled sample or the last successful forecast for that city. The dashboard includes hourly temperature, humidity and rainfall charts, daily summaries, data coverage, and CSV downloads.

## Local demo

Python 3.10+ and its bundled SQLite are enough for the preview and unit tests.

```sh
python -m unittest discover -s tests -v
python weatherflow.py sample
python weatherflow.py replay --landing demo_landing
python weatherflow.py live --cities chandigarh
```

Omit `--cities` in live mode to request all three cities. Live requests use Open-Meteo and need internet access. Sample mode generates two synthetic captures of 24 hours each with 12 overlapping hours. It saves them in `demo_landing`. Live mode defaults to `landing`. Replay reads completed captures without fetching again.

## Pipeline

| Layer | Data and keys |
|---|---|
| Landing | One raw JSON document per capture with a completion marker written after validation and after closing the data file |
| Bronze | Original response JSON, city and capture time by capture ID |
| Silver | Capture metadata by capture ID and measurements by capture ID and forecast hour |
| Gold | An hourly fact keyed by city and UTC hour, plus city and date dimensions and a daily reporting view |

The source timestamp records when a forecast was captured. The forecast timestamp identifies the hour it describes. The SQL ranks revisions by capture time and uses capture ID as a deterministic tie breaker. The same two reporting queries run in local SQLite and in Spark. A daily rain total stays null unless all 24 hourly rain readings are present. Counts for temperature, humidity and rain show coverage separately.

The fetcher retries temporary network errors and selected HTTP failures with bounded backoff. It validates array lengths, unique hours, units and measure ranges before publishing. Existing capture files are treated as immutable. A marked file with invalid data stops the load and identifies the file. The local preview and Databricks job scan retained captures on each run.

## Databricks and Airflow

1. Open the repository in a Databricks Git folder. Run [WeatherFlow.ipynb](WeatherFlow.ipynb) on Unity Catalog-enabled compute with permission to create a schema, managed volume, tables and views. Pick a writable catalog.
2. Choose `sample` for a separate `_sample` schema. Choose `live` to capture fresh forecasts or `replay` to process existing live files. Run one notebook or job at a time for each output schema.
3. For a managed job on serverless jobs compute, authenticate the Databricks CLI, then run `databricks bundle validate --var="catalog=YOUR_CATALOG"` and `databricks bundle deploy --var="catalog=YOUR_CATALOG"`. The bundle locks job concurrency to one. Workspace compute must reach the Open-Meteo endpoint for live mode.
4. For Airflow, install the Databricks provider compatible with your Airflow 2.4+ deployment, copy [weatherflow_schedule.py](airflow/dags/weatherflow_schedule.py) to the DAG directory, configure the `databricks_default` connection and set the `weatherflow_databricks_job_id` Airflow Variable to the deployed job's numeric ID. The DAG triggers the managed notebook hourly in UTC.

## Observed sample results

| UTC date | Distinct forecast hours | High | Low | Valid rain hours | Full-day rain |
|---|---:|---:|---:|---:|---|
| 2026-01-01 | 24 | 24°C | 12°C | 23 | Unavailable |
| 2026-01-02 | 12 | 24°C | 13°C | 12 | Unavailable |

The January dates are labels for synthetic forecasts. The demo collapses 48 raw hourly rows into 36 distinct city-hours. Replaying the sample gives the same report. Local Spark SQL and SQLite produced identical daily rows. The local live CLI also fetched a Chandigarh forecast and produced two daily rows. Databricks Delta table writes and Airflow scheduling still need workspace verification.

## Reference and attribution


Live forecast data comes from [Open-Meteo](https://open-meteo.com/) under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). WeatherFlow reorganizes the data into hourly facts and daily aggregates.

