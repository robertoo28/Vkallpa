# V-Kallpa (Backend + Frontend)

## Presentación completa

El entorno de defensa se prepara y verifica desde PowerShell con un comando:

```powershell
.\demo\demo.ps1 rehearse -OpenBrowser
```

Incluye datos reproducibles, validación funcional de los módulos, reportes
locales, una anomalía ML en vivo, notificación dentro de la aplicación y correo
capturado en Mailpit. Consulta el runbook completo en `demo/README.md`.

Para preparar y verificar cualquier tenant creado desde la interfaz:

```powershell
.\demo\demo.ps1 tenant-flow -TenantId "mi-tenant" `
  -CompanyUsername "admin@mi-tenant.local" -CompanyPassword "Demo2026!"
```

Esta guía te permite ejecutar **backend** y **frontend** desde una sola consola (dos procesos).

## Requisitos
- Python 3.11+
- Node.js 18+ (en tu máquina hay `v24.10.0`)
- Acceso a Azure Blob Storage configurado en `config.dev.json` o con
  `AZURE_STORAGE_CONNECTION_STRING` y `AZURE_STORAGE_CONTAINER_NAME`

## 1) Backend (FastAPI)

### Configuración
Crea `backend/.env` (puedes copiar `backend/.env.example`):

```env
AUTH_USERNAME=admin
AUTH_PASSWORD_HASH=plain:admin
JWT_SECRET=tu_secreto
JWT_EXPIRE_MINUTES=60
OAUTH_REDIRECT_URI=http://127.0.0.1:5173/login/oauth/callback/google
OAUTH_GOOGLE_CLIENT_ID=
OAUTH_GOOGLE_CLIENT_SECRET=
OAUTH_MICROSOFT_CLIENT_ID=
OAUTH_MICROSOFT_CLIENT_SECRET=
```

### Instalación
```powershell
uv sync --locked --dev
```

### Ejecutar
```powershell
uv run uvicorn backend.app.main:app --reload
```

Backend disponible en: `http://127.0.0.1:8000`

### Prediction / Forecasting

El backend expone `GET /api/v1/prediction/forecast` para generar un forecast
energetico tenant-scoped desde la coleccion normalizada `energy_data`.
El endpoint esta protegido por el modulo `prediction`, acepta `tenant_id`
para `vkallpa_admin`, filtros opcionales `building_id` y `site_id`, y
`horizon_hours` entre 1 y 168. La respuesta incluye serie historica horaria,
serie forecast, metricas basicas de validacion y metadatos del modelo
`random_forest_regressor`.

### Meteo y Carbone

El backend expone `GET /api/v1/meteo/summary` para consultar clima actual y
prevision horaria desde Open-Meteo Forecast API. El endpoint esta protegido por
el modulo `meteo`, acepta `tenant_id` para `vkallpa_admin` y `site_id` opcional.
Las coordenadas se resuelven desde los sitios energeticos del tenant y caen a
una ubicacion base cuando no hay coordenadas disponibles.

El backend expone `GET /api/v1/carbone/summary` para calcular huella de carbono
tenant-scoped desde consumo electrico verificado. El endpoint esta protegido por
el modulo `carbone`, acepta `tenant_id`, `site_id`, `date_from` y `date_to`, y
usa el factor `carbon_factor_kg_per_kwh` configurado para el tenant con
trazabilidad a ADEME Base Carbone / Base Empreinte.

## 2) Frontend (React + Vite)

### Instalación
```powershell
cd frontend
npm ci
```

### Ejecutar
```powershell
npm run dev
```

Frontend disponible en: `http://127.0.0.1:5173`

La ruta `/prediction` muestra el modulo funcional de forecasting energetico
con selector de tenant para administradores Vkallpa, filtros de sitio/edificio,
horizonte de prediccion, grafico historico vs forecast y KPIs del modelo.

Las rutas `/meteo` y `/carbone` muestran los modulos funcionales para clima
operativo y contabilidad de carbono, con selector de tenant para administradores,
filtros de edificio/sitio, KPIs y graficos de resumen.

> Si quieres apuntar a otra URL del backend:
> 
> ```powershell
> $env:VITE_API_BASE="http://127.0.0.1:8000/api/v1"
> npm run dev
> ```

## Ejecutar ambos usando una consola

En PowerShell puedes abrir dos pestañas dentro de la **misma consola**:

1. **Pestaña 1 (backend):**
```powershell
uv sync --locked --dev
uv run uvicorn backend.app.main:app --reload
```

2. **Pestaña 2 (frontend):**
```powershell
cd frontend
npm ci
npm run dev
```

Si necesitas hacerlo con un solo proceso en la misma pestaña, puedes usar `Start-Process`:
```powershell
Start-Process powershell "-NoExit", "-Command", "uv run uvicorn backend.app.main:app --reload"
Start-Process powershell "-NoExit", "-Command", "cd frontend; npm run dev"
```

## Docker local

```powershell
docker compose build
docker compose up -d
```

- Frontend: `http://localhost:8080`
- Backend: `http://localhost:8000`
- Mailpit: `http://localhost:8025`

Mailpit expone SMTP en `localhost:1025` y captura los correos locales de
recuperacion de contrasena e invitacion de usuarios.

Para detener los servicios:

```powershell
docker compose down
```

## CI/CD

GitHub Actions valida backend, frontend y builds Docker. En `main` publica:
- `ghcr.io/robertoo28/testvkallpa-backend`
- `ghcr.io/robertoo28/testvkallpa-frontend`

## Pruebas relevantes

- Backend: `uv run pytest`
- Frontend E2E: `cd frontend && npm run test:e2e`
- Frontend component: `cd frontend && npm run test:component`

## Acceso
- Frontend: `http://127.0.0.1:5173`
- Backend: `http://127.0.0.1:8000`

## Login
Por defecto:
- Usuario: `admin`
- Password: `admin`

Para habilitar OAuth, registra el callback del proveedor como
`/login/oauth/callback/{provider}` y configura el `client_id` y `client_secret`
de Google o Microsoft. El login OAuth solo permite ingresar a usuarios ya
creados en V-Kallpa cuyo email coincida con el perfil devuelto por el proveedor.
