# Guion de presentación por rol

## Apertura

1. Muestra `Accueil` con el tenant Andes y explica la visión agregada.
2. Entra en `Parc immobilier`, filtra por sitio y periodo, y enseña KPIs,
   tendencias y mapa de calor.
3. Abre `Monitoring` y alterna Graphiques, Heatmap, Calendar y Boxplots.
4. Recorre `Profils`, `Puissance Max`, las comparaciones y `NILM`.
5. Enseña `Meteo`, `Carbone` y `Prediction` como módulos operativos.

## Administrador V-Kallpa

1. Inicia sesión con `admin` / `admin`.
2. Abre `Tenants` y crea `cliente-presentacion` con su administrador. Marca
   `Tenant con Enedis`, deja tres edificios, 30 días y consentimiento activo.
3. Ejecuta el flujo genérico para el tenant recién creado:

```powershell
.\demo\demo.ps1 tenant-flow `
  -TenantId "cliente-presentacion" `
  -CompanyUsername "admin@cliente.local" `
  -CompanyPassword "Demo2026!" `
  -PauseSeconds 1.5
```

4. Abre `Fuentes de datos`, selecciona el tenant y muestra sus tres PRM y el
   historial de sincronización.
5. Abre la configuración operativa y explica tarifa, factor de carbono,
   umbrales y valores por defecto de reportes.

## Administrador de empresa

1. Inicia sesión con `admin@andes-demo.local` / `Demo2026!`.
2. Abre `Utilisateurs` y enseña permisos de módulos y sitios del analista.
3. Abre `Reportes`, genera un PDF ejecutivo y descárgalo.
4. Abre `Alertes` y explica reglas, canales y destinatarios.

## Momento de alerta en vivo

Con `Alertes` y Mailpit abiertos, ejecuta en PowerShell:

```powershell
.\demo\demo.ps1 alert -PauseSeconds 1.5
```

Para el tenant creado en vivo, usa el mismo comando con
`-TenantId cliente-presentacion`; no hace falta indicar `-Recipient`.

Relaciona cada etapa impresa con la arquitectura: ETL, modelo tenant-scoped,
persistencia de anomalía, evaluación de regla, notificación dentro de V-Kallpa,
SMTP y forecast. Al terminar:

1. Refresca `Alertes`: debe aparecer una notificación no leída.
2. Abre `Anomalies`: el nuevo evento queda pendiente para revisión.
3. Abre Mailpit: debe existir el correo para `admin@andes-demo.local`.
4. Marca la notificación como leída y muestra el cambio de contador.

## Cierre

- Los datos son determinísticos y se recuperan con `demo.ps1 reset`.
- Mongo, modelos y reportes se conservan al detener los contenedores.
- El preflight prueba los flujos críticos antes de que empiece la presentación.
- Solo Meteo requiere Internet; alertas, email, ML, forecast y reportes funcionan
  completamente en local.
