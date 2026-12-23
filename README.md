# De GitHub a Google Drive con Airflow

Flujo diario que lee una lista de repositorios en Google Drive, extrae issues y commits con Python dentro de Docker y consolida el histórico en PostgreSQL. El resultado es un CSV con una fila por repositorio activo. El archivo se actualiza en Drive conservando su identificador.

[Modelo y decisiones de diseño](docs/diseno.md) · [Pruebas y diagnóstico](docs/validacion.md) · [DAG](dags/github_drive.py) · [Esquema SQL](src/schema.sql)

## Información de la entrega

- Candidata: Sandra Milena Piña
- Cargo: Ingeniero de Datos
- GitHub: https://github.com/sandramilenapina97
- Fecha: 23 de diciembre de 2026

## Arquitectura

```mermaid
flowchart LR
    config["Drive · repositories.json"] --> plan
    subgraph dag["Airflow · github_drive"]
        plan["Leer configuración"] --> worker["Lanzar extractor Docker"]
        worker --> load["Transformar y cargar"]
        load --> report["Generar CSV"] --> publish["Publicar"]
    end
    api["API REST de GitHub"] --> worker
    worker --> files["Páginas JSON locales"]
    files --> load
    load --> db[("PostgreSQL 16")]
    db -->|Última sincronización| plan
    db -->|Vista summary| report
    publish --> output["Drive · github_summary.csv"]
```

El DAG admite una ejecución activa y dos reintentos por tarea. Antes de leer Drive, un sensor comprueba que no siga activo el contenedor opcional de precarga histórica `cun-inicial`. En una instalación nueva el sensor pasa directamente. El despliegue usa Airflow 2.10.5 en modo standalone con SQLite para metadatos y PostgreSQL para datos de negocio.

## Despliegue local

Entorno probado en Windows con PowerShell, Docker Desktop en modo Linux, Compose, Git y Python 3.12. Ejecutar desde la raíz del proyecto. El puerto local 8080 debe estar libre. El script busca Python 3.12 en el entorno virtual local `.venv`, mediante el lanzador `py -3.12` o en el PATH mediante `python` o `python3`.

### 1. Preparar el entorno y probar sin cuentas externas

```powershell
git clone https://github.com/sandramilenapina97/cun-data-engineering.git
Set-Location cun-data-engineering
if (!(Test-Path .env)) { "DB_PASSWORD=$([guid]::NewGuid().ToString('N'))" | Set-Content .env }
Copy-Item repositories.example.json repositories.json
.\local.ps1 test
docker compose config --quiet
docker compose up -d --build
.\smoke.ps1
```

El primer script instala dependencias locales en `.deps` y crea las carpetas de trabajo. La segunda prueba usa contenedores y datos simulados. Mantener el DAG en pausa hasta configurar las credenciales. El servicio Compose `extractor` comprueba la imagen y termina con código 0. Airflow lanza un contenedor nuevo para cada extracción.

### 2. Configurar GitHub

Crear un repositorio privado con README y habilitar issues. En `repositories.json`, sustituir el propietario de ejemplo por el propio y ajustar el nombre del repositorio. Ejemplo de la estructura utilizada en esta prueba:

```json
{
  "repositories": [
    "pandas-dev/pandas",
    "microsoft/vscode",
    "sandramilenapina97/github-private-test"
  ]
}
```

Generar un [PAT de permisos detallados](https://github.com/settings/personal-access-tokens/new) con lectura de Contents, Issues y Metadata para el repositorio privado. Verificar que permita consultar los dos repositorios públicos. Guardarlo mediante el indicador oculto de PowerShell.

```powershell
.\local.ps1 token
```

### 3. Conectar Google Drive

1. En Google Cloud habilitar [Google Drive API](https://console.cloud.google.com/apis/library/drive.googleapis.com).
2. En Google Auth Platform configurar público externo en pruebas y agregar el correo personal a los usuarios de prueba.
3. Crear un cliente OAuth de escritorio. Descargar su JSON al crearlo y guardarlo como `secrets/client.json`.
4. Ejecutar `.\local.ps1 setup` una vez y autorizar la cuenta personal en el navegador. El alcance `drive.file` permite trabajar con los archivos de la aplicación.
5. Abrir la carpeta **Github ETL** que indica el comando. Comprobar el JSON y el CSV inicial vacío. El proceso guarda los identificadores en `secrets/ids.json` y la autorización en `secrets/token.json`. Repetir setup crea otra carpeta.

Para incorporar otro repositorio, editar el JSON y subir una versión nueva del mismo archivo en Drive mediante **Gestionar versiones**. Conservar el ID. La siguiente ejecución detecta el cambio sin editar Python ni el DAG. Retirar una entrada la excluye del informe y conserva su historial.

### 4. Ejecutar y verificar

Consultar `docker compose logs airflow` en el equipo local para obtener el acceso de standalone. Entrar en [Airflow](http://localhost:8080), activar **github_drive** y revisar la vista Grid. Si no aparece una ejecución programada, iniciar una manual. La primera carga recorre el histórico y puede esperar a que se renueve la cuota de GitHub.

El informe queda en `data/github_summary.csv` y en Drive. Ejemplo con datos de prueba:

```csv
repository,issues,commits
demo/test,1,1
```

Los totales son acumulados. Seguir la [guía de validación](docs/validacion.md) para contrastarlos con SQL. Al finalizar, `docker compose down` conserva el volumen de PostgreSQL. Recrear el contenedor de Airflow puede perder el historial del orquestador y requiere revisar la activación del DAG.

## Seguridad y alcance

El entorno está pensado para una estación local de confianza. El socket Docker da acceso privilegiado al motor. No exponer Airflow a internet. Restringir el acceso a `secrets/`, `.env` y `data/`, que contienen credenciales o datos locales. Git excluye estas rutas. El informe contiene nombres de repositorios privados y debe compartirse solo con destinatarios autorizados.
