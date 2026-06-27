# Demo dataset

This folder documents the scripted demo data used for the Capstone defense.

## Seed command

Run the seed from the repository root:

```bash
uv run python -m backend.app.scripts.seed_demo_dataset
```

The command is idempotent. It creates two tenants, three sites per tenant, six
months of daily energy records, Enedis mock data-source configuration,
demo users, and visible anomaly markers.

## Demo tenants

| Tenant | Admin user | Analyst user | Password |
| --- | --- | --- | --- |
| Demo Andes Campus | `admin@andes-demo.local` | `analyst@andes-demo.local` | `Demo2026!` |
| Demo Pacific Energy | `admin@pacific-demo.local` | `analyst@pacific-demo.local` | `Demo2026!` |

## Dataset scope

- Period: `2024-01-01` to `2024-06-30`
- Tenants: 2
- Sites per tenant: 3
- Granularity: daily load curve records
- Anomalies: visible demo consumption spikes on two sites per tenant
