import { useCallback, useEffect, useMemo, useState } from 'react'
import Plot from 'react-plotly.js'

import { apiFetch } from '../api/client.js'
import { useAuth } from '../auth/useAuth.js'
import ChartSkeleton from '../components/ChartSkeleton.jsx'
import { EmptyState, FeedbackMessage, LoadingState } from '../components/PageState.jsx'

const getTenantIdentifier = (tenant) => tenant?.tenant_id || tenant?.id || ''

const buildBuildingsPath = (tenantId, isAdmin) => {
  const params = new URLSearchParams()
  if (tenantId && isAdmin) params.set('tenant_id', tenantId)
  return `/buildings${params.toString() ? `?${params.toString()}` : ''}`
}

const buildMeteoPath = (tenantId, siteId) => {
  const params = new URLSearchParams()
  if (tenantId) params.set('tenant_id', tenantId)
  if (siteId) params.set('site_id', siteId)
  return `/meteo/summary?${params.toString()}`
}

const formatNumber = (value, suffix, digits = 1) => {
  if (value === null || value === undefined) return '-'
  return `${Number(value).toLocaleString(undefined, {
    maximumFractionDigits: digits,
  })}${suffix}`
}

const formatDateTime = (value) => {
  if (!value) return '-'
  const parsed = new Date(value)
  if (Number.isNaN(parsed.getTime())) return value
  return parsed.toLocaleString()
}

