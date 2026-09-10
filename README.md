# Office Workflow Tracker (OWT)

> Sistema de seguimiento de trámites con control de permisos por rol/sector,
> auditoría de cambios, comentarios y tablero de estadísticas.

Aplicación monolítica: backend FastAPI + frontend HTML/JS vanilla (servido como estáticos por la propia API) + PostgreSQL. Interfaz visible en el frontend como **SEG - Gestión de Procesos**.

---

## Tabla de contenidos

1. [Stack](#1-stack)
2. [Arquitectura](#2-arquitectura)
3. [Inicio rápido (Docker)](#3-inicio-rápido-docker)
4. [Desarrollo local sin Docker](#4-desarrollo-local-sin-docker)
5. [Estructura del proyecto](#5-estructura-del-proyecto)
6. [Modelo de datos](#6-modelo-de-datos)
7. [Roles y permisos](#7-roles-y-permisos)
8. [Referencia de la API](#8-referencia-de-la-api)
9. [Usuarios de prueba](#9-usuarios-de-prueba)
10. [Configuración (.env)](#10-configuración-env)
11. [Scripts utilitarios](#11-scripts-utilitarios)
12. [Limitaciones / Roadmap](#12-limitaciones--roadmap)

---

## 1. Stack

| Capa | Tecnología |
|---|---|
| Backend | FastAPI, Uvicorn |
| ORM | SQLAlchemy 2.0 (estilo `Mapped`/`mapped_column`) |
| Validación | Pydantic v2 + pydantic-settings |
| Auth | python-jose (JWT HS256) + passlib/bcrypt |
| DB driver | psycopg2-binary |
| Base de datos | PostgreSQL 15 |
| Frontend | HTML + JS vanilla + Chart.js 4.4 |
| Empaquetado | Docker (imagen `python:3.11-slim`) |
| Orquestación | Docker Compose (base + override) |

---

## 2. Arquitectura

```
+-------------------+        HTTP        +-------------------+        TCP        +-------------------+
|   Navegador       |  ----------------> |  FastAPI (8000)   |  ---------------> |  PostgreSQL (5432)|
|  HTML/JS/Chart.js |                    |  Uvicorn + API    |                   |  DB: owt_db       |
+-------------------+                    |  /static/*        |                   +-------------------+
                                         +-------------------+
```

- El frontend es una SPA-like servida por la propia FastAPI desde `/static`.
- La API expone endpoints bajo `/api/auth` y `/api/procedures`.
- En Docker, `app` y `db` comparten una red; `app` conecta a `db:5432`.
- El servicio `migrate` crea las tablas e índices para instalaciones nuevas y existentes antes de arrancar API y worker. Ver [listado y exportación](#13-listado-y-exportación).

---

## 3. Inicio rápido (Docker)

Requisito: Docker Desktop (o Docker Engine + Compose V2).

### Modo desarrollo (con hot-reload)

`docker compose up` aplica automáticamente `docker-compose.yml` + `docker-compose.override.yml`, montando el código local y activando `--reload`:

```powershell
docker compose up
```

- App: http://localhost:8000
- DB: `localhost:5433`
- Guardás archivos en tu editor → reload automático.

### Modo producción / despliegue en otra PC

Imagen autocontenida (sin montar código):

```powershell
docker compose -f docker-compose.yml up -d --build
```

### Inicializar datos seed (idempotente)

```powershell
docker compose exec app python init_db.py
```

Crea admin, 2 trabajadores y 4 sectores. No duplica datos si ya existen.

### Logs y parada

```powershell
docker compose logs -f app         # seguir logs de la app
docker compose down                # parar y borrar contenedores
docker compose down -v             # parar + borrar volumen (borra datos de DB)
```

---

## 4. Desarrollo local sin Docker

Útil si vas a debuguear con un Postgres local o no querés levantar contenedores.

### Requisitos

- Python 3.11+
- PostgreSQL accesible (local o remoto)

### Pasos (PowerShell)

```powershell
# 1. Entorno virtual
python -m venv .venv
.\.venv\Scripts\activate

# 2. Dependencias
pip install -r requirements.txt

# 3. Postgres: crear DB owt_db y usuario admin
#    Ejemplo con psql:
#      CREATE USER admin WITH PASSWORD 'admin123';
#      CREATE DATABASE owt_db OWNER admin;

# 4. Variables de entorno (ajusta host/puerto si tu Postgres no está en 127.0.0.1:5433)
$env:DATABASE_URL = "postgresql://admin:admin123@127.0.0.1:5433/owt_db"

# 5. Migrar y arrancar
python -m app.migrate
$env:EXPORT_DIR = "$PWD/exports"
uvicorn main:app --reload
# En otra terminal, con DATABASE_URL y EXPORT_DIR iguales:
# python -m app.export_worker
```

- App: http://localhost:8000
- Docs interactivas: http://localhost:8000/docs (Swagger) y http://localhost:8000/redoc

### Seed local

```powershell
python init_db.py
```

---

## 5. Estructura del proyecto

```
GestorTramites/
├── main.py                      # Entry point FastAPI, monta routers y /static
├── requirements.txt             # Dependencias Python
├── init_db.py                   # Script seed (admin, sectores, trabajadores)
├── db_test.py                   # Test de conexión a la DB (no entra en Docker)
├── fix_db.py                    # Fix puntual de enums (no entra en Docker)
├── update_db.py                 # Script utilitario (no entra en Docker)
│
├── app/
│   ├── db.py                    # Engine SQLAlchemy + SessionLocal + get_db()
│   ├── core/
│   │   ├── config.py            # Settings (pydantic-settings, lee .env)
│   │   └── security.py          # Hash/verify bcrypt + JWT create_access_token
│   ├── models/
│   │   └── models.py            # ORM: User, Sector, Procedure, Log, Comment, View
│   ├── schemas/                 # Pydantic schemas (request/response)
│   │   ├── user.py
│   │   ├── procedure.py
│   │   └── token.py
│   └── api/
│       ├── deps.py              # get_current_user, check_role (dependencias Auth)
│       ├── auth.py              # /api/auth/*  (login, users, sectors)
│       └── procedures.py        # /api/procedures/*  (CRUD, stats, comments)
│
├── static/
│   ├── index.html               # SPA-like (login + dashboard con tabs)
│   └── style.css
│
├── Dockerfile                   # Imagen python:3.11-slim + curl (healthcheck)
├── docker-compose.yml           # Base (prod-like)
├── docker-compose.override.yml  # Dev (volumen + --reload)
├── .dockerignore
└── .env.example                 # Plantilla de variables
```

---

## 6. Modelo de datos

```
+-----------+       +---------+       +-----------------+
|  Sector   |1-----*|  User   |       |  Procedure      |
+-----------+       +---------+       +-----------------+
| id (PK)   |       | id (PK) |       | id (PK)         |
| name      |       | username|       | title           |
+-----------+       | pass    |       | description     |
       ^            | role    |       | status (enum)   |
       |            | sector--+----->*| priority(enum)  |
       |            +---------+       | creator_id (FK) |
       |                 ^            | assigned_id(FK) |
       |                 |            | sector_id (FK)--+
       +-----------------+            | partido, partida |
                                      | created_at       |
                                      | updated_at       |
                                      | finished_at      |
                                      +-----------------+
                                            |1
                                            |
                                            |*
                                      +-----------------+
                                      | ProcedureLog    |  auditoría de cambios de estado
                                      +-----------------+
                                      | id (PK)         |
                                      | procedure_id FK |
                                      | old_status      |
                                      | new_status      |
                                      | changed_by_idFK |
                                      | timestamp       |
                                      +-----------------+

                                      +-----------------+
                                      | Comment         |  comentarios por trámite
                                      +-----------------+
                                      | id (PK)         |
                                      | procedure_id FK |
                                      | user_id (FK)    |
                                      | text            |
                                      | created_at      |
                                      +-----------------+

                                      +-----------------+
                                      | ProcedureView   |  última vista por usuario
                                      +-----------------+  (para badge de no-leídos)
                                      | id (PK)         |
                                      | user_id (FK)    |
                                      | procedure_id FK |
                                      | last_viewed_at  |
                                      +-----------------+
                                      UNIQUE(user_id, procedure_id)
```

### Enums

- **`Role`** (jerárquico, entero): `GESTOR=0`, `SECTOR_MANAGER=1`, `CHIEF=2`, `ADMIN=3`
- **`ProcedureStatus`**: `Pendiente`, `En Proceso`, `Detenido`, `Finalizado`
- **`ProcedurePriority`**: `NORMAL`, `ALTA`

---

## 7. Roles y permisos

| Acción | GESTOR | SECTOR_MANAGER | CHIEF | ADMIN |
|---|:---:|:---:|:---:|:---:|
| Ver trámites (scope) | solo propios | su sector | todos | todos |
| Crear trámite | ✓ (auto-asignado) | ✓ (su sector) | ✓ | ✓ |
| Cambiar estado | propios | su sector | todos | todos |
| Reasignar trámite | ✗ | su sector | ✓ | ✓ |
| Asignar prioridad ALTA | ✗ | ✗ | ✓ | ✓ |
| Eliminar trámite | ✗ | su sector | ✓ | ✓ |
| Ver tablero / stats | scope propio | scope sector | scope global | scope global |
| Crear/Editar/Eliminar usuarios | ✗ | ✗ | ✗ | ✓ |
| Crear/Editar/Eliminar sectores | ✗ | ✗ | ✗ | ✓ |

Implementación: ver helpers `is_admin`, `is_chief`, `is_sector_manager`, `is_gestor`, `can_view_all_groups`, `can_assign_procedures`, `can_set_high_priority` en `app/api/procedures.py:16-41`, y `_query_visible_users` en `app/api/auth.py:24-34`.

---

## 8. Referencia de la API

Todas las rutas (excepto `/login`) requieren header `Authorization: Bearer <JWT>` obtenido del login.

### Auth (`/api/auth`)

| Método | Path | Descripción | Rol mínimo |
|---|---|---|---|
| POST | `/api/auth/login` | Login OAuth2 (form `username`+`password`) → devuelve JWT | — |
| GET | `/api/auth/me` | Usuario actual | cualquiera |
| GET | `/api/auth/users` | Listar usuarios (scope por rol) | cualquiera |
| POST | `/api/auth/signup` | Crear usuario | ADMIN |
| POST | `/api/auth/users` | Crear usuario (alias admin) | ADMIN |
| PATCH | `/api/auth/users/{id}` | Actualizar usuario (rol, password, sector) | ADMIN |
| DELETE | `/api/auth/users/{id}` | Eliminar usuario (no a sí mismo) | ADMIN |
| GET | `/api/auth/sectors` | Listar sectores | cualquiera |
| POST | `/api/auth/sectors` | Crear sector | ADMIN |
| PATCH | `/api/auth/sectors/{id}` | Actualizar sector | ADMIN |
| DELETE | `/api/auth/sectors/{id}` | Eliminar sector (sin usuarios/trámites asociados) | ADMIN |

### Procedures (`/api/procedures`)

| Método | Path | Descripción | Rol / Scope |
|---|---|---|---|
| GET | `/api/procedures/stats?period=30&sector_id=` | Estadísticas (counts, stock diario, iniciados/finalizados por día, avg resolución) | cualquiera (con scope) |
| GET | `/api/procedures/?limit=50&cursor=` | Página `{items,next_cursor}`, sin descripción, con `unread_count` | cualquiera (con scope) |
| GET | `/api/procedures/{id}/detail` | Detalle con descripción, sin historial | cualquiera (con scope) |
| GET | `/api/procedures/{id}/tracking` | Seguimiento: logs + comentarios de un trámite | cualquiera (con scope) |
| POST | `/api/procedures/{id}/read` | Marcar trámite como leído (actualiza `ProcedureView`) | cualquiera |
| POST | `/api/procedures/` | Crear trámite | cualquiera (gestor se auto-asigna) |
| PATCH | `/api/procedures/{id}` | Actualizar estado / prioridad / asignación / título / descripción | con scope + reglas |
| POST | `/api/procedures/{id}/comments` | Agregar comentario | con scope |
| DELETE | `/api/procedures/{id}` | Eliminar trámite | SECTOR_MANAGER+ |

**Swagger interactivo:** http://localhost:8000/docs
**ReDoc:** http://localhost:8000/redoc

---

## 9. Usuarios de prueba

Tras ejecutar `init_db.py`:

| Usuario | Password | Rol | Sector |
|---|---|---|---|
| `admin` | `admin123` | ADMIN | — |
| `trabajador1` | `user123` | GESTOR | Sector A |
| `trabajador2` | `user123` | GESTOR | Sector A |

Sectores creados: **Sector A**, **Sector B**, **Sector C**, **Sector D**.

> Advertencia: estos datos son solo para desarrollo. En producción, cambiar contraseñas y generar un `SECRET_KEY` seguro.

---

## 10. Configuración (.env)

Todas las variables tienen defaults y son opcionales. Copia `.env.example` a `.env` para sobreescribirlas:

| Variable | Default | Descripción |
|---|---|---|
| `POSTGRES_USER` | `admin` | Usuario de Postgres (lo crea el contenedor en primer init) |
| `POSTGRES_PASSWORD` | `admin123` | Password de Postgres |
| `POSTGRES_DB` | `owt_db` | DB que se crea en primer init del volumen |
| `SECRET_KEY` | `super-secret-key-change-me-in-production` | Clave de firma JWT — **cambiar en producción** |
| `ALGORITHM` | `HS256` | Algoritmo JWT |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `480` | Expiración del token (8 horas) |

Generar un `SECRET_KEY` seguro:

```powershell
python -c "import secrets; print(secrets.token_hex(32))"
```

---

## 11. Scripts utilitarios

Estos scripts viven en el repo pero **no se copian a la imagen Docker** (están en `.dockerignore`). Se usan en desarrollo local:

| Script | Uso |
|---|---|
| `init_db.py` | Seed de admin, sectores y trabajadores. Idempotente. También funciona dentro del contenedor: `docker compose exec app python init_db.py` |
| `db_test.py` | Test rápido de conexión a la DB con los parámetros de `settings.DATABASE_URL` |
| `fix_db.py` | Fix puntual: normaliza valores de `priority` a mayúsculas y cambia el default de la columna |
| `update_db.py` | Script utilitario de migración puntual |

---

## 12. Limitaciones / Roadmap

- **Migración específica:** `python -m app.migrate` instala las tablas de exportación e índices de esta versión; no sustituye un historial general de migraciones para futuros cambios de columnas.
- **`SECRET_KEY` con default inseguro:** hardcoded como fallback en `app/core/config.py`. Debe sobreescribirse vía `.env` en cualquier entorno no local.
- **Frontend monolítico:** `static/index.html` tiene ~1800 líneas (HTML+CSS+JS). Si la complejidad sigue creciendo, conviene modularizar o pasar a un framework.
- **Tablero fuera de alcance:** `/stats` mantiene el cálculo actual de stock diario en memoria. La escalabilidad del listado/exportación no implica que el tablero esté optimizado para un millón de registros.
- **Sin HTTPS:** la app sirve HTTP plano en el puerto 8000. Para exposición a internet, poner un reverse proxy (Caddy, Nginx, Traefik) delante.
- **`passlib` 1.7.4 + `bcrypt` 5.x:** incompatibilidad conocida. Por eso `requirements.txt` pinnear `bcrypt<4.1`. Migración futura: pasar a `pwdlib` o usar `bcrypt` directo.

Ver `.notes/improvement_suggestions.md` para un análisis más detallado de mejoras propuestas.

## 13. Listado y exportación

El listado ordena por `created_at DESC, id DESC`, con cursor, 50 registros por defecto y máximo 100. No usa `OFFSET` ni calcula un total global. Anterior conserva los cursores visitados; cambiar filtros, vista o tamaño vuelve a la primera página y vacía la selección. La selección y las acciones abarcan sólo la página visible. El listado es vivo, no un snapshot entre páginas: inserciones nuevas aparecen al actualizar; cambios de filtros/permisos pueden cambiar las páginas anteriores.

Filtros compartidos por listado y CSV: `title` y `assigned` (subcadena literal sin distinguir mayúsculas), `sector_id`, `statuses` repetido, `date_from`, `date_to` inclusivas, `view=monitor|assigned`. Se aplican además los permisos del usuario. Las fechas se convierten de medianoches locales a UTC usando la zona configurada, incluyendo cambios de horario estacional. El cursor queda vinculado al usuario, su scope, filtros y zona. El contrato anterior de array y `skip` se reemplaza por `{items,next_cursor}`; actualizar API y estáticos conjuntamente.

### Exportaciones persistidas

| Método | Ruta | Uso |
|---|---|---|
| POST | `/api/exports/` | `{filters: {...}, include_tracking: false}`; devuelve `202` con ID |
| GET | `/api/exports/` | Últimos 20 trabajos no vencidos del propietario |
| GET | `/api/exports/{id}` | Estado, intentos, trámites escritos, snapshot y vencimiento |
| POST | `/api/exports/{id}/download` | Bearer del propietario; autoriza cookie HttpOnly de 2 minutos y devuelve URL |
| GET | `/api/exports/{id}/file` | Descarga incremental con esa cookie, sin JWT en URL ni Blob gigante |

`export-worker` es un proceso separado. Cada intento abre una transacción PostgreSQL `REPEATABLE READ` al comenzar la generación, no al encolar. Todos los lotes, descripciones y eventos pertenecen al mismo snapshot. Las fechas del CSV usan la zona guardada al solicitarlo; los días activos se calculan respecto al inicio del intento. Los reintentos empiezan desde cero con un snapshot nuevo, nunca anexan datos de snapshots diferentes.

CSV UTF-8 con BOM, coma y escape estándar. Conserva las ocho columnas originales y, opcionalmente, cuatro columnas de seguimiento: una fila base por trámite seguida de eventos cronológicos. Los logs mantienen actor `-`. Las celdas que podrían ejecutar fórmulas en planillas se prefijan con apóstrofo. No se agregan partido/partida al formato anterior.

La memoria está limitada a lotes de 500 trámites y 500 eventos del cursor SQL, más el tamaño de sus campos; un trámite con muchos eventos tampoco carga todo su historial. Hay una consulta de seguimiento por lote, no una por trámite. El manifiesto de IDs se almacena en PostgreSQL y permite volver a comprobar todos los permisos de descarga, incluyendo reasignaciones, cambios de rol/sector y eliminaciones. Si alguno dejó de ser visible, se deniega el archivo completo y se debe generar otro. Las comprobaciones ocurren al autorizar y al iniciar la descarga; no pueden retirar bytes ya descargados.

### Despliegue y operación

Hacer backup antes de actualizar. Para la instalación actual (columnas existentes sin cambios):

```powershell
docker compose -f docker-compose.yml build
docker compose -f docker-compose.yml run --rm migrate
docker compose -f docker-compose.yml up -d
docker compose -f docker-compose.yml logs -f export-worker
```

La migración es idempotente. Crea `export_jobs`, `export_members`, índices compuestos de fecha/ID por scope/estado, índices de eventos por trámite/fecha y GIN trigram para búsquedas. Los índices de tablas existentes se crean `CONCURRENTLY`, fuera de una transacción. El usuario de migración debe poder crear `pg_trgm` (o el DBA debe instalar la extensión previamente). No ejecutar dos migraciones simultáneas. El servicio no ejecuta los antiguos scripts puntuales `fix_db.py`/`update_db.py`.

El volumen nombrado `exports` se comparte entre worker (lectura/escritura) y API (sólo lectura), no se publica como estático y persiste tras reinicios. En local, configurar `EXPORT_DIR` a una carpeta compartida y escribible por el worker. El worker crea la carpeta. Nunca usar `docker compose down -v` si se deben conservar base y exportaciones.

Variables de entorno del proceso (Compose las admite también para interpolación):

| Variable | Default | Uso |
|---|---|---|
| `EXPORT_DIR` | `/app/exports` | Mismo almacenamiento para API y workers |
| `EXPORT_TTL_HOURS` | `24` | Vencimiento en cola y retención tras completar |
| `EXPORT_CONCURRENCY` | `2` | Límite global de workers generando, mediante advisory locks |
| `EXPORT_MAX_BYTES` | `2147483648` | Tamaño máximo por archivo; superar el límite falla explícitamente, nunca trunca el CSV |

Se inicia un worker por defecto. Para ejecutar dos en paralelo: `docker compose -f docker-compose.yml up -d --scale export-worker=2`. Todos deben tener el mismo límite de concurrencia y volumen. Máximo dos trabajos pendientes por propietario, tres intentos automáticos con pausa de polling de dos segundos. Un proceso caído libera su advisory lock; otro worker recupera el trabajo `running` persistido. El progreso se actualiza por lote. El archivo parcial sólo se publica mediante renombrado atómico al terminar.

El worker limpia archivos, manifiestos y trabajos vencidos entre generaciones; si todos están ocupados, la limpieza se demora hasta que haya un slot libre. La API deniega inmediatamente trabajos vencidos. Supervisar espacio libre, duración de snapshots, logs del worker y crecimiento de tablas; una transacción de exportación larga retiene versiones MVCC y puede demorar vacuum. No hay cuota global de disco ni cancelación manual en esta versión. Aumentar el límite de archivo sólo con capacidad disponible. Detrás de un proxy HTTPS, configurar correctamente los headers de proxy confiables para que la cookie use `Secure`.

### Verificación

Usar exclusivamente una base PostgreSQL vacía y desechable: los tests crean y eliminan todas sus tablas de aplicación. No apuntar `TEST_DATABASE_URL` a la base de trabajo.

```powershell
pip install -r requirements-dev.txt
$env:TEST_DATABASE_URL = 'postgresql://test:test@127.0.0.1:55439/gestor_test'
python -m unittest discover -s tests -v
$env:RUN_SCALE_TEST = '1'
python -m unittest discover -s tests -v
node tests/check_frontend.cjs
# Opcional: instalar Playwright y su Chromium o indicar CHROME_PATH a Chrome.
node tests/browser_smoke.cjs
```

La suite comprueba límites/cursor, permisos, filtros, medianoches locales, no leídos, detalle, CSV completo con seguimiento, protección de fórmulas, autenticación/propiedad, revocación, snapshot concurrente, recuperación, exclusión mutua, reintentos y TTL. La prueba opcional inserta un millón de filas, navega a una página profunda y verifica todas las filas del CSV sin cargarlas juntas en memoria. El smoke de navegador usa API simulada para probar interacción y carga desktop/mobile; no reemplaza las pruebas PostgreSQL de API/worker.

`tests/docker_flow.py` comprueba el flujo HTTP real contra una instalación **desechable**, con `init_db.py` ejecutado y API/worker arrancados como procesos separados. Requiere `API_BASE_URL` y usa las credenciales seed `admin/admin123`; crea un trámite y una exportación de prueba. No ejecutarlo contra producción.
