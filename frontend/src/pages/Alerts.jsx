import { useCallback, useEffect, useMemo, useState } from 'react'

import { apiFetch } from '../api/client.js'
import { useAuth } from '../auth/useAuth.js'
import { EmptyState, FeedbackMessage, LoadingState } from '../components/PageState.jsx'

const conditionOptions = [
  { value: 'consumption_threshold', label: 'Consommation dépassée' },
  { value: 'cost_threshold', label: 'Coût dépassé' },
  { value: 'anomaly_severity', label: 'Anomalie détectée' },
]

const severityOptions = [
  { value: 'high', label: 'Élevée' },
  { value: 'medium', label: 'Moyenne ou supérieure' },
  { value: 'low', label: 'Toute gravité' },
]

const channelOptions = [
  { value: 'in_app', label: 'In-app' },
  { value: 'email', label: 'Email' },
]

const defaultForm = {
  name: '',
  condition_type: 'consumption_threshold',
  threshold: '5000',
  severity: 'high',
  channels: ['in_app'],
  recipients: '',
  active: true,
}

const conditionLabels = Object.fromEntries(
  conditionOptions.map((item) => [item.value, item.label]),
)

const severityLabels = Object.fromEntries(
  severityOptions.map((item) => [item.value, item.label]),
)

const getTenantIdentifier = (tenant) => tenant?.tenant_id || tenant?.id || ''

const usesThreshold = (conditionType) =>
  conditionType === 'consumption_threshold' || conditionType === 'cost_threshold'

const buildTenantPath = (basePath, tenantId) => {
  const params = new URLSearchParams()
  if (tenantId) params.set('tenant_id', tenantId)
  return `${basePath}${params.toString() ? `?${params.toString()}` : ''}`
}

const formatDateTime = (value) => {
  if (!value) return 'Date indisponible'
  const parsed = new Date(value)
  if (Number.isNaN(parsed.getTime())) return 'Date indisponible'
  return parsed.toLocaleString()
}

const parseRecipients = (value) =>
  value
    .split(/[\n,;]+/)
    .map((item) => item.trim().toLowerCase())
    .filter(Boolean)

const formatRecipients = (recipients) => recipients.join(', ')

