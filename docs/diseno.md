# Modelo y decisiones de diseño

## Grano y relaciones

```mermaid
erDiagram
    repositories ||--o{ issues : contiene
    repositories ||--o{ commits : contiene
    authors o|--o{ issues : abre
    authors o|--o{ commits : escribe
    repositories {
        bigint id PK
        text name UK
        timestamptz synced_at
    }
    authors {
        bigint id PK
        text login
    }
    issues {
        bigint repo_id PK,FK
        bigint number PK
        bigint author_id FK
        text title
        text state
        timestamptz created_at
        timestamptz updated_at
    }
    commits {
        bigint repo_id PK,FK
        text sha PK
        bigint author_id FK
        timestamptz committed_at
        text message
    }
```

| Relación | Qué representa una fila | Decisión |
|---|---|---|
| repositories | Un repositorio según su ID de GitHub | Nombre normalizado en minúsculas y última marca confirmada |
| authors | Una cuenta de GitHub | El login se actualiza y el ID conserva la relación |
| issues | Un número de issue dentro de un repositorio | Conserva el estado más reciente recibido |
| commits | Un SHA dentro de un repositorio | Un mismo SHA puede existir en varios repositorios |
| summary | Totales de un repositorio | Subconsultas independientes evitan multiplicar conteos al combinar dos relaciones de uno a muchos |

Los autores pueden ser nulos cuando GitHub no devuelve una cuenta asociada. Las marcas temporales usan zona horaria. Consultar el [DDL](../src/schema.sql) para tipos y restricciones.

## Recorrido de una ejecución

1. **Planificación.** El JSON debe contener una lista no vacía de nombres propietario/repositorio. Se eliminan duplicados por nombre normalizado y se consulta la marca SQL de cada entrada.
2. **Extracción.** Sin marca se solicitan todas las páginas de 100 elementos. Los issues incluyen abiertos y cerrados y excluyen registros con el campo pull_request. Los commits corresponden al historial alcanzable desde la rama predeterminada. La API devuelve el enlace a la página siguiente.
3. **Incremental.** El parámetro since usa la marca anterior menos diez minutos. Esto vuelve a leer una ventana pequeña para cubrir cambios cercanos al corte. Un issue antiguo que cambia de estado puede reaparecer. La marca nueva se toma antes de extraer cada repositorio.
4. **Recuperación.** El extractor escribe cada página mediante un archivo temporal y reemplazo atómico. Después guarda el enlace next de GitHub junto al número de páginas confirmadas. Una interrupción entre ambas escrituras puede repetir la última página. Si coinciden ID y marca anterior, el reintento aprovecha el trabajo guardado. Un repositorio nuevo comienza sin marca. Los límites de cuota respetan los encabezados de espera y los errores transitorios tienen reintentos.
5. **Transacción.** Se cargan tablas temporales por COPY. Los issues se deduplican por número y fecha de actualización. Los conflictos de commits se ignoran. La marca y ambas entidades se confirman en la misma transacción por repositorio. Si falla el segundo repositorio, el primero puede estar confirmado y el segundo conserva su marca previa.
6. **Publicación.** Se consulta summary para los repositorios del plan y se verifica el número de filas. El CSV reemplaza el contenido del mismo archivo de Drive. Si falla solo la publicación, puede reintentarse esa tarea con el CSV ya generado.

## Límites y mejoras

- Un commit antiguo incorporado después a la rama predeterminada puede quedar fuera de la ventana. Una reconciliación periódica completa reduciría este riesgo. No se enumeran ramas sin fusionar.
- La paginación sobre fuentes activas puede desplazarse durante la lectura. Se deduplican registros, pero la API no ofrece aquí una instantánea transaccional.
- La carga conserva registros históricos. Los borrados en GitHub no se propagan. El conteo mide datos almacenados y puede diferir del inventario actual.
- El diseño local procesa secuencialmente. Para producción convendría aislar el motor Docker, gestionar secretos externamente y persistir metadatos de Airflow y auditoría por ejecución.
