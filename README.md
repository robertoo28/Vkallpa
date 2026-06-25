# V-Kallpa (Backend + Frontend)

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
