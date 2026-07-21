import { useCallback, useEffect, useMemo, useState } from 'react'
import Plot from 'react-plotly.js'

import { apiFetch } from '../api/client.js'
import { useAuth } from '../auth/useAuth.js'
import ChartSkeleton from '../components/ChartSkeleton.jsx'
import { EmptyState, FeedbackMessage, LoadingState } from '../components/PageState.jsx'

const defaultFilters = {
  site_id: '',
  date_from: '',
  date_to: '',
}

const getTenantIdentifier = (tenant) => tenant?.tenant_id || tenant?.id || ''

const buildBuildingsPath = (tenantId, isAdmin) => {
  const params = new URLSearchParams()
  if (tenantId && isAdmin) params.set('tenant_id', tenantId)
  return `/buildings${params.toString() ? `?${params.toString()}` : ''}`
}

const buildCarbonePath = (tenantId, filters) => {
  const params = new URLSearchParams()
  if (tenantId) params.set('tenant_id', tenantId)
  if (filters.site_id) params.set('site_id', filters.site_id)
  if (filters.date_from) params.set('date_from', filters.date_from)
  if (filters.date_to) params.set('date_to', filters.date_to)
  return `/carbone/summary?${params.toString()}`
}

const formatNumber = (value, suffix = '', digits = 1) => {
  if (value === null || value === undefined) return '-'
  return `${Number(value).toLocaleString(undefined, {
    maximumFractionDigits: digits,
  })}${suffix}`
}

const formatPeriod = (period) => {
  const start = period?.start_date || 'début indisponible'
  const end = period?.end_date || 'fin indisponible'
  return `${start} à ${end}`
}

