import { useEffect, useState } from 'react'
import Plot from 'react-plotly.js'
import { apiFetch } from '../api/client.js'
import { useAuth } from '../auth/useAuth.js'
import ChartSkeleton from '../components/ChartSkeleton.jsx'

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

const buildTrendsPath = ({ tenantId }) => {
  const params = new URLSearchParams()
  if (tenantId) params.set('tenant_id', tenantId)

  const query = params.toString()
  return `/analytics/trends${query ? `?${query}` : ''}`
}

const getSeriesValue = (value) => {
  return typeof value === 'number' ? value : null
}

const DashboardMulti = () => {
  const { user } = useAuth()
  const [data, setData] = useState(null)
  const [kpis, setKpis] = useState(null)
  const [trends, setTrends] = useState(null)
  const [tenants, setTenants] = useState([])
  const [selectedTenant, setSelectedTenant] = useState('')
  const [startDate, setStartDate] = useState('')
  const [endDate, setEndDate] = useState('')
  const [error, setError] = useState(null)
  const [kpiError, setKpiError] = useState(null)
  const [trendError, setTrendError] = useState(null)
  const [kpiLoading, setKpiLoading] = useState(false)
  const [trendLoading, setTrendLoading] = useState(false)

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
        setKpiError('Impossible de charger les tenants.')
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
        setKpiError('Impossible de charger les KPIs reels.')
      } finally {
        setKpiLoading(false)
      }
    }

    loadKpis()
  }, [endDate, selectedTenant, startDate, user])

  useEffect(() => {
    if (!user) return
    if (user.role === 'vkallpa_admin' && !selectedTenant) return

    const loadTrends = async () => {
      setTrendLoading(true)
      setTrendError(null)

      try {
        const response = await apiFetch(
          buildTrendsPath({
            tenantId: selectedTenant,
          }),
        )
        setTrends(response)
      } catch {
        setTrendError('Impossible de charger les tendances.')
      } finally {
        setTrendLoading(false)
      }
    }

    loadTrends()
  }, [selectedTenant, user])

  if (error && !data) {
    return <div className="panel error">{error}</div>
  }

  if (!data) {
    return (
      <div className="page">
        <section className="grid-2">
          <div className="panel">
            <ChartSkeleton height={320} />
          </div>
          <div className="panel">
            <ChartSkeleton height={320} />
          </div>
        </section>
        <section className="grid-3">
          <div className="panel">
            <ChartSkeleton height={260} />
          </div>
          <div className="panel">
            <ChartSkeleton height={260} />
          </div>
          <div className="panel">
            <ChartSkeleton height={260} />
          </div>
        </section>
      </div>
    )
  }

  const buildings = data.charts.consumption_by_building || []
  const usage = data.charts.usage_distribution || []
  const hours = data.charts.hours_distribution || []
  const fluids = data.charts.fluid_distribution || []
  const consumptionValue = kpis?.display_consumption || 0
  const consumptionDecimals = kpis?.energy_unit === 'MWh' ? 2 : 0
  const kpiPending = kpiLoading || !kpis
  const hourlyTrend = trends?.last_24h?.points || []
  const weeklyTrend = trends?.weekly?.points || []
  const trendUnit = trends?.energy_unit || kpis?.energy_unit || 'kWh'
  const trendPending = trendLoading || !trends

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
            <label>Debut</label>
            <input
              type="date"
              value={startDate}
              onChange={(event) => setStartDate(event.target.value)}
            />
          </div>
          <div>
            <label>Fin</label>
            <input
              type="date"
              value={endDate}
              onChange={(event) => setEndDate(event.target.value)}
            />
          </div>
        </div>
      </section>

      {kpiError && <div className="panel error">{kpiError}</div>}
      {trendError && <div className="panel error">{trendError}</div>}

      <section className="kpi-grid">
        <div className="kpi">
          <p>Consommation totale</p>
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
          <p>Cout estime</p>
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
          <p>Empreinte carbone</p>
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
          <p>Batiments</p>
          <strong>{kpiPending ? '...' : kpis?.building_count || 0}</strong>
          <span className="kpi-meta">
            {kpiPending
              ? '...'
              : `${kpis?.period?.start_date || 'Debut'} - ${
                  kpis?.period?.end_date || 'Fin'
                }`}
          </span>
        </div>
      </section>

      <section className="grid-2">
        <div className="panel">
          <div className="panel-header">
            <div>
              <h3>Tendance 24h</h3>
              <p className="panel-subtitle">
                {trendPending
                  ? '...'
                  : `${formatNumber(
                      hourlyTrend.filter((point) => point.consumption_kwh !== null)
                        .length,
                    )} heures disponibles`}
              </p>
            </div>
            <span className="app-chip app-chip-muted">{trendUnit}</span>
          </div>
          {trendPending ? (
            <ChartSkeleton height={320} />
          ) : (
            <Plot
              data={[
                {
                  type: 'scatter',
                  mode: 'lines+markers',
                  x: hourlyTrend.map((point) => point.timestamp),
                  y: hourlyTrend.map((point) =>
                    getSeriesValue(point.display_consumption),
                  ),
                  line: { color: '#1f77b4', width: 3 },
                  marker: { color: '#0c323c', size: 6 },
                  hovertemplate:
                    `%{x|%d/%m %H:%M}<br>%{y:.2f} ${trendUnit}` +
                    '<extra></extra>',
                  connectgaps: false,
                },
              ]}
              layout={{
                margin: { l: 54, r: 18, t: 10, b: 48 },
                height: 320,
                paper_bgcolor: 'transparent',
                plot_bgcolor: 'transparent',
                font: { color: '#0c323c' },
                xaxis: { gridcolor: '#edf2f3' },
                yaxis: {
                  gridcolor: '#edf2f3',
                  title: { text: trendUnit },
                },
              }}
              config={{ responsive: true }}
              style={{ width: '100%' }}
            />
          )}
        </div>
        <div className="panel">
          <div className="panel-header">
            <div>
              <h3>Semaine actuelle vs precedente</h3>
              <p className="panel-subtitle">
                {trendPending
                  ? '...'
                  : `${trends.weekly.current_week_start} - ` +
                    trends.weekly.current_week_end}
              </p>
            </div>
            <span className="app-chip app-chip-muted">{trendUnit}</span>
          </div>
          {trendPending ? (
            <ChartSkeleton height={320} />
          ) : (
            <Plot
              data={[
                {
                  type: 'scatter',
                  mode: 'lines+markers',
                  name: 'Semaine actuelle',
                  x: weeklyTrend.map((point) => point.label),
                  y: weeklyTrend.map((point) =>
                    getSeriesValue(point.current_display_consumption),
                  ),
                  customdata: weeklyTrend.map((point) => point.current_date),
                  line: { color: '#b9ce0e', width: 3 },
                  marker: { color: '#b9ce0e', size: 8 },
                  hovertemplate: '%{customdata}<br>%{y:.2f} ' +
                    `${trendUnit}<extra>Actuelle</extra>`,
                  connectgaps: false,
                },
                {
                  type: 'scatter',
                  mode: 'lines+markers',
                  name: 'Semaine precedente',
                  x: weeklyTrend.map((point) => point.label),
                  y: weeklyTrend.map((point) =>
                    getSeriesValue(point.previous_display_consumption),
                  ),
                  customdata: weeklyTrend.map((point) => point.previous_date),
                  line: { color: '#e18222', width: 3, dash: 'dot' },
                  marker: { color: '#e18222', size: 8 },
                  hovertemplate: '%{customdata}<br>%{y:.2f} ' +
                    `${trendUnit}<extra>Precedente</extra>`,
                  connectgaps: false,
                },
              ]}
              layout={{
                margin: { l: 54, r: 18, t: 10, b: 44 },
                height: 320,
                paper_bgcolor: 'transparent',
                plot_bgcolor: 'transparent',
                font: { color: '#0c323c' },
                legend: { orientation: 'h', y: -0.2 },
                xaxis: { gridcolor: '#edf2f3' },
                yaxis: {
                  gridcolor: '#edf2f3',
                  title: { text: trendUnit },
                },
              }}
              config={{ responsive: true }}
              style={{ width: '100%' }}
            />
          )}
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
