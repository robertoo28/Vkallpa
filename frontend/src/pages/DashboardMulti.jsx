import { useEffect, useState } from 'react'
import Plot from 'react-plotly.js'
import { apiFetch } from '../api/client.js'
import { useAuth } from '../auth/useAuth.js'

const formatNumber = (value, maximumFractionDigits = 0) => {
  return new Intl.NumberFormat('fr-FR', { maximumFractionDigits }).format(value || 0)
}

const formatCurrency = (value, currency) => {
  return new Intl.NumberFormat('es-EC', {
    currency: currency || 'USD',
    maximumFractionDigits: 2,
    style: 'currency',
  }).format(value || 0)
}

const buildKpiPath = ({ endDate, startDate, tenantId }) => {
  const params = new URLSearchParams()
  if (tenantId) params.set('tenant_id', tenantId)
  if (startDate) params.set('start_date', startDate)
  if (endDate) params.set('end_date', endDate)

  const query = params.toString()
  return `/analytics/kpis${query ? `?${query}` : ''}`
}

const DashboardMulti = () => {
  const { user } = useAuth()
  const [data, setData] = useState(null)
  const [kpis, setKpis] = useState(null)
  const [tenants, setTenants] = useState([])
  const [selectedTenant, setSelectedTenant] = useState('')
  const [startDate, setStartDate] = useState('')
  const [endDate, setEndDate] = useState('')
  const [error, setError] = useState(null)
  const [kpiError, setKpiError] = useState(null)
  const [kpiLoading, setKpiLoading] = useState(false)

  useEffect(() => {
    apiFetch('/dashboard-multi/summary')
      .then(setData)
      .catch(() => setError('Impossible de charger les donnees.'))
  }, [])

  useEffect(() => {
    const loadTenants = async () => {
      if (!user) return

      if (user.role !== 'vkallpa_admin') {
        setSelectedTenant(user.company?.tenant_id || '')
        return
      }

      try {
        const response = await apiFetch('/tenants')
        const tenantItems = response.items || []
        setTenants(tenantItems)
        setSelectedTenant(tenantItems[0]?.tenant_id || '')
      } catch {
        setKpiError('No se pudieron cargar los tenants.')
      }
    }

    loadTenants()
  }, [user])

  useEffect(() => {
    if (!user) return
    if (user.role === 'vkallpa_admin' && !selectedTenant) return

    const loadKpis = async () => {
      setKpiLoading(true)
      setKpiError(null)

      try {
        const response = await apiFetch(
          buildKpiPath({
            endDate,
            startDate,
            tenantId: selectedTenant,
          }),
        )
        setKpis(response)
      } catch {
        setKpiError('No se pudieron cargar los KPIs reales.')
      } finally {
        setKpiLoading(false)
      }
    }

    loadKpis()
  }, [endDate, selectedTenant, startDate, user])

  if (error && !data) {
    return <div className="panel error">{error}</div>
  }

  if (!data) {
    return <div className="panel">Chargement...</div>
  }

  const buildings = data.charts.consumption_by_building || []
  const usage = data.charts.usage_distribution || []
  const hours = data.charts.hours_distribution || []
  const fluids = data.charts.fluid_distribution || []
  const consumptionValue = kpis?.display_consumption || 0
  const consumptionDecimals = kpis?.energy_unit === 'MWh' ? 2 : 0
  const kpiPending = kpiLoading || !kpis

  return (
    <div className="page">
      {error && <div className="panel error">{error}</div>}

      <section className="panel">
        <div className="filters">
          {user?.role === 'vkallpa_admin' && (
            <div>
              <label>Tenant</label>
              <select
                value={selectedTenant}
                onChange={(event) => setSelectedTenant(event.target.value)}
              >
                {tenants.map((tenant) => (
                  <option key={tenant.id} value={tenant.tenant_id}>
                    {tenant.name}
                  </option>
                ))}
              </select>
            </div>
          )}
          <div>
            <label>Desde</label>
            <input
              type="date"
              value={startDate}
              onChange={(event) => setStartDate(event.target.value)}
            />
          </div>
          <div>
            <label>Hasta</label>
            <input
              type="date"
              value={endDate}
              onChange={(event) => setEndDate(event.target.value)}
            />
          </div>
        </div>
      </section>

      {kpiError && <div className="panel error">{kpiError}</div>}

      <section className="kpi-grid">
        <div className="kpi">
          <p>Consumo total</p>
          <strong>
            {kpiPending
              ? '...'
              : `${formatNumber(consumptionValue, consumptionDecimals)} ${
                  kpis?.energy_unit || 'kWh'
                }`}
          </strong>
          <span className="kpi-meta">
            {kpiPending
              ? '...'
              : `${formatNumber(kpis?.total_consumption_kwh)} kWh base`}
          </span>
        </div>
        <div className="kpi">
          <p>Costo estimado</p>
          <strong>
            {kpiPending
              ? '...'
              : formatCurrency(kpis?.estimated_cost, kpis?.currency)}
          </strong>
          <span className="kpi-meta">
            {kpiPending
              ? '...'
              : `${formatCurrency(kpis?.tariff_per_kwh, kpis?.currency)} / kWh`}
          </span>
        </div>
        <div className="kpi">
          <p>Huella carbono</p>
          <strong>
            {kpiPending
              ? '...'
              : `${formatNumber(kpis?.carbon_tco2e, 3)} tCO2e`}
          </strong>
          <span className="kpi-meta">
            {kpiPending
              ? '...'
              : `${formatNumber(kpis?.carbon_kg_co2e, 1)} kg CO2e`}
          </span>
        </div>
        <div className="kpi">
          <p>Edificios</p>
          <strong>{kpiPending ? '...' : kpis?.building_count || 0}</strong>
          <span className="kpi-meta">
            {kpiPending
              ? '...'
              : `${kpis?.period?.start_date || 'Inicio'} - ${
                  kpis?.period?.end_date || 'Fin'
                }`}
          </span>
        </div>
      </section>

      <section className="grid-3">
        <div className="panel">
          <h3>Consommation par batiment</h3>
          <Plot
            data={[
              {
                type: 'bar',
                orientation: 'h',
                x: buildings.map((b) => b.kwh),
                y: buildings.map((b) => b.batiment),
                marker: { color: '#b9ce0e' },
              },
            ]}
            layout={{
              margin: { l: 80, r: 20, t: 10, b: 40 },
              height: 260,
              paper_bgcolor: 'transparent',
              plot_bgcolor: 'transparent',
              font: { color: '#0c323c' },
            }}
            config={{ displayModeBar: false }}
            style={{ width: '100%' }}
          />
        </div>
        <div className="panel">
          <h3>Consommation par usage</h3>
          <Plot
            data={[
              {
                type: 'bar',
                orientation: 'h',
                x: usage.map((u) => u.kwh),
                y: usage.map((u) => u.usage),
                marker: { color: '#e18222' },
              },
            ]}
            layout={{
              margin: { l: 80, r: 20, t: 10, b: 40 },
              height: 260,
              paper_bgcolor: 'transparent',
              plot_bgcolor: 'transparent',
              font: { color: '#0c323c' },
            }}
            config={{ displayModeBar: false }}
            style={{ width: '100%' }}
          />
        </div>
        <div className="panel">
          <h3>Heures ouvrees vs hors heures</h3>
          <Plot
            data={[
              {
                type: 'pie',
                values: hours.map((h) => h.kwh),
                labels: hours.map((h) => h.label),
                hole: 0.55,
                marker: { colors: ['#b9ce0e', '#e18222'] },
              },
            ]}
            layout={{
              margin: { l: 10, r: 10, t: 10, b: 10 },
              height: 260,
              paper_bgcolor: 'transparent',
              font: { color: '#0c323c' },
              showlegend: true,
            }}
            config={{ displayModeBar: false }}
            style={{ width: '100%' }}
          />
        </div>
      </section>

      <section className="panel">
        <h3>Repartition par fluide</h3>
        <Plot
          data={[
            {
              type: 'pie',
              values: fluids.map((f) => f.kwh),
              labels: fluids.map((f) => f.fluide),
              hole: 0.5,
              marker: {
                colors: ['#b9ce0e', '#e18222', '#0c323c', '#ffcc00', '#ff6b6b'],
              },
            },
          ]}
          layout={{
            margin: { l: 10, r: 10, t: 10, b: 10 },
            height: 320,
            paper_bgcolor: 'transparent',
            font: { color: '#0c323c' },
            showlegend: true,
          }}
          config={{ displayModeBar: false }}
          style={{ width: '100%' }}
        />
      </section>

      <section className="panel">
        <h3>Synthese des compteurs principaux</h3>
        <div className="table">
          <div className="table-row table-header">
            <span>Compteur principal</span>
            <span>Batiment</span>
            <span>Fluide</span>
            <span>Usage</span>
            <span>Consommation</span>
          </div>
          {data.table.map((row, idx) => (
            <div key={`${row.compteur}-${idx}`} className="table-row">
              <span>{row.compteur}</span>
              <span>{row.batiment}</span>
              <span>{row.fluide}</span>
              <span>{row.usage}</span>
              <span>{formatNumber(row.consommation_kwh)} kWh</span>
            </div>
          ))}
        </div>
      </section>
    </div>
  )
}

export default DashboardMulti
