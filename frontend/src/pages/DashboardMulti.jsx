import { useEffect, useRef, useState } from 'react'
import L from 'leaflet'
import Plot from 'react-plotly.js'
import 'leaflet/dist/leaflet.css'

import { apiFetch } from '../api/client.js'
import { useAuth } from '../auth/useAuth.js'
import ChartSkeleton from '../components/ChartSkeleton.jsx'

const HEATMAP_LEVELS = {
  green: {
    fill: '#4eb474',
    label: 'Vert',
    stroke: '#2c7a4b',
  },
  yellow: {
    fill: '#ffcc00',
    label: 'Jaune',
    stroke: '#b18400',
  },
  red: {
    fill: '#ff6b6b',
    label: 'Rouge',
    stroke: '#b73c3c',
  },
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

const formatPercent = (value) => {
  return new Intl.NumberFormat('fr-FR', {
    maximumFractionDigits: 1,
    style: 'percent',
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

const buildHeatmapPath = ({ endDate, startDate, tenantId }) => {
  const params = new URLSearchParams()
  if (tenantId) params.set('tenant_id', tenantId)
  if (startDate) params.set('start_date', startDate)
  if (endDate) params.set('end_date', endDate)

  const query = params.toString()
  return `/analytics/heatmap${query ? `?${query}` : ''}`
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

const getHeatmapLevel = (level) => {
  return HEATMAP_LEVELS[level] || HEATMAP_LEVELS.green
}

const buildPopup = (site, energyUnit) => {
  const popup = L.DomUtil.create('div', 'heatmap-popup')
  const title = L.DomUtil.create('strong', '', popup)
  title.textContent = site.label
  const consumption = L.DomUtil.create('span', '', popup)
  consumption.textContent = `${formatNumber(site.display_consumption, 1)} ${energyUnit}`
  return popup
}

const EnergyHeatmapMap = ({ center, energyUnit, onSelectSite, selectedSiteId, sites }) => {
  const containerRef = useRef(null)
  const layerRef = useRef(null)
  const mapRef = useRef(null)

  useEffect(() => {
    if (!containerRef.current || mapRef.current) return undefined

    const map = L.map(containerRef.current, {
      attributionControl: true,
      fadeAnimation: false,
      markerZoomAnimation: false,
      scrollWheelZoom: false,
      zoomAnimation: false,
    }).setView(
      [center?.latitude || 43.6047, center?.longitude || 1.4442],
      12,
      { animate: false },
    )
    L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
      attribution: '&copy; OpenStreetMap',
      maxZoom: 19,
    }).addTo(map)

    mapRef.current = map
    layerRef.current = L.layerGroup().addTo(map)

    return () => {
      map.remove()
      mapRef.current = null
      layerRef.current = null
    }
  }, [center?.latitude, center?.longitude])

  useEffect(() => {
    const map = mapRef.current
    const layer = layerRef.current
    if (!map || !layer) return

    layer.clearLayers()

    if (sites.length === 0) {
      map.setView(
        [center?.latitude || 43.6047, center?.longitude || 1.4442],
        12,
        { animate: false },
      )
      return
    }

    const bounds = []
    sites.forEach((site) => {
      const level = getHeatmapLevel(site.level)
      const selected = site.id === selectedSiteId
      const marker = L.circleMarker([site.latitude, site.longitude], {
        color: level.stroke,
        fillColor: level.fill,
        fillOpacity: selected ? 0.95 : 0.78,
        radius: selected ? 15 : 11,
        weight: selected ? 4 : 2,
      })

      marker.bindPopup(buildPopup(site, energyUnit))
      marker.on('click', () => onSelectSite(site.id))
      marker.addTo(layer)
      bounds.push([site.latitude, site.longitude])

      if (selected) {
        marker.openPopup()
      }
    })

    if (bounds.length === 1) {
      map.setView(bounds[0], 13, { animate: false })
    } else {
      map.fitBounds(bounds, { animate: false, maxZoom: 14, padding: [36, 36] })
    }
    window.setTimeout(() => map.invalidateSize(), 0)
  }, [center?.latitude, center?.longitude, energyUnit, onSelectSite, selectedSiteId, sites])

  return <div className="heatmap-map" data-testid="energy-heatmap-map" ref={containerRef} />
}

const DashboardMulti = () => {
  const { user } = useAuth()
  const [data, setData] = useState(null)
  const [kpis, setKpis] = useState(null)
  const [heatmap, setHeatmap] = useState(null)
  const [trends, setTrends] = useState(null)
  const [tenants, setTenants] = useState([])
  const [selectedTenant, setSelectedTenant] = useState('')
  const [selectedHeatmapSiteId, setSelectedHeatmapSiteId] = useState('')
  const [startDate, setStartDate] = useState('')
  const [endDate, setEndDate] = useState('')
  const [error, setError] = useState(null)
  const [kpiError, setKpiError] = useState(null)
  const [heatmapError, setHeatmapError] = useState(null)
  const [trendError, setTrendError] = useState(null)
  const [kpiLoading, setKpiLoading] = useState(false)
  const [heatmapLoading, setHeatmapLoading] = useState(false)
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

    const loadHeatmap = async () => {
      setHeatmapLoading(true)
      setHeatmapError(null)

      try {
        const response = await apiFetch(
          buildHeatmapPath({
            endDate,
            startDate,
            tenantId: selectedTenant,
          }),
        )
        setHeatmap(response)
        setSelectedHeatmapSiteId((current) => {
          const sites = response.sites || []
          if (sites.some((site) => site.id === current)) return current
          return sites[0]?.id || ''
        })
      } catch {
        setHeatmapError('Impossible de charger la carte de chaleur.')
      } finally {
        setHeatmapLoading(false)
      }
    }

    loadHeatmap()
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
  const heatmapSites = heatmap?.sites || []
  const heatmapUnit = heatmap?.energy_unit || kpis?.energy_unit || 'kWh'
  const heatmapPending = heatmapLoading || !heatmap
  const selectedHeatmapSite =
    heatmapSites.find((site) => site.id === selectedHeatmapSiteId) ||
    heatmapSites[0]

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

      {heatmapError && <div className="panel error">{heatmapError}</div>}

      <section className="heatmap-layout">
        <div className="panel heatmap-panel">
          <div className="panel-header">
            <div>
              <h3>Carte de chaleur par site</h3>
              <p className="panel-subtitle">
                {heatmapPending
                  ? '...'
                  : `${formatNumber(heatmap.site_count)} sites - ${formatNumber(
                      heatmap.total_consumption_kwh,
                      1,
                    )} kWh`}
              </p>
            </div>
            <span className="app-chip app-chip-muted">{heatmapUnit}</span>
          </div>
          {heatmapPending ? (
            <ChartSkeleton height={420} />
          ) : (
            <EnergyHeatmapMap
              center={heatmap.center}
              energyUnit={heatmapUnit}
              onSelectSite={setSelectedHeatmapSiteId}
              selectedSiteId={selectedHeatmapSite?.id || ''}
              sites={heatmapSites}
            />
          )}
        </div>

        <div className="panel heatmap-detail">
          <div className="panel-header">
            <div>
              <h3>Detail site</h3>
              <p className="panel-subtitle">
                {heatmap?.period?.start_date || 'Debut'} -{' '}
                {heatmap?.period?.end_date || 'Fin'}
              </p>
            </div>
          </div>
          {heatmapPending ? (
            <ChartSkeleton height={260} />
          ) : selectedHeatmapSite ? (
            <>
              <div className="heatmap-detail-grid">
                <div>
                  <span>Site</span>
                  <strong>{selectedHeatmapSite.label}</strong>
                </div>
                <div>
                  <span>Consommation</span>
                  <strong>
                    {formatNumber(selectedHeatmapSite.display_consumption, 1)}{' '}
                    {heatmapUnit}
                  </strong>
                </div>
                <div>
                  <span>Niveau</span>
                  <strong>{getHeatmapLevel(selectedHeatmapSite.level).label}</strong>
                </div>
                <div>
                  <span>Part du total</span>
                  <strong>{formatPercent(selectedHeatmapSite.share_of_total)}</strong>
                </div>
              </div>
              <div className="heatmap-coordinates">
                <span>
                  {selectedHeatmapSite.latitude}, {selectedHeatmapSite.longitude}
                </span>
                <span>
                  {selectedHeatmapSite.location_source === 'configured'
                    ? 'Coordonnees configurees'
                    : 'Coordonnees estimees'}
                </span>
              </div>
              <div className="heatmap-site-list">
                {heatmapSites.map((site) => {
                  const level = getHeatmapLevel(site.level)
                  return (
                    <button
                      className={`heatmap-site-button ${
                        site.id === selectedHeatmapSite.id ? 'active' : ''
                      }`}
                      key={site.id}
                      onClick={() => setSelectedHeatmapSiteId(site.id)}
                      type="button"
                    >
                      <span
                        className="heatmap-level-dot"
                        style={{ backgroundColor: level.fill }}
                      />
                      <span>
                        <strong>{site.label}</strong>
                        <small>{level.label}</small>
                      </span>
                      <b>
                        {formatNumber(site.display_consumption, 1)} {heatmapUnit}
                      </b>
                    </button>
                  )
                })}
              </div>
            </>
          ) : (
            <div className="heatmap-empty">Aucun site disponible</div>
          )}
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