const Carbone = () => {
  const { user } = useAuth()
  const [tenants, setTenants] = useState([])
  const [selectedTenant, setSelectedTenant] = useState('')
  const [buildings, setBuildings] = useState([])
  const [filters, setFilters] = useState(defaultFilters)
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

  const sites = useMemo(() => summary?.sites || [], [summary])

  const loadSummary = useCallback(async () => {
    if (!selectedTenant) {
      setSummary(null)
      return
    }

    setSummaryLoading(true)
    setError(null)

    try {
      const response = await apiFetch(buildCarbonePath(selectedTenant, filters))
      setSummary(response)
    } catch {
      setSummary(null)
      setError("Impossible de charger l'empreinte carbone.")
    } finally {
      setSummaryLoading(false)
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
        setError('Impossible de charger les tenants.')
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
        setError('Impossible de charger les bâtiments.')
      } finally {
        setBuildingsLoading(false)
      }
    }

    setFilters(defaultFilters)
    loadBuildings()
  }, [isAdmin, selectedTenant])

  useEffect(() => {
    loadSummary()
  }, [loadSummary])

  const handleFilterChange = (field, value) => {
    setFilters((current) => ({
      ...current,
      [field]: value,
    }))
  }

  if (loading) {
    return <LoadingState title="Chargement du carbone" />
  }

  return (
    <div className="page carbone-page">
      {error && <FeedbackMessage variant="error">{error}</FeedbackMessage>}

      <section className="panel module-command-panel">
        <div className="panel-header">
          <div>
            <h3>Empreinte carbone énergétique</h3>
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

        <div className="filters carbone-filters">
          <div>
            <label>Bâtiment</label>
            <select
              disabled={buildingsLoading}
              value={filters.site_id}
              onChange={(event) => handleFilterChange('site_id', event.target.value)}
            >
              <option value="">Tous</option>
              {buildings.map((building) => (
                <option key={building.id} value={building.id}>
                  {building.label}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label>Du</label>
            <input
              type="date"
              value={filters.date_from}
              onChange={(event) =>
                handleFilterChange('date_from', event.target.value)
              }
            />
          </div>
          <div>
            <label>Au</label>
            <input
              type="date"
              value={filters.date_to}
              onChange={(event) => handleFilterChange('date_to', event.target.value)}
            />
          </div>
          <button
            className="btn-primary"
            disabled={summaryLoading || !selectedTenant}
            onClick={loadSummary}
            type="button"
          >
            {summaryLoading ? 'Calcul' : 'Actualiser'}
          </button>
        </div>
      </section>

      <section className="kpi-grid module-kpi-grid">
        <div className="kpi">
          <p>Émissions</p>
          <strong>{formatNumber(summary?.totals?.carbon_tco2e, ' tCO2e', 2)}</strong>
          <span className="kpi-meta">{formatPeriod(summary?.period)}</span>
        </div>
        <div className="kpi">
          <p>Énergie</p>
          <strong>{formatNumber(summary?.totals?.energy_kwh, ' kWh', 0)}</strong>
          <span className="kpi-meta">
            {summary?.totals?.site_count || 0} sites
          </span>
        </div>
        <div className="kpi">
          <p>Facteur</p>
          <strong>
            {formatNumber(
              summary?.emission_factor?.kg_co2e_per_kwh,
              ' kgCO2e/kWh',
              3,
            )}
          </strong>
          <span className="kpi-meta">{summary?.emission_factor?.reference || '-'}</span>
        </div>
        <div className="kpi">
          <p>Coût estimé</p>
          <strong>
            {formatNumber(summary?.totals?.estimated_cost, '', 0)}
            {' '}
            {summary?.totals?.currency || ''}
          </strong>
          <span className="kpi-meta">{summary?.source?.energy || '-'}</span>
        </div>
      </section>

      <section className="panel module-chart-panel">
        <div className="panel-header">
          <div>
            <h3>Émissions par site</h3>
            <p className="panel-subtitle">
              {summary
                ? `${sites.length} sites avec des données de consommation`
                : 'En attente des données carbone'}
            </p>
          </div>
          <span className={`status-pill ${summaryLoading ? 'warning' : 'active'}`}>
            {summaryLoading ? 'Calcul' : 'ADEME'}
          </span>
        </div>

        {summaryLoading ? (
          <ChartSkeleton height={360} label="Calcul de l'empreinte carbone" />
        ) : !summary ? (
          <EmptyState
            action={
              <button className="btn-secondary" onClick={loadSummary} type="button">
                Réessayer
              </button>
            }
            message="Sans consommation électrique, l'empreinte ne peut pas être estimée."
            title="Aucune donnée carbone disponible"
          />
        ) : (
          <div data-testid="carbone-chart">
            <Plot
              data={[
                {
                  type: 'bar',
                  name: 'tCO2e',
                  x: sites.map((site) => site.label),
                  y: sites.map((site) => site.carbon_tco2e),
                  marker: { color: '#0c323c' },
                },
              ]}
              layout={{
                height: 360,
                margin: { l: 56, r: 24, t: 12, b: 64 },
                paper_bgcolor: 'transparent',
                plot_bgcolor: 'transparent',
                font: { color: '#0c323c' },
                xaxis: { title: 'Site' },
                yaxis: { title: 'tCO2e', rangemode: 'tozero' },
              }}
              config={{ displayModeBar: false, responsive: true }}
              style={{ width: '100%' }}
            />
          </div>
        )}
      </section>

      {sites.length > 0 && (
        <section className="panel">
          <div className="module-table">
            <div className="module-table-row module-table-header">
              <span>Site</span>
              <span>Énergie</span>
              <span>Part</span>
              <span>kgCO2e</span>
              <span>tCO2e</span>
            </div>
            {sites.map((site) => (
              <div className="module-table-row" key={site.id}>
                <strong>{site.label}</strong>
                <span>{formatNumber(site.energy_kwh, ' kWh', 0)}</span>
                <span>{formatNumber(site.share_of_total * 100, '%', 1)}</span>
                <span>{formatNumber(site.carbon_kg_co2e, '', 0)}</span>
                <span>{formatNumber(site.carbon_tco2e, '', 2)}</span>
              </div>
            ))}
          </div>
        </section>
      )}
    </div>
  )
}

export default Carbone
