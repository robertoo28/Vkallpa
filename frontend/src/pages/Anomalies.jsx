import { useCallback, useEffect, useMemo, useState } from 'react'

import { apiFetch } from '../api/client.js'
import { useAuth } from '../auth/useAuth.js'
import { EmptyState, FeedbackMessage, LoadingState } from '../components/PageState.jsx'

const severityLabels = {
  high: 'Haute',
  medium: 'Moyenne',
  low: 'Basse',
}

const statusLabels = {
  pending: 'Pendante',
  in_review: 'En revision',
  resolved: 'Resolue',
}

const emptySummary = {
  total: 0,
  by_status: {
    pending: 0,
    in_review: 0,
    resolved: 0,
  },
  by_severity: {
    high: 0,
    medium: 0,
    low: 0,
  },
}

const defaultFilters = {
  severity: '',
  status: '',
  date_from: '',
  date_to: '',
}

const getTenantIdentifier = (tenant) => tenant?.tenant_id || tenant?.id || ''

const getStatusClass = (status) => {
  if (status === 'resolved') return 'active'
  if (status === 'in_review') return 'info'
  return 'warning'
}

const getSeverityClass = (severity) => {
  if (severity === 'high') return 'inactive'
  if (severity === 'medium') return 'warning'
  return 'active'
}

const mergeSummary = (summary) => ({
  total: summary?.total || 0,
  by_status: {
    ...emptySummary.by_status,
    ...(summary?.by_status || {}),
  },
  by_severity: {
    ...emptySummary.by_severity,
    ...(summary?.by_severity || {}),
  },
})

const buildAnomalyPath = (tenantId, filters) => {
  const params = new URLSearchParams()
  if (tenantId) params.set('tenant_id', tenantId)

  Object.entries(filters).forEach(([key, value]) => {
    if (value) params.set(key, value)
  })

  return `/anomalies?${params.toString()}`
}

const formatDateTime = (value) => {
  if (!value) return 'Sans date'
  const parsed = new Date(value)
  if (Number.isNaN(parsed.getTime())) return 'Sans date'
  return parsed.toLocaleString()
}

const formatEnergy = (value) => {
  if (value === null || value === undefined) return '-'
  return `${Number(value).toLocaleString(undefined, {
    maximumFractionDigits: 1,
  })} kWh`
}

const formatScore = (value) => {
  if (value === null || value === undefined) return '-'
  return Number(value).toFixed(3)
}

