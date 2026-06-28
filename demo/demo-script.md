# Demo script by role

## V-Kallpa admin

1. Log in with the bootstrap admin.
2. Open `Tenants` and confirm both demo tenants are active.
3. Open `Fuentes de datos` and select each tenant.
4. Confirm the Enedis demo source, three active PRMs, and sync history.
5. Open `Reportes` and generate an executive PDF for one tenant.

## Company admin

1. Log in as `admin@andes-demo.local` or `admin@pacific-demo.local`.
2. Open `Configuration tenant` and review currency, tariff, carbon factor, and
   alert defaults.
3. Open `Utilisateurs` and confirm the analyst user has business modules and
   site access.
4. Open `Alertes`, create a consumption-threshold rule, and refresh the list.

## Company analyst

1. Log in as `analyst@andes-demo.local` or `analyst@pacific-demo.local`.
2. Open `Accueil` and confirm the annual consumption summary is populated.
3. Open `Parc immobilier` and use tenant/site/date filters to update KPIs,
   trends, and heatmap.
4. Open `Monitoring`, switch between Graphiques, Heatmap, Calendar, and
   Boxplots.
5. Open `Anomalies` and review the preloaded demo anomaly markers.
6. Open `Reportes` and verify generated reports remain available in history.

## Talking points

- The same UI state pattern is used for loading, empty, warning, success, and
  error states across modules.
- The dataset is reproducible and can be reset by rerunning the seed command.
- Demo users cover platform admin, tenant admin, and tenant analyst workflows.
