import { useCallback, useEffect, useState } from 'react'
import Plot from 'react-plotly.js'
import { apiFetch } from '../api/client.js'
import { useAuth } from '../auth/useAuth.js'
import ChartSkeleton from '../components/ChartSkeleton.jsx'

const FILTER_STORAGE_KEY = 'vk_dashboard_filters'

const DEFAULT_FILTERS = {
  dateFrom: '',
  dateTo: '',
  energyType: '',
  siteId: '',
  tenantId: '',
}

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

const readStoredFilters = () => {
  try {
    const stored = window.sessionStorage.getItem(FILTER_STORAGE_KEY)
    return stored ? { ...DEFAULT_FILTERS, ...JSON.parse(stored) } : DEFAULT_FILTERS
  } catch {
    return DEFAULT_FILTERS
  }
}

const storeFilters = (filters) => {
  window.sessionStorage.setItem(FILTER_STORAGE_KEY, JSON.stringify(filters))
}

const buildFilteredPath = (basePath, filters) => {
  const params = new URLSearchParams()
  if (filters.tenantId) params.set('tenant_id', filters.tenantId)
  if (filters.siteId) params.set('site_id', filters.siteId)
  if (filters.energyType) params.set('energy_type', filters.energyType)
  if (filters.dateFrom) params.set('date_from', filters.dateFrom)
  if (filters.dateTo) params.set('date_to', filters.dateTo)

  const query = params.toString()
  return `${basePath}${query ? `?${query}` : ''}`
}

const buildBuildingsPath = ({ tenantId }) => {
  const params = new URLSearchParams()
  if (tenantId) params.set('tenant_id', tenantId)

  const query = params.toString()
  return `/buildings${query ? `?${query}` : ''}`
}

const getSeriesValue = (value) => {
  return typeof value === 'number' ? value : null
}

