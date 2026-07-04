import { useCallback, useEffect, useMemo, useState } from 'react'
import Plot from 'react-plotly.js'

import { apiFetch } from '../api/client.js'
import { useAuth } from '../auth/useAuth.js'
import ChartSkeleton from '../components/ChartSkeleton.jsx'
import { EmptyState, FeedbackMessage, LoadingState } from '../components/PageState.jsx'

const horizonOptions = [
  { value: '12', label: '12 horas' },
  { value: '24', label: '24 horas' },
  { value: '48', label: '48 horas' },
  { value: '72', label: '72 horas' },
  { value: '168', label: '7 dias' },
]

const defaultFilters = {
  building_id: '',
  site_id: '',
  horizon_hours: '24',
}

const getTenantIdentifier = (tenant) => tenant?.tenant_id || tenant?.id || ''

const buildForecastPath = (tenantId, filters) => {
  const params = new URLSearchParams({
    horizon_hours: filters.horizon_hours,
  })
  if (tenantId) params.set('tenant_id', tenantId)
  if (filters.building_id) params.set('building_id', filters.building_id)
  if (filters.site_id.trim()) params.set('site_id', filters.site_id.trim())
  return `/prediction/forecast?${params.toString()}`
}

const buildBuildingsPath = (tenantId, isAdmin) => {
  const params = new URLSearchParams()
  if (tenantId && isAdmin) params.set('tenant_id', tenantId)
  return `/buildings${params.toString() ? `?${params.toString()}` : ''}`
}

const formatEnergy = (value) => {
  if (value === null || value === undefined) return '-'
  return `${Number(value).toLocaleString(undefined, {
    maximumFractionDigits: 1,
  })} kWh`
}

const formatPercent = (value) => {
  if (value === null || value === undefined) return '-'
  return `${Number(value).toFixed(1)}%`
}

const formatDateTime = (value) => {
  if (!value) return '-'
  const parsed = new Date(value)
  if (Number.isNaN(parsed.getTime())) return '-'
  return parsed.toLocaleString()
}

const sumValues = (items, field) =>
  items.reduce((total, item) => total + Number(item[field] || 0), 0)

