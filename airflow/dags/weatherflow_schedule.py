"""Schedule repeated captures through a pre-deployed Databricks job."""
import pendulum
from airflow import DAG
from airflow.providers.databricks.operators.databricks import DatabricksRunNowOperator

with DAG(
    dag_id="weatherflow_hourly_capture",
    start_date=pendulum.datetime(2026, 1, 1, tz="UTC"),
    schedule="0 * * * *",
    catchup=False,
    max_active_runs=1,
    render_template_as_native_obj=True,
) as dag:
    DatabricksRunNowOperator(
        task_id="refresh_forecasts",
        databricks_conn_id="databricks_default",
        json={
            "job_id": "{{ var.value.weatherflow_databricks_job_id | int }}",
            "notebook_params": {"mode": "live"},
        },
    )
