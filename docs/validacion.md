# Validación y diagnóstico

## Pruebas reproducibles

| Comando desde PowerShell | Componentes reales | Resultado esperado |
|---|---|---|
| `.\local.ps1 test` | Python y PostgreSQL temporal | Dos ciclos, cada uno con carga repetida, un issue y un commit, cambio de abierto a cerrado |
| `.\smoke.ps1` | Grafo de Airflow, contenedor de extracción, PostgreSQL y CSV | Mensaje OK y una fila demo/test,1,1 en cada ciclo |
| `docker compose exec airflow airflow dags list-import-errors` | Importación de DAG | Sin errores |

Las dos primeras pruebas usan la [respuesta simulada](../src/fixture.py). Incluye un pull request para verificar su exclusión. La prueba de Docker ejecuta funciones de las tareas con montajes aislados y un esquema temporal llamado smoke_test. No prueba el programador ni las APIs externas. Ejecutarla una vez a la vez.

## Aceptación con servicios reales

1. Esperar el éxito de las seis tareas de github_drive. En Grid, comprobar que la hora de publicación corresponde a la ejecución evaluada.
2. Descargar github_summary.csv desde Drive y contrastar con el archivo local y la consulta siguiente. La vista incluye también repositorios retirados, por lo que se deben comparar los activos del JSON.
3. En el repositorio privado crear un issue y un commit en la rama predeterminada. Ejecutar el DAG y verificar que ambos contadores del privado aumenten en uno.
4. Cerrar el issue y repetir. Comprobar que cambió state sin aumentar el total de issues. Sin nuevos cambios, el repositorio privado conserva los mismos conteos. Los proyectos públicos pueden cambiar entre ejecuciones.
5. Para comprobar configuración dinámica, añadir un repositorio pequeño al JSON de Drive manteniendo el identificador. Confirmar que la siguiente ejecución incorpora una fila.

```powershell
docker compose exec postgres psql -U pipeline -d github
```

```sql
SELECT s.*, r.synced_at
FROM summary s JOIN repositories r ON r.name = s.repository
ORDER BY s.repository;

SELECT r.name, i.number, i.state, i.updated_at
FROM issues i JOIN repositories r ON r.id = i.repo_id
WHERE r.name LIKE '%/github-private-test'
ORDER BY i.updated_at DESC LIMIT 5;

-- Ambas consultas deben devolver cero filas.
SELECT repo_id, number, count(*) FROM issues
GROUP BY repo_id, number HAVING count(*) > 1;
SELECT repo_id, sha, count(*) FROM commits
GROUP BY repo_id, sha HAVING count(*) > 1;
```

Salir con `\q`. Comparar los archivos si la copia descargada está en Descargas.

```powershell
Get-FileHash .\data\github_summary.csv, "$HOME\Downloads\github_summary.csv"
```

## Cómo interpretar los fallos

| Señal | Comprobación |
|---|---|
| Sensor en up_for_reschedule | Consultar `docker logs --tail 10 cun-inicial` si hay una precarga activa. El sensor vuelve a consultar cada minuto. |
| Extractor de Compose en Exited (0) | Es la validación de imagen. Revisar la tarea extraccion_docker para la extracción real. |
| GitHub 401 o 404 | Revisar vigencia del PAT, nombre exacto y acceso al repositorio privado. |
| GitHub 403 o 429 | Revisar cuota y permisos. Si hay espera por cuota, conservar los archivos de avance. |
| Error de acceso al socket | Revisar el grupo propietario del socket y definir DOCKER_GID en .env si corresponde. |
| Drive rechaza la autorización | Verificar cuenta de prueba, proyecto OAuth y vigencia del token. Si se repite setup, usar los nuevos identificadores. |
| CSV vacío | El archivo se crea vacío al autorizar. Verificar que carga_postgres, reporte_csv y publicacion_drive hayan terminado correctamente. |

No lanzar `.\local.ps1 run` al mismo tiempo que el DAG. Ese modo alternativo utiliza otra base de datos y comparte archivos locales y destino de Drive.

## Interrupción de una descarga

Con las dependencias de local.ps1 instaladas, ejecutar en PowerShell desde la raíz:

```powershell
$env:PYTHONPATH = "$PWD\.deps"
python src/test_recovery.py
```

La prueba usa una carpeta temporal. Simula un archivo incompleto, una interrupción después de guardar el cursor y una segunda ejecución. También valida enlaces, páginas vacías y la recuperación de commits de la versión anterior.

Para reintentar, conservar data/ y la marca SQL. El extractor valida el destino del enlace antes de reutilizarlo con el PAT. Si una ejecución antigua solo guardó el número de página, se conservan las páginas históricas completas disponibles. En issues ordenados por creación, la recuperación consulta desde un segundo antes de la última creación conocida y descarta filas anteriores a ese límite. GitHub filtra por actualización, así que puede devolver registros antiguos y alargar la recuperación. En commits antiguos se solapan hasta dos páginas. PostgreSQL consolida repeticiones por clave. No iniciar un segundo escritor sobre la misma carpeta.

## Resultados observados el 23 de diciembre de 2026

Las tres ejecuciones del DAG terminaron en success. Horas de Colombia.

| Fin | Ejecución | Issues del repositorio de control | Commits | Estado del issue |
|---|---|---:|---:|---|
| 10:55:48 | Histórica | 0 | 1 | Sin issue |
| 10:56:47 | prueba_incremental_alta | 1 | 2 | open |
| 10:57:14 | prueba_incremental_cierre | 1 | 2 | closed |

En la primera carga se compararon los totales de claves distintas de las páginas descargadas con PostgreSQL. Se registraron 28.808 issues y 40.184 commits de Pandas, y 261.624 issues y 174.278 commits de VS Code. Son datos del corte procesado, no una instantánea simultánea de GitHub.

En cada ejecución se verificaron las claves compuestas sin duplicados, los conteos de la vista contra el CSV local y la igualdad byte a byte con el archivo descargado de Drive. El cierre del issue actualizó la fila y conservó el contenido del CSV de la ejecución anterior.

La precarga encontró un HTTP 429 en commits. Airflow recuperó las páginas completas con solapamiento. El extractor contempla espera progresiva cuando el 429 no especifica un intervalo. La primera carga SQL rechazó un carácter NUL en un título. Se retiró ese carácter al cargar, conservando la página original, y la tarea terminó en el segundo intento.
