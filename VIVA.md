# WeatherFlow Analytics viva notes

## 30-second explanation

“WeatherFlow collects hourly forecasts and keeps each version. A later forecast can change the prediction for the same city and hour. Bronze saves the original response. Silver turns each capture into hourly rows. Gold chooses the latest revision for each city and hour and uses it to report daily conditions. Airflow can schedule the Databricks job.”

## Questions you can expect

**What is the difference between capture time and forecast time?** Capture time is when the project received the file. Forecast time is the hour the weather prediction describes. Two captures can give different values for the same forecast hour.

**How do you avoid double counting?** A SQL window function groups by city and forecast hour and ranks the capture timestamps newest first. The report uses the row ranked first. Silver still has the older versions.

**Why use a completion marker?** The writer creates the marker after validating and closing the JSON file. The loader only reads JSON files with a marker, so interrupted writes are skipped.

**What does a blank daily rain number mean?** The forecast has fewer than 24 valid hourly rain readings for that UTC day. A displayed zero means that 24 valid readings add up to zero.

**What is idempotency here?** Running replay twice on the same captures gives the same report. The table keys also keep the same capture and forecast-hour records from being inserted repeatedly.

**What was tested?** Six tests covered local ingestion and reporting, including retries, overlapping captures and missing rain. The demo read 48 raw rows and summarized 36 distinct city-hours. A live local capture also worked for Chandigarh. The Databricks job and the Airflow schedule were configured in source for a workspace run.

**What did you use as a reference?** Hridayjit Nanda's project and sample report supplied the assignment scope. This implementation was created with AI assistance and uses original code and demo data.

## Demo in one minute

1. Run `python weatherflow.py sample` and show the two UTC dates.
2. Explain why 24 hours plus 24 hours minus 12 overlapping hours leaves 36 distinct hours.
3. Point out the 23 valid rain readings on day one and its missing full-day rain total.
4. Run `python weatherflow.py replay --landing demo_landing` and show that the numbers stay the same.
