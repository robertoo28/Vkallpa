import { useCallback, useEffect, useMemo, useState } from 'react'

import { API_BASE, apiFetch, getStoredToken } from '../api/client.js'
import { useAuth } from '../auth/useAuth.js'
import { EmptyState, FeedbackMessage, LoadingState } from '../components/PageState.jsx'

const reportTypes = [
  { value: 'executive', label: 'Exécutif' },
  { value: 'detailed', label: 'Détaillé' },
  { value: 'compliance', label: 'Conformité réglementaire' },
]

const reportFormats = [
  { value: 'pdf', label: 'PDF' },
  { value: 'excel', label: 'Excel' },
]

const metricOptions = [
  { value: 'consumption', label: 'Consommation' },
  { value: 'cost', label: 'Coût' },
  { value: 'carbon', label: 'Carbone' },
  { value: 'anomalies', label: 'Anomalies' },
]

const defaultForm = {
  report_type: 'executive',
  format: 'pdf',
  date_from: '',
  date_to: '',
  metrics: metricOptions.map((metric) => metric.value),
}

const typeLabels = Object.fromEntries(reportTypes.map((item) => [item.value, item.label]))
const formatLabels = Object.fromEntries(
  reportFormats.map((item) => [item.value, item.label]),
)

const getTenantIdentifier = (tenant) => tenant?.tenant_id || tenant?.id || ''

const buildReportsPath = (tenantId) => {
  const params = new URLSearchParams()
  if (tenantId) params.set('tenant_id', tenantId)
  return `/reports${params.toString() ? `?${params.toString()}` : ''}`
}

const formatDateTime = (value) => {
  if (!value) return 'Date indisponible'
  const parsed = new Date(value)
  if (Number.isNaN(parsed.getTime())) return 'Date indisponible'
  return parsed.toLocaleString()
}

const formatPeriod = (period) => {
  const start = period?.start_date || 'début indisponible'
  const end = period?.end_date || 'fin indisponible'
  return `${start} à ${end}`
}

const formatFileSize = (value) => {
  if (!value) return '0 KB'
  if (value < 1024 * 1024) return `${Math.ceil(value / 1024)} KB`
  return `${(value / (1024 * 1024)).toFixed(1)} MB`
}

const buildDownloadUrl = (downloadUrl) => {
  if (downloadUrl.startsWith('http') || downloadUrl.startsWith(API_BASE)) {
    return downloadUrl
  }
  if (downloadUrl.startsWith('/api/') && API_BASE.startsWith('http')) {
    return `${new URL(API_BASE).origin}${downloadUrl}`
  }
  if (downloadUrl.startsWith('/api/')) {
    return downloadUrl
  }
  return `${API_BASE}${downloadUrl}`
}

