"""Run from the standalone Airflow container with isolated test mounts."""
import os
from pathlib import Path
from unittest.mock import patch

import docker
import psycopg
from github_drive import dag, launch
import pipeline as p

assert str(p.DATA) == "/data" and (p.DATA / "smoke.flag").is_file()
assert [t.task_id for t in dag.topological_sort()] == [
    "esperar_extraccion_previa", "configuracion_drive", "extraccion_docker", "carga_postgres", "reporte_csv", "publicacion_drive"]
original = docker.models.containers.ContainerCollection.run


def run_fixture(self, image, **kwargs):
    script = "import extract,fixture; extract.get=fixture.fake; extract.extract()"
    return original(self, image, command=["python", "-c", script], **kwargs)


with p.db() as conn:
    conn.execute("CREATE SCHEMA smoke_test")
try:
    os.environ["PGOPTIONS"] = "-c search_path=smoke_test"
    with patch.object(docker.models.containers.ContainerCollection, "run", run_fixture):
        for _ in range(2):
            p.plan(["demo/test"])
            launch()
            p.load()
            p.report()
            assert (p.DATA / "github_summary.csv").read_text().splitlines()[1] == "demo/test,1,1"
    with p.db() as conn:
        assert conn.execute("SELECT state FROM issues").fetchone() == ("closed",)
    print("OK: DAG, Docker, PostgreSQL, CSV")
finally:
    with p.db() as conn:
        conn.execute("DROP SCHEMA smoke_test CASCADE")