const Anomalies = () => {
  const { user } = useAuth()
  const [tenants, setTenants] = useState([])
  const [selectedTenant, setSelectedTenant] = useState('')
  const [filters, setFilters] = useState(defaultFilters)
  const [items, setItems] = useState([])
  const [summary, setSummary] = useState(emptySummary)
  const [drafts, setDrafts] = useState({})
  const [loading, setLoading] = useState(true)
  const [listLoading, setListLoading] = useState(false)
  const [updatingId, setUpdatingId] = useState(null)
  const [error, setError] = useState(null)
  const [notice, setNotice] = useState(null)

  const selectedTenantName = useMemo(() => {
    const tenant = tenants.find((item) => getTenantIdentifier(item) === selectedTenant)
    return tenant?.name || user?.company?.name || 'Tenant'
  }, [selectedTenant, tenants, user])

  const loadAnomalies = useCallback(async () => {
    if (!selectedTenant) {
      setItems([])
      setSummary(emptySummary)
      return
    }

    setListLoading(true)
    setError(null)

    try {
      const response = await apiFetch(buildAnomalyPath(selectedTenant, filters))
      setItems(response.items || [])
      setSummary(mergeSummary(response.summary))
    } catch {
      setError('Impossible de charger les anomalies.')
      setItems([])
      setSummary(emptySummary)
    } finally {
      setListLoading(false)
    }
  }, [filters, selectedTenant])

  useEffect(() => {
    const loadTenants = async () => {
      setLoading(true)
      setError(null)

      try {
        if (user?.role === 'vkallpa_admin') {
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
  }, [user])

  useEffect(() => {
    loadAnomalies()
  }, [loadAnomalies])

  const handleFilterChange = (field, value) => {
    setFilters((current) => ({
      ...current,
      [field]: value,
    }))
  }

  const handleDraftChange = (anomaly, field, value) => {
    setDrafts((current) => ({
      ...current,
      [anomaly.id]: {
        status: current[anomaly.id]?.status || anomaly.status,
        resolution_comment: current[anomaly.id]?.resolution_comment || '',
        [field]: value,
      },
    }))
  }

  const handleStatusUpdate = async (anomaly) => {
    const draft = drafts[anomaly.id] || {
      status: anomaly.status,
      resolution_comment: '',
    }

    setUpdatingId(anomaly.id)
    setError(null)
    setNotice(null)

    try {
      await apiFetch(`/anomalies/${anomaly.id}/status`, {
        method: 'PATCH',
        body: JSON.stringify({
          status: draft.status,
          resolution_comment: draft.resolution_comment || null,
        }),
      })
      setDrafts((current) => {
        const next = { ...current }
        delete next[anomaly.id]
        return next
      })
      setNotice('Statut anomalie mis a jour.')
      await loadAnomalies()
    } catch {
      setError("Impossible de mettre a jour l'anomalie.")
    } finally {
      setUpdatingId(null)
    }
  }

  if (loading) {
    return <LoadingState title="Chargement du panel anomalies" />
  }

  return (
    <div className="page anomalies-page">
      {error && <FeedbackMessage variant="error">{error}</FeedbackMessage>}
      {notice && <FeedbackMessage variant="success">{notice}</FeedbackMessage>}

      <section className="panel">
        <div className="panel-header">
          <div>
            <h3>Panel anomalies</h3>
            <p className="panel-subtitle">{selectedTenantName}</p>
          </div>

          {user?.role === 'vkallpa_admin' && (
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

        <div className="anomaly-summary-grid">
          <div className="anomaly-summary-card">
            <span>Total</span>
            <strong>{summary.total}</strong>
          </div>
          <div className="anomaly-summary-card">
            <span>Haute severite</span>
            <strong>{summary.by_severity.high}</strong>
          </div>
          <div className="anomaly-summary-card">
            <span>Pendantes</span>
            <strong>{summary.by_status.pending}</strong>
          </div>
          <div className="anomaly-summary-card">
            <span>Resolues</span>
            <strong>{summary.by_status.resolved}</strong>
          </div>
        </div>
      </section>

      <section className="panel">
        <div className="filters anomaly-filters">
          <div>
            <label>Severite</label>
            <select
              value={filters.severity}
              onChange={(event) => handleFilterChange('severity', event.target.value)}
            >
              <option value="">Toutes</option>
              {Object.entries(severityLabels).map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label>Statut</label>
            <select
              value={filters.status}
              onChange={(event) => handleFilterChange('status', event.target.value)}
            >
              <option value="">Tous</option>
              {Object.entries(statusLabels).map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label>Debut</label>
            <input
              type="date"
              value={filters.date_from}
              onChange={(event) => handleFilterChange('date_from', event.target.value)}
            />
          </div>
          <div>
            <label>Fin</label>
            <input
              type="date"
              value={filters.date_to}
              onChange={(event) => handleFilterChange('date_to', event.target.value)}
            />
          </div>
          <button
            className="btn-secondary"
            disabled={listLoading || !selectedTenant}
            onClick={loadAnomalies}
            type="button"
          >
            Filtrer
          </button>
        </div>
      </section>

      <section className="panel">
        <div className="panel-header">
          <div>
            <h3>Anomalies detectees</h3>
            <p className="panel-subtitle">{items.length} resultats</p>
          </div>
          <span className={`status-pill ${listLoading ? 'warning' : 'active'}`}>
            {listLoading ? 'Chargement' : 'Actif'}
          </span>
        </div>

        <div className="anomaly-table">
          <div className="anomaly-table-row anomaly-table-header">
            <span>Date</span>
            <span>Site</span>
            <span>Severite</span>
            <span>Statut</span>
            <span>Energie</span>
            <span>Score</span>
            <span>Commentaire</span>
            <span>Action</span>
          </div>

          {items.length === 0 ? (
            <EmptyState
              message="Ajustez les filtres ou entraînez le modèle si vous attendiez des résultats."
              title="Aucune anomalie detectee"
            />
          ) : (
            items.map((item) => {
              const draft = drafts[item.id] || {
                status: item.status,
                resolution_comment: '',
              }
              const siteLabel =
                item.site_label || item.building_label || item.site_id || 'Site'

              return (
                <div
                  className="anomaly-table-row anomaly-row"
                  data-testid={`anomaly-row-${item.id}`}
                  key={item.id}
                >
                  <span>{formatDateTime(item.timestamp)}</span>
                  <strong>{siteLabel}</strong>
                  <span
                    className={`status-pill ${getSeverityClass(item.severity)}`}
                  >
                    {severityLabels[item.severity] || item.severity}
                  </span>
                  <span className={`status-pill ${getStatusClass(item.status)}`}>
                    {statusLabels[item.status] || item.status}
                  </span>
                  <span>{formatEnergy(item.energy_kwh)}</span>
                  <span>{formatScore(item.score)}</span>
                  <input
                    aria-label={`Commentaire ${siteLabel}`}
                    placeholder="Commentaire"
                    value={draft.resolution_comment}
                    onChange={(event) =>
                      handleDraftChange(
                        item,
                        'resolution_comment',
                        event.target.value,
                      )
                    }
                  />
                  <div className="anomaly-row-actions">
                    <select
                      aria-label={`Statut ${siteLabel}`}
                      value={draft.status}
                      onChange={(event) =>
                        handleDraftChange(item, 'status', event.target.value)
                      }
                    >
                      {Object.entries(statusLabels).map(([value, label]) => (
                        <option key={value} value={value}>
                          {label}
                        </option>
                      ))}
                    </select>
                    <button
                      className="btn-primary small"
                      disabled={updatingId === item.id}
                      onClick={() => handleStatusUpdate(item)}
                      type="button"
                    >
                      {updatingId === item.id ? 'En cours' : 'Mettre a jour'}
                    </button>
                  </div>
                </div>
              )
            })
          )}
        </div>
      </section>
    </div>
  )
}

export default Anomalies