const Meteo = () => {
  const { user } = useAuth()
  const [tenants, setTenants] = useState([])
  const [selectedTenant, setSelectedTenant] = useState('')
  const [buildings, setBuildings] = useState([])
  const [selectedSite, setSelectedSite] = useState('')
  const [summary, setSummary] = useState(null)
  const [loading, setLoading] = useState(true)
  const [summaryLoading, setSummaryLoading] = useState(false)
  const [buildingsLoading, setBuildingsLoading] = useState(false)
  const [error, setError] = useState(null)

  const isAdmin = user?.role === 'vkallpa_admin'
  const selectedTenantName = useMemo(() => {
    const tenant = tenants.find((item) => getTenantIdentifier(item) === selectedTenant)
    return tenant?.name || user?.company?.name || 'Tenant'
  }, [selectedTenant, tenants, user])

  const hourly = useMemo(() => summary?.hourly || [], [summary])
  const daily = useMemo(() => summary?.daily || [], [summary])

  const loadSummary = useCallback(async () => {
    if (!selectedTenant) {
      setSummary(null)
      return
    }

    setSummaryLoading(true)
    setError(null)

    try {
      const response = await apiFetch(buildMeteoPath(selectedTenant, selectedSite))
      setSummary(response)
    } catch {
      setSummary(null)
      setError('No se pudo cargar la prevision meteorologica.')
    } finally {
      setSummaryLoading(false)
    }
  }, [selectedSite, selectedTenant])

  useEffect(() => {
    const loadTenants = async () => {
      setLoading(true)
      setError(null)

      try {
        if (isAdmin) {
          const response = await apiFetch('/tenants')
          const tenantItems = response.items || []
          setTenants(tenantItems)
          setSelectedTenant(getTenantIdentifier(tenantItems[0]))
          return
        }

        if (user?.company) {
          setTenants([user.company])
          setSelectedTenant(getTenantIdentifier(user.company))
        }
      } catch {
        setError('No se pudieron cargar los tenants.')
      } finally {
        setLoading(false)
      }
    }

    loadTenants()
  }, [isAdmin, user])

  useEffect(() => {
    const loadBuildings = async () => {
      if (!selectedTenant) {
        setBuildings([])
        return
      }

      setBuildingsLoading(true)
      try {
        const response = await apiFetch(buildBuildingsPath(selectedTenant, isAdmin))
        setBuildings(response.items || [])
      } catch {
        setBuildings([])
        setError('No se pudieron cargar los edificios.')
      } finally {
        setBuildingsLoading(false)
      }
    }

    setSelectedSite('')
    loadBuildings()
  }, [isAdmin, selectedTenant])

  useEffect(() => {
    loadSummary()
  }, [loadSummary])

  if (loading) {
    return <LoadingState title="Cargando meteo" />
  }

  return (
    <div className="page meteo-page">
      {error && <FeedbackMessage variant="error">{error}</FeedbackMessage>}

      <section className="panel module-command-panel">
        <div className="panel-header">
          <div>
            <h3>Meteo energetica</h3>
            <p className="panel-subtitle">{selectedTenantName}</p>
          </div>

          {isAdmin && (
            <div className="tenant-selector">
              <label>Tenant</label>
              <select
                value={selectedTenant}
                onChange={(event) => setSelectedTenant(event.target.value)}
              >
                {tenants.map((tenant) => (
                  <option key={tenant.id} value={getTenantIdentifier(tenant)}>
                    {tenant.name}
                  </option>
                ))}
              </select>
            </div>
          )}
        </div>

        <div className="filters module-filters">
          <div>
            <label>Edificio</label>
            <select
              disabled={buildingsLoading}
              value={selectedSite}
              onChange={(event) => setSelectedSite(event.target.value)}
            >
              <option value="">Principal</option>
              {buildings.map((building) => (
                <option key={building.id} value={building.id}>
                  {building.label}
                </option>
              ))}
            </select>
          </div>
          <button
            className="btn-primary"
            disabled={summaryLoading || !selectedTenant}
            onClick={loadSummary}
            type="button"
          >
            {summaryLoading ? 'Actualizando' : 'Actualizar'}
          </button>
        </div>
      </section>

      <section className="kpi-grid module-kpi-grid">
        <div className="kpi">
          <p>Temperatura</p>
          <strong>{formatNumber(summary?.current?.temperature_c, ' °C')}</strong>
          <span className="kpi-meta">{formatDateTime(summary?.current?.time)}</span>
        </div>
        <div className="kpi">
          <p>Humedad</p>
          <strong>{formatNumber(summary?.current?.humidity_pct, '%', 0)}</strong>
          <span className="kpi-meta">{summary?.location?.label || '-'}</span>
        </div>
        <div className="kpi">
          <p>Precipitacion</p>
          <strong>{formatNumber(summary?.current?.precipitation_mm, ' mm')}</strong>
          <span className="kpi-meta">actual</span>
        </div>
        <div className="kpi">
          <p>Viento</p>
          <strong>{formatNumber(summary?.current?.wind_speed_kmh, ' km/h')}</strong>
          <span className="kpi-meta">{summary?.source?.provider || '-'}</span>
        </div>
      </section>

      <section className="panel module-chart-panel">
        <div className="panel-header">
          <div>
            <h3>Prevision horaria</h3>
            <p className="panel-subtitle">
              {summary
                ? `${hourly.length} puntos para ${summary.location.label}`
                : 'Esperando datos meteorologicos'}
            </p>
          </div>
          <span className={`status-pill ${summaryLoading ? 'warning' : 'active'}`}>
            {summaryLoading ? 'Cargando' : 'Open-Meteo'}
          </span>
        </div>

        {summaryLoading ? (
          <ChartSkeleton height={360} label="Cargando meteo" />
        ) : !summary ? (
          <EmptyState
            action={
              <button className="btn-secondary" onClick={loadSummary} type="button">
                Reintentar
              </button>
            }
            message="Sin una ubicacion valida no se puede consultar el pronostico."
            title="Sin meteo disponible"
          />
        ) : (
          <div data-testid="meteo-chart">
            <Plot
              data={[
                {
                  type: 'scatter',
                  mode: 'lines+markers',
                  name: 'Temperatura',
                  x: hourly.map((item) => item.time),
                  y: hourly.map((item) => item.temperature_c),
                  line: { color: '#0c323c', width: 3 },
                  marker: { color: '#0c323c', size: 6 },
                },
                {
                  type: 'bar',
                  name: 'Precipitacion',
                  x: hourly.map((item) => item.time),
                  y: hourly.map((item) => item.precipitation_mm),
                  marker: { color: '#3c8f98' },
                  yaxis: 'y2',
                },
              ]}
              layout={{
                height: 360,
                margin: { l: 56, r: 56, t: 12, b: 48 },
                paper_bgcolor: 'transparent',
                plot_bgcolor: 'transparent',
                font: { color: '#0c323c' },
                xaxis: { title: 'Hora' },
                yaxis: { title: '°C' },
                yaxis2: {
                  overlaying: 'y',
                  side: 'right',
                  title: 'mm',
                  rangemode: 'tozero',
                },
                legend: { orientation: 'h', y: 1.12 },
              }}
              config={{ displayModeBar: false, responsive: true }}
              style={{ width: '100%' }}
            />
          </div>
        )}
      </section>

      {daily.length > 0 && (
        <section className="panel">
          <div className="module-table">
            <div className="module-table-row module-table-header">
              <span>Fecha</span>
              <span>Promedio</span>
              <span>Min / Max</span>
              <span>Lluvia</span>
              <span>Viento max</span>
            </div>
            {daily.map((item) => (
              <div className="module-table-row" key={item.date}>
                <strong>{item.date}</strong>
                <span>{formatNumber(item.avg_temperature_c, ' °C')}</span>
                <span>
                  {formatNumber(item.min_temperature_c, ' °C')}
                  {' / '}
                  {formatNumber(item.max_temperature_c, ' °C')}
                </span>
                <span>{formatNumber(item.precipitation_mm, ' mm')}</span>
                <span>{formatNumber(item.max_wind_speed_kmh, ' km/h')}</span>
              </div>
            ))}
          </div>
        </section>
      )}
    </div>
  )
}

export default Meteo