const Reports = () => {
  const { user } = useAuth()
  const [tenants, setTenants] = useState([])
  const [selectedTenant, setSelectedTenant] = useState('')
  const [form, setForm] = useState(defaultForm)
  const [reports, setReports] = useState([])
  const [loading, setLoading] = useState(true)
  const [historyLoading, setHistoryLoading] = useState(false)
  const [generating, setGenerating] = useState(false)
  const [downloadingId, setDownloadingId] = useState(null)
  const [error, setError] = useState(null)
  const [notice, setNotice] = useState(null)

  const selectedTenantName = useMemo(() => {
    const tenant = tenants.find((item) => getTenantIdentifier(item) === selectedTenant)
    return tenant?.name || user?.company?.name || 'Tenant'
  }, [selectedTenant, tenants, user])

  const latestReport = reports[0]

  const loadHistory = useCallback(async () => {
    if (!selectedTenant) {
      setReports([])
      return
    }

    setHistoryLoading(true)
    setError(null)

    try {
      const response = await apiFetch(buildReportsPath(selectedTenant))
      setReports(response.items || [])
    } catch {
      setReports([])
      setError("Impossible de charger l'historique des rapports.")
    } finally {
      setHistoryLoading(false)
    }
  }, [selectedTenant])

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
    loadHistory()
  }, [loadHistory])

  const handleFormChange = (field, value) => {
    setForm((current) => ({
      ...current,
      [field]: value,
    }))
  }

  const handleMetricToggle = (metric) => {
    setForm((current) => {
      const enabled = current.metrics.includes(metric)
      const metrics = enabled
        ? current.metrics.filter((item) => item !== metric)
        : [...current.metrics, metric]

      return {
        ...current,
        metrics: metrics.length ? metrics : [metric],
      }
    })
  }

  const handleGenerate = async () => {
    if (!selectedTenant) return

    setGenerating(true)
    setError(null)
    setNotice(null)

    try {
      const payload = {
        tenant_id: selectedTenant,
        report_type: form.report_type,
        format: form.format,
        metrics: form.metrics,
        date_from: form.date_from || null,
        date_to: form.date_to || null,
      }
      const response = await apiFetch('/reports', {
        method: 'POST',
        body: JSON.stringify(payload),
      })
      setReports((current) => [response, ...current])
      setNotice("Rapport généré et enregistré dans l'historique.")
    } catch {
      setError('Impossible de générer le rapport.')
    } finally {
      setGenerating(false)
    }
  }

  const handleDownload = async (report) => {
    setDownloadingId(report.id)
    setError(null)

    try {
      const response = await fetch(buildDownloadUrl(report.download_url), {
        headers: {
          Authorization: `Bearer ${getStoredToken()}`,
        },
      })
      if (!response.ok) {
        throw new Error('Download failed')
      }
      const blob = await response.blob()
      const url = window.URL.createObjectURL(blob)
      const link = document.createElement('a')
      link.href = url
      link.download = report.filename
      document.body.appendChild(link)
      link.click()
      link.remove()
      window.URL.revokeObjectURL(url)
    } catch {
      setError('Impossible de télécharger le rapport.')
    } finally {
      setDownloadingId(null)
    }
  }

  if (loading) {
    return <LoadingState title="Chargement des rapports" />
  }

  return (
    <div className="page reports-page">
      {error && <FeedbackMessage variant="error">{error}</FeedbackMessage>}
      {notice && <FeedbackMessage variant="success">{notice}</FeedbackMessage>}

      <section className="panel reports-command-panel">
        <div className="panel-header">
          <div>
            <h3>Générateur de rapports</h3>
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

        <div className="reports-generator-grid">
          <div>
            <label>Type</label>
            <select
              value={form.report_type}
              onChange={(event) => handleFormChange('report_type', event.target.value)}
            >
              {reportTypes.map((item) => (
                <option key={item.value} value={item.value}>
                  {item.label}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label>Format</label>
            <select
              value={form.format}
              onChange={(event) => handleFormChange('format', event.target.value)}
            >
              {reportFormats.map((item) => (
                <option key={item.value} value={item.value}>
                  {item.label}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label>Du</label>
            <input
              type="date"
              value={form.date_from}
              onChange={(event) => handleFormChange('date_from', event.target.value)}
            />
          </div>
          <div>
            <label>Au</label>
            <input
              type="date"
              value={form.date_to}
              onChange={(event) => handleFormChange('date_to', event.target.value)}
            />
          </div>
          <button
            className="btn-primary"
            disabled={generating || !selectedTenant}
            onClick={handleGenerate}
            type="button"
          >
            {generating ? 'Génération' : 'Générer'}
          </button>
        </div>

        <div className="reports-metric-grid">
          {metricOptions.map((metric) => (
            <label className="checkbox-item" key={metric.value}>
              <input
                checked={form.metrics.includes(metric.value)}
                onChange={() => handleMetricToggle(metric.value)}
                type="checkbox"
              />
              <span>{metric.label}</span>
            </label>
          ))}
        </div>
      </section>

      <section className="panel">
        <div className="report-snapshot-grid">
          <div>
            <span>Dernier rapport</span>
            <strong>{latestReport ? typeLabels[latestReport.report_type] : '-'}</strong>
          </div>
          <div>
            <span>Format</span>
            <strong>{latestReport ? formatLabels[latestReport.format] : '-'}</strong>
          </div>
          <div>
            <span>Historique</span>
            <strong>{reports.length}</strong>
          </div>
          <div>
            <span>État</span>
            <strong>{historyLoading ? 'Chargement' : 'Prêt'}</strong>
          </div>
        </div>
      </section>

      <section className="panel">
        <div className="panel-header">
          <div>
            <h3>Historique des rapports</h3>
            <p className="panel-subtitle">{reports.length} fichiers générés</p>
          </div>
          <button
            className="btn-secondary"
            disabled={historyLoading || !selectedTenant}
            onClick={loadHistory}
            type="button"
          >
            Actualiser
          </button>
        </div>

        <div className="report-history-table">
          <div className="report-history-row report-history-header">
            <span>Fichier</span>
            <span>Type</span>
            <span>Période</span>
            <span>Date</span>
            <span>Taille</span>
            <span>Action</span>
          </div>

          {reports.length === 0 ? (
            <EmptyState
              message="Générez un PDF ou un fichier Excel pour le conserver dans l'historique du tenant."
              title="Aucun rapport généré"
            />
          ) : (
            reports.map((report) => (
              <div
                className="report-history-row"
                data-testid={`report-row-${report.id}`}
                key={report.id}
              >
                <strong>{report.filename}</strong>
                <span>
                  {typeLabels[report.report_type] || report.report_type}
                  {' · '}
                  {formatLabels[report.format] || report.format}
                </span>
                <span>{formatPeriod(report.period)}</span>
                <span>{formatDateTime(report.created_at)}</span>
                <span>{formatFileSize(report.file_size)}</span>
                <button
                  className="btn-secondary small"
                  disabled={downloadingId === report.id}
                  onClick={() => handleDownload(report)}
                  type="button"
                >
                  {downloadingId === report.id
                    ? 'Téléchargement'
                    : 'Télécharger'}
                </button>
              </div>
            ))
          )}
        </div>
      </section>
    </div>
  )
}

export default Reports