const Prediction = () => {
  const { user } = useAuth()
  const [tenants, setTenants] = useState([])
  const [selectedTenant, setSelectedTenant] = useState('')
  const [buildings, setBuildings] = useState([])
  const [filters, setFilters] = useState(defaultFilters)
  const [forecastData, setForecastData] = useState(null)
  const [loading, setLoading] = useState(true)
  const [forecastLoading, setForecastLoading] = useState(false)
  const [buildingsLoading, setBuildingsLoading] = useState(false)
  const [error, setError] = useState(null)

  const isAdmin = user?.role === 'vkallpa_admin'
  const selectedTenantName = useMemo(() => {
    const tenant = tenants.find((item) => getTenantIdentifier(item) === selectedTenant)
    return tenant?.name || user?.company?.name || 'Tenant'
  }, [selectedTenant, tenants, user])

  const forecastItems = useMemo(
    () => forecastData?.forecast || [],
    [forecastData],
  )
  const historicalItems = useMemo(
    () => forecastData?.historical || [],
    [forecastData],
  )
  const nextTotal = useMemo(
    () => sumValues(forecastItems, 'predicted_energy_kwh'),
    [forecastItems],
  )
  const nextAverage = forecastItems.length ? nextTotal / forecastItems.length : 0
  const nextPeak = Math.max(
    0,
    ...forecastItems.map((item) => Number(item.predicted_energy_kwh || 0)),
  )

  const loadForecast = useCallback(async () => {
    if (!selectedTenant) {
      setForecastData(null)
      return
    }

    setForecastLoading(true)
    setError(null)

    try {
      const response = await apiFetch(buildForecastPath(selectedTenant, filters))
      setForecastData(response)
    } catch {
      setForecastData(null)
      setError(
        'No se pudo generar el forecast. Revisa datos historicos y filtros.',
      )
    } finally {
      setForecastLoading(false)
    }
  }, [filters, selectedTenant])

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

    setFilters(defaultFilters)
    loadBuildings()
  }, [isAdmin, selectedTenant])

  useEffect(() => {
    loadForecast()
  }, [loadForecast])

  const handleFilterChange = (field, value) => {
    setFilters((current) => ({
      ...current,
      [field]: value,
    }))
  }

  if (loading) {
    return <LoadingState title="Cargando prediction" />
  }

  return (
    <div className="page prediction-page">
      {error && <FeedbackMessage variant="error">{error}</FeedbackMessage>}

      <section className="panel prediction-command-panel">
        <div className="panel-header">
          <div>
            <h3>Pronostico energetico</h3>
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

        <div className="filters prediction-filters">
          <div>
            <label>Edificio</label>
            <select
              disabled={buildingsLoading}
              value={filters.building_id}
              onChange={(event) =>
                handleFilterChange('building_id', event.target.value)
              }
            >
              <option value="">Todos</option>
              {buildings.map((building) => (
                <option key={building.id} value={building.id}>
                  {building.label}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label>Sitio</label>
            <input
              placeholder="Opcional"
              value={filters.site_id}
              onChange={(event) => handleFilterChange('site_id', event.target.value)}
            />
          </div>
          <div>
            <label>Horizonte</label>
            <select
              value={filters.horizon_hours}
              onChange={(event) =>
                handleFilterChange('horizon_hours', event.target.value)
              }
            >
              {horizonOptions.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </select>
          </div>
          <button
            className="btn-primary"
            disabled={forecastLoading || !selectedTenant}
            onClick={loadForecast}
            type="button"
          >
            {forecastLoading ? 'Calculando' : 'Actualizar forecast'}
          </button>
        </div>
      </section>

      <section className="kpi-grid prediction-kpi-grid">
        <div className="kpi">
          <p>Energia proyectada</p>
          <strong>{formatEnergy(nextTotal)}</strong>
          <span className="kpi-meta">{filters.horizon_hours} horas</span>
        </div>
        <div className="kpi">
          <p>Promedio previsto</p>
          <strong>{formatEnergy(nextAverage)}</strong>
          <span className="kpi-meta">por hora</span>
        </div>
        <div className="kpi">
          <p>Pico previsto</p>
          <strong>{formatEnergy(nextPeak)}</strong>
          <span className="kpi-meta">maximo del horizonte</span>
        </div>
        <div className="kpi">
          <p>Error validacion</p>
          <strong>{formatPercent(forecastData?.metrics?.mape_pct)}</strong>
          <span className="kpi-meta">
            MAE {formatEnergy(forecastData?.metrics?.mae_kwh)}
          </span>
        </div>
      </section>

      <section className="panel prediction-chart-panel">
        <div className="panel-header">
          <div>
            <h3>Historico vs forecast</h3>
            <p className="panel-subtitle">
              {forecastData
                ? `${historicalItems.length} puntos historicos y ${forecastItems.length} previstos`
                : 'Esperando datos de forecasting'}
            </p>
          </div>
          <span className={`status-pill ${forecastLoading ? 'warning' : 'active'}`}>
            {forecastLoading ? 'Calculando' : 'ML activo'}
          </span>
        </div>

        {forecastLoading ? (
          <ChartSkeleton height={430} label="Cargando forecast" />
        ) : !forecastData ? (
          <EmptyState
            action={
              <button className="btn-secondary" onClick={loadForecast} type="button">
                Reintentar
              </button>
            }
            message="Sin una serie historica suficiente no se puede entrenar el modelo."
            title="Sin forecast disponible"
          />
        ) : (
          <div data-testid="forecast-chart">
            <Plot
              data={[
                {
                  type: 'scatter',
                  mode: 'lines',
                  name: 'Historico',
                  x: historicalItems.map((item) => item.timestamp),
                  y: historicalItems.map((item) => item.energy_kwh),
                  line: { color: '#0c323c', width: 2 },
                },
                {
                  type: 'scatter',
                  mode: 'lines',
                  name: 'Limite superior',
                  x: forecastItems.map((item) => item.timestamp),
                  y: forecastItems.map((item) => item.upper_bound_kwh),
                  line: { width: 0 },
                  showlegend: false,
                  hoverinfo: 'skip',
                },
                {
                  type: 'scatter',
                  mode: 'lines',
                  name: 'Intervalo',
                  x: forecastItems.map((item) => item.timestamp),
                  y: forecastItems.map((item) => item.lower_bound_kwh),
                  fill: 'tonexty',
                  fillcolor: 'rgba(225, 130, 34, 0.18)',
                  line: { width: 0 },
                },
                {
                  type: 'scatter',
                  mode: 'lines+markers',
                  name: 'Forecast',
                  x: forecastItems.map((item) => item.timestamp),
                  y: forecastItems.map((item) => item.predicted_energy_kwh),
                  line: { color: '#e18222', dash: 'dash', width: 3 },
                  marker: { color: '#e18222', size: 6 },
                },
              ]}
              layout={{
                height: 430,
                margin: { l: 56, r: 24, t: 12, b: 46 },
                paper_bgcolor: 'transparent',
                plot_bgcolor: 'transparent',
                font: { color: '#0c323c' },
                xaxis: { title: 'Tiempo' },
                yaxis: { title: 'kWh' },
                legend: { orientation: 'h', y: 1.1 },
              }}
              config={{ displayModeBar: false, responsive: true }}
              style={{ width: '100%' }}
            />
          </div>
        )}
      </section>

      {forecastData && (
        <section className="panel">
          <div className="prediction-model-grid">
            <div>
              <span>Modelo</span>
              <strong>{forecastData.model_metadata.model_type}</strong>
            </div>
            <div>
              <span>Entrenamiento</span>
              <strong>{forecastData.model_metadata.training_points}</strong>
            </div>
            <div>
              <span>Rango historico</span>
              <strong>
                {formatDateTime(forecastData.model_metadata.training_start)}
                {' - '}
                {formatDateTime(forecastData.model_metadata.training_end)}
              </strong>
            </div>
            <div>
              <span>Variables</span>
              <strong>{forecastData.model_metadata.feature_columns.length}</strong>
            </div>
          </div>
        </section>
      )}
    </div>
  )
}

export default Prediction
