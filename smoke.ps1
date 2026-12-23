$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$run = "data/check-" + [guid]::NewGuid().ToString("N")
New-Item -Type Directory "$run/work", "$run/mock" -Force | Out-Null
"demo" | Set-Content "$run/mock/github.txt"
"test" | Set-Content "$run/work/smoke.flag"
docker compose run --rm --no-deps -v "./$run/work:/data" -v "./$run/mock:/secrets:ro" -v "./src:/opt/airflow/src:ro" -e PYTHONPATH=/opt/airflow/src:/opt/airflow/dags airflow python /opt/airflow/src/smoke.py
if ($LASTEXITCODE) { throw "Error en prueba de integración" }
