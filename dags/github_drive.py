from datetime import datetime, timedelta, timezone

from airflow import DAG
from airflow.operators.python import PythonOperator
from airflow.sensors.python import PythonSensor
from pipeline import configure, load, report, publish


def initial_worker_idle():
    """Avoid concurrent writes during the optional historical prefetch."""
    import docker
    with_client = docker.from_env()
    try:
        return not with_client.containers.list(filters={"name": "^/cun-inicial$"})
    finally:
        with_client.close()


def launch():
    import docker
    import socket
    from docker.types import Mount
    client = docker.from_env(timeout=120)
    parent = client.containers.get(socket.gethostname())
    paths = {m["Destination"]: m["Source"] for m in parent.attrs["Mounts"]}
    worker = client.containers.run(
        "cun-extractor:local", detach=True,
        mounts=[Mount("/data", paths["/data"], type="bind"),
                Mount("/secrets/github.txt", paths["/secrets"] + "/github.txt", type="bind", read_only=True)])
    try:
        for line in worker.logs(stream=True, follow=True):
            print(line.decode().strip(), flush=True)
        if worker.wait()["StatusCode"]:
            raise RuntimeError("Falló la extracción")
    finally:
        worker.remove(force=True)


with DAG("github_drive", start_date=datetime(2025, 1, 1, tzinfo=timezone.utc),
         schedule="@daily", catchup=False, max_active_runs=1,
         default_args={"retries": 2, "retry_delay": timedelta(minutes=2)}) as dag:
    ready = PythonSensor(task_id="esperar_extraccion_previa", python_callable=initial_worker_idle,
                         mode="reschedule", poke_interval=60, timeout=86400)
    tasks = [PythonOperator(task_id=name, python_callable=fn) for name, fn in [
        ("configuracion_drive", configure), ("extraccion_docker", launch),
        ("carga_postgres", load), ("reporte_csv", report), ("publicacion_drive", publish)]]
    ready >> tasks[0]
    for previous, following in zip(tasks, tasks[1:]):
        previous >> following