const DashboardMulti = () => {
  const { user } = useAuth()
  const [data, setData] = useState(null)
  const [kpis, setKpis] = useState(null)
  const [trends, setTrends] = useState(null)
  const [buildings, setBuildings] = useState([])
  const [tenants, setTenants] = useState([])
  const [filters, setFilters] = useState(readStoredFilters)
  const [error, setError] = useState(null)
  const [kpiError, setKpiError] = useState(null)
  const [trendError, setTrendError] = useState(null)
  const [summaryLoading, setSummaryLoading] = useState(false)
  const [kpiLoading, setKpiLoading] = useState(false)
  const [trendLoading, setTrendLoading] = useState(false)

  const selectedTenant = filters.tenantId

  const updateFilter = useCallback((key, value) => {
    setFilters((current) => ({ ...current, [key]: value }))
  }, [])

  const resetFilters = () => {
    setFilters((current) => ({
      ...DEFAULT_FILTERS,
      tenantId: current.tenantId,
    }))
  }

  useEffect(() => {
    storeFilters(filters)
  }, [filters])

  useEffect(() => {
    const loadTenants = async () => {
      if (!user) return

      if (user.role !== 'vkallpa_admin') {
        updateFilter('tenantId', user.company?.tenant_id || '')
        return
      }

      try {
        const response = await apiFetch('/tenants')
        const tenantItems = response.items || []
        setTenants(tenantItems)
        setFilters((current) => {
          const storedTenantExists = tenantItems.some(
            (tenant) => tenant.tenant_id === current.tenantId,
          )
          return {
            ...current,
            tenantId: storedTenantExists
              ? current.tenantId
              : tenantItems[0]?.tenant_id || '',
          }
        })
      } catch {
        setKpiError('Impossible de charger les tenants.')
      }
    }

    loadTenants()
  }, [updateFilter, user])

  useEffect(() => {
    if (!user) return
    if (user.role === 'vkallpa_admin' && !selectedTenant) return

    const loadBuildings = async () => {
      try {
        const response = await apiFetch(buildBuildingsPath({ tenantId: selectedTenant }))
        setBuildings(response.items || [])
      } catch {
        setError('Impossible de charger les sites.')
      }
    }

    loadBuildings()
  }, [selectedTenant, user])

  useEffect(() => {
    if (!filters.siteId || !buildings.length) return
    const siteExists = buildings.some((building) => building.id === filters.siteId)
    if (!siteExists) {
      updateFilter('siteId', '')
    }
  }, [buildings, filters.siteId, updateFilter])

  useEffect(() => {
    if (!user) return
    if (user.role === 'vkallpa_admin' && !selectedTenant) return

    const loadSummary = async () => {
      setSummaryLoading(true)
      setError(null)

      try {
        const response = await apiFetch(
          buildFilteredPath('/dashboard-multi/summary', filters),
        )
        setData(response)
      } catch {
        setError('Impossible de charger les donnees.')
      } finally {
        setSummaryLoading(false)
      }
    }

    loadSummary()
  }, [filters, selectedTenant, user])

  useEffect(() => {
    if (!user) return
    if (user.role === 'vkallpa_admin' && !selectedTenant) return

    const loadKpis = async () => {
      setKpiLoading(true)
      setKpiError(null)

      try {
        const response = await apiFetch(
          buildFilteredPath('/analytics/kpis', filters),
        )
        setKpis(response)
      } catch {
        setKpiError('Impossible de charger les KPIs reels.')
      } finally {
        setKpiLoading(false)
      }
    }

    loadKpis()
  }, [filters, selectedTenant, user])

  useEffect(() => {
    if (!user) return
    if (user.role === 'vkallpa_admin' && !selectedTenant) return

    const loadTrends = async () => {
      setTrendLoading(true)
      setTrendError(null)

      try {
        const response = await apiFetch(
          buildFilteredPath('/analytics/trends', filters),
        )
        setTrends(response)
      } catch {
        setTrendError('Impossible de charger les tendances.')
      } finally {
        setTrendLoading(false)
      }
    }

    loadTrends()
  }, [filters, selectedTenant, user])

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

  const charts = data.charts || {}
  const buildingConsumption = charts.consumption_by_building || []
  const usage = charts.usage_distribution || []
  const hours = charts.hours_distribution || []
  const fluids = charts.fluid_distribution || []
  const tableRows = data.table || []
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
      {summaryLoading && <div className="panel warning">Actualisation...</div>}

      <section className="panel">
        <div className="filters">
          {user?.role === 'vkallpa_admin' && (
            <div>
              <label>Tenant</label>
              <select
                value={selectedTenant}
                onChange={(event) => updateFilter('tenantId', event.target.value)}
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
            <label>Site</label>
            <select
              value={filters.siteId}
              onChange={(event) => updateFilter('siteId', event.target.value)}
            >
              <option value="">Tous les sites</option>
              {buildings.map((building) => (
                <option key={building.id} value={building.id}>
                  {building.label}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label>Energie</label>
            <select
              value={filters.energyType}
              onChange={(event) => updateFilter('energyType', event.target.value)}
            >
              <option value="">Toutes</option>
              <option value="electricity">Electricite</option>
              <option value="gas">Gaz</option>
            </select>
          </div>
          <div>
            <label>Debut</label>
            <input
              type="date"
              value={filters.dateFrom}
              onChange={(event) => updateFilter('dateFrom', event.target.value)}
            />
          </div>
          <div>
            <label>Fin</label>
            <input
              type="date"
              value={filters.dateTo}
              onChange={(event) => updateFilter('dateTo', event.target.value)}
            />
          </div>
          <button className="btn-secondary" type="button" onClick={resetFilters}>
            Reinitialiser
          </button>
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
                x: buildingConsumption.map((b) => b.kwh),
                y: buildingConsumption.map((b) => b.batiment),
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
          {tableRows.map((row, idx) => (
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