const Alerts = () => {
  const { user } = useAuth()
  const [tenants, setTenants] = useState([])
  const [selectedTenant, setSelectedTenant] = useState('')
  const [form, setForm] = useState(defaultForm)
  const [rules, setRules] = useState([])
  const [notifications, setNotifications] = useState([])
  const [notificationSummary, setNotificationSummary] = useState({
    unread_count: 0,
    total_count: 0,
  })
  const [loading, setLoading] = useState(true)
  const [rulesLoading, setRulesLoading] = useState(false)
  const [saving, setSaving] = useState(false)
  const [updatingId, setUpdatingId] = useState(null)
  const [error, setError] = useState(null)
  const [notice, setNotice] = useState(null)

  const selectedTenantName = useMemo(() => {
    const tenant = tenants.find((item) => getTenantIdentifier(item) === selectedTenant)
    return tenant?.name || user?.company?.name || 'Tenant'
  }, [selectedTenant, tenants, user])

  const loadRules = useCallback(async () => {
    if (!selectedTenant) {
      setRules([])
      return
    }

    setRulesLoading(true)
    setError(null)

    try {
      const response = await apiFetch(buildTenantPath('/alerts', selectedTenant))
      setRules(response.items || [])
    } catch {
      setRules([])
      setError("Impossible de charger les règles d'alerte.")
    } finally {
      setRulesLoading(false)
    }
  }, [selectedTenant])

  const loadNotifications = useCallback(async () => {
    if (!selectedTenant) {
      setNotifications([])
      setNotificationSummary({ unread_count: 0, total_count: 0 })
      return
    }

    try {
      const response = await apiFetch(
        buildTenantPath('/notifications', selectedTenant),
      )
      setNotifications(response.items || [])
      setNotificationSummary(
        response.summary || { unread_count: 0, total_count: 0 },
      )
    } catch {
      setNotifications([])
      setNotificationSummary({ unread_count: 0, total_count: 0 })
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
    if (!user?.username) return
    setForm((current) => {
      if (current.recipients) return current
      return { ...current, recipients: user.username }
    })
  }, [user])

  useEffect(() => {
    loadRules()
    loadNotifications()
  }, [loadNotifications, loadRules])

  const handleFormChange = (field, value) => {
    setForm((current) => ({
      ...current,
      [field]: value,
    }))
  }

  const handleChannelToggle = (channel) => {
    setForm((current) => {
      const enabled = current.channels.includes(channel)
      const channels = enabled
        ? current.channels.filter((item) => item !== channel)
        : [...current.channels, channel]

      return {
        ...current,
        channels: channels.length ? channels : [channel],
      }
    })
  }

  const buildPayload = () => ({
    tenant_id: selectedTenant,
    name: form.name,
    condition_type: form.condition_type,
    threshold: usesThreshold(form.condition_type) ? Number(form.threshold) : null,
    severity: usesThreshold(form.condition_type) ? null : form.severity,
    channels: form.channels,
    recipients: parseRecipients(form.recipients),
    active: form.active,
  })

  const handleCreateRule = async () => {
    if (!selectedTenant) return

    setSaving(true)
    setError(null)
    setNotice(null)

    try {
      const response = await apiFetch('/alerts', {
        method: 'POST',
        body: JSON.stringify(buildPayload()),
      })
      setRules((current) => [response, ...current])
      setForm((current) => ({
        ...defaultForm,
        recipients: current.recipients,
      }))
      setNotice("Règle d'alerte créée.")
    } catch {
      setError("Impossible d'enregistrer la règle d'alerte.")
    } finally {
      setSaving(false)
    }
  }

  const handleToggleRule = async (rule) => {
    setUpdatingId(rule.id)
    setError(null)
    setNotice(null)

    try {
      const response = await apiFetch(`/alerts/${rule.id}`, {
        method: 'PATCH',
        body: JSON.stringify({ active: !rule.active }),
      })
      setRules((current) =>
        current.map((item) => (item.id === response.id ? response : item)),
      )
      setNotice(response.active ? 'Règle activée.' : 'Règle mise en pause.')
    } catch {
      setError('Impossible de mettre à jour la règle.')
    } finally {
      setUpdatingId(null)
    }
  }

  const handleMarkRead = async (notification) => {
    setUpdatingId(notification.id)
    try {
      const response = await apiFetch(`/notifications/${notification.id}/read`, {
        method: 'PATCH',
      })
      setNotifications((current) =>
        current.map((item) => (item.id === response.id ? response : item)),
      )
      await loadNotifications()
    } catch {
      setError('Impossible de marquer la notification comme lue.')
    } finally {
      setUpdatingId(null)
    }
  }

  if (loading) {
    return <LoadingState title="Chargement des règles et des notifications" />
  }

  return (
    <div className="page alerts-page">
      {error && <FeedbackMessage variant="error">{error}</FeedbackMessage>}
      {notice && <FeedbackMessage variant="success">{notice}</FeedbackMessage>}

      <section className="panel alerts-command-panel">
        <div className="panel-header">
          <div>
            <h3>Règles d'alerte</h3>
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

        <div className="alerts-rule-form">
          <div>
            <label>Nom</label>
            <input
              value={form.name}
              onChange={(event) => handleFormChange('name', event.target.value)}
              placeholder="Pic de consommation du campus"
            />
          </div>
          <div>
            <label>Condition</label>
            <select
              value={form.condition_type}
              onChange={(event) =>
                handleFormChange('condition_type', event.target.value)
              }
            >
              {conditionOptions.map((item) => (
                <option key={item.value} value={item.value}>
                  {item.label}
                </option>
              ))}
            </select>
          </div>

          {usesThreshold(form.condition_type) ? (
            <div>
              <label>Seuil</label>
              <input
                min="0"
                step="0.01"
                type="number"
                value={form.threshold}
                onChange={(event) =>
                  handleFormChange('threshold', event.target.value)
                }
              />
            </div>
          ) : (
            <div>
              <label>Gravité minimale</label>
              <select
                value={form.severity}
                onChange={(event) =>
                  handleFormChange('severity', event.target.value)
                }
              >
                {severityOptions.map((item) => (
                  <option key={item.value} value={item.value}>
                    {item.label}
                  </option>
                ))}
              </select>
            </div>
          )}

          <div className="alerts-recipients-field">
            <label>Destinataires</label>
            <textarea
              value={form.recipients}
              onChange={(event) =>
                handleFormChange('recipients', event.target.value)
              }
              rows="3"
              placeholder="operations@entreprise.com, energie@entreprise.com"
            />
          </div>

          <div className="alerts-channel-grid">
            {channelOptions.map((channel) => (
              <label className="checkbox-item" key={channel.value}>
                <input
                  checked={form.channels.includes(channel.value)}
                  onChange={() => handleChannelToggle(channel.value)}
                  type="checkbox"
                />
                <span>{channel.label}</span>
              </label>
            ))}
            <label className="checkbox-item">
              <input
                checked={form.active}
                onChange={(event) =>
                  handleFormChange('active', event.target.checked)
                }
                type="checkbox"
              />
              <span>Active</span>
            </label>
          </div>

          <button
            className="btn-primary"
            disabled={saving || !selectedTenant}
            onClick={handleCreateRule}
            type="button"
          >
            {saving ? 'Enregistrement' : 'Créer la règle'}
          </button>
        </div>
      </section>

      <section className="panel">
        <div className="alert-snapshot-grid">
          <div>
            <span>Règles actives</span>
            <strong>{rules.filter((rule) => rule.active).length}</strong>
          </div>
          <div>
            <span>Total des règles</span>
            <strong>{rules.length}</strong>
          </div>
          <div>
            <span>Non lues</span>
            <strong>{notificationSummary.unread_count}</strong>
          </div>
          <div>
            <span>État</span>
            <strong>{rulesLoading ? 'Chargement' : 'Prêt'}</strong>
          </div>
        </div>
      </section>

      <section className="panel">
        <div className="panel-header">
          <div>
            <h3>Règles configurées</h3>
            <p className="panel-subtitle">{rules.length} règles</p>
          </div>
          <button
            className="btn-secondary"
            disabled={rulesLoading || !selectedTenant}
            onClick={loadRules}
            type="button"
          >
            Actualiser
          </button>
        </div>

        <div className="alerts-rule-table">
          <div className="alerts-rule-row alerts-rule-header">
            <span>Règle</span>
            <span>Condition</span>
            <span>Destination</span>
            <span>Canaux</span>
            <span>Événements</span>
            <span>État</span>
            <span>Action</span>
          </div>

          {rules.length === 0 ? (
            <EmptyState
              message="Créez une règle pour déclencher des alertes de consommation, de coût ou d'anomalie."
              title="Aucune règle configurée"
            />
          ) : (
            rules.map((rule) => (
              <div
                className="alerts-rule-row"
                data-testid={`alert-rule-${rule.id}`}
                key={rule.id}
              >
                <strong>{rule.name}</strong>
                <span>
                  {conditionLabels[rule.condition_type] || rule.condition_type}
                  {rule.threshold ? ` > ${rule.threshold}` : ''}
                  {rule.severity ? ` ${severityLabels[rule.severity]}` : ''}
                </span>
                <span>{formatRecipients(rule.recipients)}</span>
                <span>{rule.channels.join(', ')}</span>
                <span>{rule.trigger_count}</span>
                <span className={`status-pill ${rule.active ? 'active' : 'inactive'}`}>
                  {rule.active ? 'Active' : 'En pause'}
                </span>
                <button
                  className="btn-secondary small"
                  disabled={updatingId === rule.id}
                  onClick={() => handleToggleRule(rule)}
                  type="button"
                >
                  {rule.active ? 'Mettre en pause' : 'Activer'}
                </button>
              </div>
            ))
          )}
        </div>
      </section>

      <section className="panel">
        <div className="panel-header">
          <div>
            <h3>Notifications dans l'application</h3>
            <p className="panel-subtitle">
              {notificationSummary.total_count} événements
            </p>
          </div>
          <button
            className="btn-secondary"
            disabled={!selectedTenant}
            onClick={loadNotifications}
            type="button"
          >
            Actualiser
          </button>
        </div>

        <div className="alerts-notification-list">
          {notifications.length === 0 ? (
            <EmptyState
              message="Les alertes généreront des événements dans l'application lorsque leurs conditions seront remplies."
              title="Aucune notification"
            />
          ) : (
            notifications.map((notification) => (
              <div
                className={`alerts-notification-item ${
                  notification.read_at ? '' : 'unread'
                }`}
                data-testid={`alert-notification-${notification.id}`}
                key={notification.id}
              >
                <div>
                  <strong>{notification.title}</strong>
                  <p>{notification.body}</p>
                  <span>{formatDateTime(notification.created_at)}</span>
                </div>
                <button
                  className="btn-secondary small"
                  disabled={Boolean(notification.read_at)}
                  onClick={() => handleMarkRead(notification)}
                  type="button"
                >
                  {notification.read_at ? 'Lue' : 'Marquer comme lue'}
                </button>
              </div>
            ))
          )}
        </div>
      </section>
    </div>
  )
}

export default Alerts
