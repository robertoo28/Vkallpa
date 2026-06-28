import { useCallback, useEffect, useMemo, useState } from 'react'

import { apiFetch } from '../api/client.js'
import { useAuth } from '../auth/useAuth.js'
import { EmptyState, FeedbackMessage, LoadingState } from '../components/PageState.jsx'

const conditionOptions = [
  { value: 'consumption_threshold', label: 'Consumo superado' },
  { value: 'cost_threshold', label: 'Costo superado' },
  { value: 'anomaly_severity', label: 'Anomalia detectada' },
]

const severityOptions = [
  { value: 'high', label: 'Alta' },
  { value: 'medium', label: 'Media o superior' },
  { value: 'low', label: 'Cualquier severidad' },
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
  if (!value) return 'Sin fecha'
  const parsed = new Date(value)
  if (Number.isNaN(parsed.getTime())) return 'Sin fecha'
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
      setError('No se pudieron cargar las reglas de alerta.')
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
        setError('No se pudieron cargar los tenants.')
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
      setNotice('Regla de alerta creada.')
    } catch {
      setError('No se pudo guardar la regla de alerta.')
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
      setNotice(response.active ? 'Regla activada.' : 'Regla pausada.')
    } catch {
      setError('No se pudo actualizar la regla.')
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
      setError('No se pudo marcar la notificacion.')
    } finally {
      setUpdatingId(null)
    }
  }

  if (loading) {
    return <LoadingState title="Cargando reglas y notificaciones" />
  }

  return (
    <div className="page alerts-page">
      {error && <FeedbackMessage variant="error">{error}</FeedbackMessage>}
      {notice && <FeedbackMessage variant="success">{notice}</FeedbackMessage>}

      <section className="panel alerts-command-panel">
        <div className="panel-header">
          <div>
            <h3>Reglas de alerta</h3>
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
            <label>Nombre</label>
            <input
              value={form.name}
              onChange={(event) => handleFormChange('name', event.target.value)}
              placeholder="Pico consumo campus"
            />
          </div>
          <div>
            <label>Condicion</label>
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
              <label>Umbral</label>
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
              <label>Severidad minima</label>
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
            <label>Destinatarios</label>
            <textarea
              value={form.recipients}
              onChange={(event) =>
                handleFormChange('recipients', event.target.value)
              }
              rows="3"
              placeholder="operaciones@empresa.com, energia@empresa.com"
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
              <span>Activa</span>
            </label>
          </div>

          <button
            className="btn-primary"
            disabled={saving || !selectedTenant}
            onClick={handleCreateRule}
            type="button"
          >
            {saving ? 'Guardando' : 'Crear regla'}
          </button>
        </div>
      </section>

      <section className="panel">
        <div className="alert-snapshot-grid">
          <div>
            <span>Reglas activas</span>
            <strong>{rules.filter((rule) => rule.active).length}</strong>
          </div>
          <div>
            <span>Total reglas</span>
            <strong>{rules.length}</strong>
          </div>
          <div>
            <span>No leidas</span>
            <strong>{notificationSummary.unread_count}</strong>
          </div>
          <div>
            <span>Estado</span>
            <strong>{rulesLoading ? 'Cargando' : 'Listo'}</strong>
          </div>
        </div>
      </section>

      <section className="panel">
        <div className="panel-header">
          <div>
            <h3>Reglas configuradas</h3>
            <p className="panel-subtitle">{rules.length} reglas</p>
          </div>
          <button
            className="btn-secondary"
            disabled={rulesLoading || !selectedTenant}
            onClick={loadRules}
            type="button"
          >
            Actualizar
          </button>
        </div>

        <div className="alerts-rule-table">
          <div className="alerts-rule-row alerts-rule-header">
            <span>Regla</span>
            <span>Condicion</span>
            <span>Destino</span>
            <span>Canales</span>
            <span>Eventos</span>
            <span>Estado</span>
            <span>Accion</span>
          </div>

          {rules.length === 0 ? (
            <EmptyState
              message="Crea una regla para activar alertas por consumo, costo o anomalias."
              title="Sin reglas configuradas"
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
                  {rule.active ? 'Activa' : 'Pausada'}
                </span>
                <button
                  className="btn-secondary small"
                  disabled={updatingId === rule.id}
                  onClick={() => handleToggleRule(rule)}
                  type="button"
                >
                  {rule.active ? 'Pausar' : 'Activar'}
                </button>
              </div>
            ))
          )}
        </div>
      </section>

      <section className="panel">
        <div className="panel-header">
          <div>
            <h3>Notificaciones in-app</h3>
            <p className="panel-subtitle">{notificationSummary.total_count} eventos</p>
          </div>
          <button
            className="btn-secondary"
            disabled={!selectedTenant}
            onClick={loadNotifications}
            type="button"
          >
            Actualizar
          </button>
        </div>

        <div className="alerts-notification-list">
          {notifications.length === 0 ? (
            <EmptyState
              message="Las alertas generaran eventos in-app cuando se cumplan sus condiciones."
              title="Sin notificaciones"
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
                  {notification.read_at ? 'Leida' : 'Marcar leida'}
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
