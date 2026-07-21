# Entorno de demostración V-Kallpa

Este entorno deja la aplicación, los datos, los reportes, el modelo ML y el
correo de prueba listos sin depender de Azure. Docker conserva MongoDB y los
artefactos locales entre reinicios.

## Ensayo completo con un comando

Desde la raíz del repositorio, en PowerShell:

```powershell
.\demo\demo.ps1 rehearse -OpenBrowser
```

El comando construye y levanta los cuatro servicios, carga los datos
idempotentes, verifica más de treinta flujos de API, genera y descarga un PDF,
entrena el modelo, inyecta una medición anómala, crea la alerta dentro de la
aplicación y envía el correo a Mailpit.

## Comandos disponibles

| Acción | Uso |
| --- | --- |
| `start` | Construye y levanta frontend, backend, MongoDB y Mailpit. |
| `seed` | Carga o actualiza los datos demo sin duplicarlos. |
| `reset` | Borra y recrea únicamente los dos tenants demo. |
| `verify` | Ejecuta el preflight funcional contra la API en ejecución. |
| `alert` | Ejecuta ETL + Isolation Forest + alerta + email + forecast. |
| `tenant-flow` | Prepara y verifica un tenant creado durante la presentación. |
| `rehearse` | Ejecuta `start`, `seed`, `alert` y `verify`. |
| `quality` | Ejecuta formato, lint, tipos, pytest, build y Cypress. |
| `status` | Muestra contenedores y verifica los cuatro puntos de acceso. |
| `stop` | Detiene servicios conservando datos y artefactos. |

Ejemplos:

```powershell
# Empezar el día con datos limpios
.\demo\demo.ps1 start
.\demo\demo.ps1 reset

# Preflight sin depender de Internet ni generar otro reporte
.\demo\demo.ps1 verify -SkipWeather -SkipReportGeneration

# Mostrar cada etapa de la alerta con una pausa de 1.5 segundos
.\demo\demo.ps1 alert -PauseSeconds 1.5
```

## Probar un tenant creado durante la presentación

1. Levanta el entorno con `start` e inicia sesión como `admin` / `admin`.
2. En `Tenants`, crea la organización y su administrador. Activa
   `Tenant con Enedis` para mostrar también el onboarding de edificios e
   historial desde la propia interfaz.
3. Ejecuta el flujo indicando el Tenant ID y las credenciales que acabas de
   crear:

```powershell
.\demo\demo.ps1 tenant-flow `
  -TenantId "cliente-presentacion" `
  -CompanyUsername "admin@cliente.local" `
  -CompanyPassword "Demo2026!" `
  -PauseSeconds 1.5 `
  -OpenBrowser
```

El correo se resuelve automáticamente desde el primer usuario activo del
tenant. Usa `-Recipient otro@correo.local` solo si quieres sobrescribirlo. El
flujo crea una línea base si el tenant no tiene historial suficiente, entrena
su propio modelo, inyecta la anomalía, entrega ambas notificaciones y después
valida todos los módulos usando las credenciales del nuevo tenant. También
falla de forma explícita si las credenciales pertenecen a otro Tenant ID.

`reset` elimina solo `demo-andes-campus` y `demo-pacific-energy`; no toca otros
tenants. `stop` no elimina volúmenes. Evita `docker compose down -v` si quieres
conservar el estado de la demostración.

## Direcciones y credenciales

- Aplicación: `http://localhost:8080`
- API y Swagger: `http://localhost:8000/docs`
- Bandeja de correo Mailpit: `http://localhost:8025`
- Administrador V-Kallpa: `admin` / `admin`
- Admin Andes: `admin@andes-demo.local` / `Demo2026!`
- Analista Andes: `analyst@andes-demo.local` / `Demo2026!`
- Admin Pacific: `admin@pacific-demo.local` / `Demo2026!`
- Analista Pacific: `analyst@pacific-demo.local` / `Demo2026!`

Cada tenant contiene tres sitios, seis meses de consumo, configuración Enedis,
usuarios por rol y anomalías visibles.

## Qué valida el preflight

La acción `verify` comprueba salud, MongoDB, autenticación, permisos, edificios,
Accueil, Parc immobilier, KPIs, tendencias, mapa, las cuatro vistas de
Monitoring, perfiles, potencia, comparaciones, NILM, anomalías, reglas,
notificaciones, predicción, carbono, clima, usuarios, configuración del tenant,
fuente de datos, historial de sincronización, generación/descarga PDF y listado
de tenants como administrador de plataforma.

La consulta de clima usa Open-Meteo. Si el salón no tiene Internet, usa
`-SkipWeather`; el resto de la demostración sigue siendo local.

## Demostración de alerta en vivo

La acción `alert` usa un flujo real y deja evidencia visible:

1. Resuelve tenant, sitio y destinatario.
2. Crea una línea base cuando no hay suficiente historial.
3. Entrena un Isolation Forest y guarda el modelo localmente.
4. Prepara una regla activa con canales `in_app` y `email`.
5. Extrae una lectura bruta en Wh y la transforma a kWh/kW.
6. Carga el registro y completa la ejecución de ingesta.
7. Puntúa el registro y persiste la anomalía pendiente.
8. Crea la notificación y envía el correo por SMTP a Mailpit.
9. Genera un forecast con Random Forest y muestra sus métricas.

Después del comando, refresca `Alertes` para ver el contador y la notificación,
abre `Anomalies` para gestionar el evento y muestra el mismo correo en Mailpit.

## Checklist de presentación

El día anterior:

```powershell
.\demo\demo.ps1 quality
.\demo\demo.ps1 rehearse
.\demo\demo.ps1 stop
```

Antes de presentar:

```powershell
.\demo\demo.ps1 start -NoBuild
.\demo\demo.ps1 reset
.\demo\demo.ps1 verify
```

Mantén abiertas la aplicación y Mailpit en pestañas separadas. Ejecuta
`.\demo\demo.ps1 alert -PauseSeconds 1.5` cuando llegues al bloque de ML y
alertas.

Si algo no responde, ejecuta `.\demo\demo.ps1 status` y revisa
`docker compose logs --tail 100 backend frontend`. Si solo falla Meteo, continúa
con `-SkipWeather`; esa dependencia es externa y no bloquea los datos locales.
