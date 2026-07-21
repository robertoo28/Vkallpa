import { useEffect, useMemo, useState } from 'react'

import { apiFetch } from '../api/client.js'
import { useAuth } from '../auth/useAuth.js'
import { EmptyState, FeedbackMessage, LoadingState } from '../components/PageState.jsx'

const defaultMapping = {
  timestamp: 'Date',
  energy_kwh: 'Energie_periode_kWh',
  power_kw: 'Puissance_moyenne_kW',
  site: 'Batiment',
  energy_type: '',
  location: '',
}

const emptyConfig = {
  source_type: 'azure_blob',
  name: 'Azure Blob Storage',
  container_name: '',
  blob_prefix: '',
  default_sheet_name: 'Donnees_Detaillees',
  field_mapping: defaultMapping,
  sync_frequency: 'daily',
  connection_status: 'connected',
  last_sync_at: null,
  next_sync_at: null,
  usage_points: [],
}

const emptyUsagePoint = {
  prm: '12345678901234',
  building_id: 'enedis-campus-a',
  label: 'Campus Enedis A',
  authorization_status: 'active',
  meter_type: 'Linky',
  segment: 'C5',
  subscribed_power_kva: 36,
  address: '',
  latitude: '',
  longitude: '',
}

const mappingFields = [
  { key: 'timestamp', label: 'Date / heure', required: true },
  { key: 'energy_kwh', label: 'Energie kWh', required: true },
  { key: 'power_kw', label: 'Puissance kW' },
  { key: 'site', label: 'Site' },
  { key: 'energy_type', label: "Type d'energie" },
  { key: 'location', label: 'Emplacement' },
]

const getTenantIdentifier = (tenant) => tenant?.tenant_id || tenant?.id || ''

const tenantQuery = (tenantId) =>
  tenantId ? `?tenant_id=${encodeURIComponent(tenantId)}` : ''

const normalizeConfig = (config) => ({
  ...emptyConfig,
  ...config,
  field_mapping: {
    ...defaultMapping,
    ...(config?.field_mapping || {}),
  },
  usage_points: config?.usage_points?.length ? config.usage_points : [],
})

const cleanMapping = (mapping) =>
  Object.fromEntries(
    Object.entries(mapping).map(([key, value]) => [key, value || null]),
  )

const cleanOptionalNumber = (value) => {
  if (value === '' || value === null || value === undefined) return null
  return Number(value)
}

const cleanUsagePoint = (usagePoint) => ({
  prm: usagePoint.prm,
  building_id: usagePoint.building_id,
  label: usagePoint.label,
  authorization_status: usagePoint.authorization_status || 'active',
  meter_type: usagePoint.meter_type || 'Linky',
  segment: usagePoint.segment || 'C5',
  subscribed_power_kva: Number(usagePoint.subscribed_power_kva || 0),
  address: usagePoint.address || null,
  latitude: cleanOptionalNumber(usagePoint.latitude),
  longitude: cleanOptionalNumber(usagePoint.longitude),
})

const formatDateTime = (value) => {
  if (!value) return 'Sans donnees'
  return new Date(value).toLocaleString()
}

const syncStatusLabels = {
  completed: 'Succes',
  failed: 'Error',
  running: 'En cours',
}

const syncTriggerLabels = {
  manual: 'Manuel',
  scheduled: 'Programmee',
}

const authorizationStatusLabels = {
  active: 'Actif',
  pending: 'En attente',
  revoked: 'Revoque',
  expired: 'Expire',
}

const getSyncStatusClass = (status) => {
  if (status === 'completed') return 'active'
  if (status === 'running') return 'warning'
  return 'inactive'
}

const formatSyncPeriod = (item) => {
  if (!item.period_start || !item.period_end) return 'Sans periode'
  if (item.period_start === item.period_end) return item.period_start
  return `${item.period_start} - ${item.period_end}`
}

const fetchSyncHistory = async (tenantId) => {
  const response = await apiFetch(
    `/data-sources/sync/history${tenantQuery(tenantId)}`,
  )
  return response.items || []
}

const DataSourcesAdmin = () => {
  const { user } = useAuth()
  const [tenants, setTenants] = useState([])
  const [selectedTenant, setSelectedTenant] = useState('')
  const [config, setConfig] = useState(emptyConfig)
  const [files, setFiles] = useState([])
  const [selectedFile, setSelectedFile] = useState('')
  const [preview, setPreview] = useState(null)
  const [syncHistory, setSyncHistory] = useState([])
  const [loading, setLoading] = useState(true)
  const [configLoading, setConfigLoading] = useState(false)
  const [saving, setSaving] = useState(false)
  const [previewing, setPreviewing] = useState(false)
  const [syncing, setSyncing] = useState(false)
  const [error, setError] = useState(null)
  const [notice, setNotice] = useState(null)

  const selectedTenantName = useMemo(() => {
    const tenant = tenants.find((item) => getTenantIdentifier(item) === selectedTenant)
    return tenant?.name || user?.company?.name || 'Tenant'
  }, [selectedTenant, tenants, user])

  const selectedFileFormat = useMemo(
    () => files.find((item) => item.name === selectedFile)?.format || '',
    [files, selectedFile],
  )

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
    if (!selectedTenant) {
      return
    }

    const loadDataSource = async () => {
      setConfigLoading(true)
      setError(null)
      setPreview(null)

      try {
        const configResponse = await apiFetch(`/data-sources${tenantQuery(selectedTenant)}`)
        const normalizedConfig = normalizeConfig(configResponse)
        let fileItems = []
        if (normalizedConfig.source_type === 'azure_blob') {
          const filesResponse = await apiFetch(
            `/data-sources/files${tenantQuery(selectedTenant)}`,
          )
          fileItems = filesResponse.items || []
        }
        const historyItems = await fetchSyncHistory(selectedTenant)
        setConfig(normalizedConfig)
        setFiles(fileItems)
        setSelectedFile(fileItems[0]?.name || '')
        setSyncHistory(historyItems)
      } catch {
        setError('Impossible de charger la source de donnees.')
        setSyncHistory([])
      } finally {
        setConfigLoading(false)
      }
    }

    loadDataSource()
  }, [selectedTenant])

  const handleConfigChange = (field, value) => {
    setConfig((current) => ({ ...current, [field]: value }))
  }

  const handleSourceTypeChange = (value) => {
    setConfig((current) => ({
      ...current,
      source_type: value,
      name: value === 'enedis_mock' ? 'Enedis' : 'Azure Blob Storage',
      usage_points:
        value === 'enedis_mock' && current.usage_points.length === 0
          ? [emptyUsagePoint]
          : current.usage_points,
    }))
  }

  const handleMappingChange = (field, value) => {
    setConfig((current) => ({
      ...current,
      field_mapping: {
        ...current.field_mapping,
        [field]: value,
      },
    }))
  }

  const handleUsagePointChange = (index, field, value) => {
    setConfig((current) => ({
      ...current,
      usage_points: current.usage_points.map((usagePoint, usagePointIndex) =>
        usagePointIndex === index
          ? { ...usagePoint, [field]: value }
          : usagePoint,
      ),
    }))
  }

  const handleAddUsagePoint = () => {
    setConfig((current) => ({
      ...current,
      usage_points: [
        ...current.usage_points,
        {
          ...emptyUsagePoint,
          prm: `${12345678901234 + current.usage_points.length}`,
          building_id: `enedis-campus-${current.usage_points.length + 1}`,
          label: `Campus Enedis ${current.usage_points.length + 1}`,
        },
      ],
    }))
  }

  const handleRemoveUsagePoint = (index) => {
    setConfig((current) => ({
      ...current,
      usage_points: current.usage_points.filter(
        (_, usagePointIndex) => usagePointIndex !== index,
      ),
    }))
  }

  const buildConfigPayload = () => ({
    tenant_id: selectedTenant,
    source_type: config.source_type,
    name: config.name,
    container_name: config.container_name || null,
    blob_prefix: config.blob_prefix || null,
    default_sheet_name: config.default_sheet_name || null,
    field_mapping: cleanMapping(config.field_mapping),
    sync_frequency: config.sync_frequency,
    connection_status: config.connection_status,
    usage_points: config.usage_points.map(cleanUsagePoint),
  })

  const handleSave = async (event) => {
    event.preventDefault()
    setSaving(true)
    setError(null)
    setNotice(null)

    try {
      const response = await apiFetch('/data-sources', {
        method: 'PUT',
        body: JSON.stringify(buildConfigPayload()),
      })
      setConfig(normalizeConfig(response))
      setNotice(`Source de donnees enregistree pour ${selectedTenantName}.`)
    } catch {
      setError("Impossible d'enregistrer la source de donnees.")
    } finally {
      setSaving(false)
    }
  }

  const handlePreview = async () => {
    setPreviewing(true)
    setError(null)
    setNotice(null)

    try {
      const response = await apiFetch('/data-sources/preview', {
        method: 'POST',
        body: JSON.stringify({
          tenant_id: selectedTenant,
          blob_name: selectedFile,
          sheet_name: config.default_sheet_name || null,
          field_mapping: cleanMapping(config.field_mapping),
        }),
      })
      setPreview(response)
      setNotice(
        response.is_valid
          ? 'Apercu valide correctement.'
          : 'Apercu genere avec des observations.',
      )
    } catch {
      setError("Impossible de generer l'apercu.")
    } finally {
      setPreviewing(false)
    }
  }

  const handleSync = async () => {
    setSyncing(true)
    setError(null)
    setNotice(null)

    try {
      const saved = await apiFetch('/data-sources', {
        method: 'PUT',
        body: JSON.stringify(buildConfigPayload()),
      })
      setConfig(normalizeConfig(saved))

      const response = await apiFetch('/data-sources/sync', {
        method: 'POST',
        body: JSON.stringify({
          tenant_id: selectedTenant,
        }),
      })
      setConfig((current) => ({
        ...current,
        last_sync_at: new Date().toISOString(),
        next_sync_at: response.next_sync_at,
      }))
      setSyncHistory(await fetchSyncHistory(selectedTenant))
      setNotice(`Synchronisation Enedis terminee: ${response.records_loaded} enregistrements.`)
    } catch {
      setError('Impossible de synchroniser Enedis.')
    } finally {
      setSyncing(false)
    }
  }

  if (loading) {
    return <LoadingState title="Chargement des sources de donnees" />
  }

  return (
    <div className="page">
      {error && <FeedbackMessage variant="error">{error}</FeedbackMessage>}
      {notice && <FeedbackMessage variant="success">{notice}</FeedbackMessage>}

      <div className="data-source-layout">
        <section className="panel">
          <div className="panel-header">
            <div>
              <h3>
                {config.source_type === 'enedis_mock'
                  ? 'Source Enedis'
                  : 'Source Azure Blob Storage'}
              </h3>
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

          <form className="admin-form" onSubmit={handleSave}>
            <div>
              <label>Type de source</label>
              <select
                value={config.source_type}
                onChange={(event) => handleSourceTypeChange(event.target.value)}
              >
                <option value="azure_blob">Azure Blob Storage</option>
                <option value="enedis_mock">Enedis</option>
              </select>
            </div>
            <div>
              <label>Nom</label>
              <input
                required
                value={config.name}
                onChange={(event) => handleConfigChange('name', event.target.value)}
              />
            </div>

            {config.source_type === 'azure_blob' && (
              <>
                <div>
                  <label>Conteneur</label>
                  <input
                    required
                    value={config.container_name || ''}
                    onChange={(event) =>
                      handleConfigChange('container_name', event.target.value)
                    }
                  />
                </div>
                <div>
                  <label>Prefixe blob</label>
                  <input
                    value={config.blob_prefix || ''}
                    onChange={(event) =>
                      handleConfigChange('blob_prefix', event.target.value)
                    }
                    placeholder="optionnel"
                  />
                </div>
                <div>
                  <label>Feuille Excel</label>
                  <input
                    value={config.default_sheet_name || ''}
                    onChange={(event) =>
                      handleConfigChange('default_sheet_name', event.target.value)
                    }
                    placeholder="optionnel"
                  />
                </div>
              </>
            )}

            {config.source_type === 'enedis_mock' && (
              <>
                <div>
                  <label>Frequence SGE</label>
                  <select
                    value={config.sync_frequency}
                    onChange={(event) =>
                      handleConfigChange('sync_frequency', event.target.value)
                    }
                  >
                    <option value="daily">Quotidienne</option>
                    <option value="weekly">Hebdomadaire</option>
                    <option value="monthly">Mensuelle</option>
                    <option value="manual">Manuelle</option>
                  </select>
                </div>
                <div>
                  <label>Statut connexion</label>
                  <select
                    value={config.connection_status}
                    onChange={(event) =>
                      handleConfigChange('connection_status', event.target.value)
                    }
                  >
                    <option value="connected">Connectee</option>
                    <option value="disconnected">Deconnectee</option>
                    <option value="error">Erreur</option>
                  </select>
                </div>
              </>
            )}

            <div className="form-actions admin-form-full">
              <button
                className="btn-primary"
                disabled={saving || configLoading || !selectedTenant}
                type="submit"
              >
                {saving ? 'Enregistrement...' : 'Enregistrer'}
              </button>
            </div>
          </form>
        </section>

        {config.source_type === 'azure_blob' ? (
          <section className="panel">
            <div className="panel-header">
              <div>
                <h3>Fichiers disponibles</h3>
                <p className="panel-subtitle">{files.length} fichiers CSV/XLSX</p>
              </div>
              <button
                className="btn-secondary"
                disabled={!selectedFile || previewing}
                onClick={handlePreview}
                type="button"
              >
                {previewing ? 'Validation...' : 'Previsualiser'}
              </button>
            </div>

            <div className="source-file-list">
              {files.length === 0 ? (
                <EmptyState
                  message="Vérifiez le conteneur ou le préfixe configuré."
                  title="Aucun fichier disponible"
                />
              ) : (
                files.map((file) => (
                  <button
                    key={file.name}
                    className={
                      file.name === selectedFile ? 'file-button active' : 'file-button'
                    }
                    onClick={() => setSelectedFile(file.name)}
                    type="button"
                  >
                    <span>{file.name}</span>
                    <strong>{file.format.toUpperCase()}</strong>
                  </button>
                ))
              )}
            </div>

            {selectedFile && (
              <div className="preview-meta">
                <span>{selectedFile}</span>
                <span className="status-pill active">
                  {selectedFileFormat.toUpperCase()}
                </span>
              </div>
            )}
          </section>
        ) : (
          <section className="panel">
            <div className="panel-header">
              <div>
                <h3>Synchronisation Enedis</h3>
                <p className="panel-subtitle">Courbe de charge 30 minutes</p>
              </div>
              <button
                className="btn-secondary"
                disabled={syncing || saving || !config.usage_points.length}
                onClick={handleSync}
                type="button"
              >
                {syncing ? 'Synchronisation...' : 'Synchroniser'}
              </button>
            </div>
            <div className="source-status-grid">
              <div>
                <span>Dernier chargement</span>
                <strong>{formatDateTime(config.last_sync_at)}</strong>
              </div>
              <div>
                <span>Prochain chargement</span>
                <strong>{formatDateTime(config.next_sync_at)}</strong>
              </div>
              <div>
                <span>PRM actifs</span>
                <strong>{config.usage_points.length}</strong>
              </div>
            </div>
            <div className="sync-history-table">
              <div className="sync-history-row sync-history-header">
                <span>Date</span>
                <span>Statut</span>
                <span>Enregistrements</span>
                <span>Type</span>
                <span>Periode</span>
              </div>
              {syncHistory.length === 0 ? (
                <EmptyState
                  message="Lancez une synchronisation pour enregistrer le premier lot."
                  title="Aucune synchronisation"
                />
              ) : (
                syncHistory.map((item) => (
                  <div className="sync-history-row" key={item.id}>
                    <span>{formatDateTime(item.completed_at || item.created_at)}</span>
                    <span
                      className={`status-pill ${getSyncStatusClass(item.status)}`}
                    >
                      {syncStatusLabels[item.status] || item.status}
                    </span>
                    <strong>{item.records_loaded}</strong>
                    <span>{syncTriggerLabels[item.trigger] || item.trigger}</span>
                    <span>{formatSyncPeriod(item)}</span>
                  </div>
                ))
              )}
            </div>
          </section>
        )}
      </div>

      {config.source_type === 'enedis_mock' && (
        <section className="panel">
          <div className="panel-header">
            <div>
              <h3>PRM et batiments Enedis</h3>
              <p className="panel-subtitle">Points de mesure autorises</p>
            </div>
            <button
              className="btn-secondary"
              onClick={handleAddUsagePoint}
              type="button"
            >
              Ajouter PRM
            </button>
          </div>

          <div className="enedis-point-list">
            {config.usage_points.map((usagePoint, index) => (
              <div className="enedis-point-row" key={index}>
                <div>
                  <label>PRM</label>
                  <input
                    required
                    pattern="[0-9]{14}"
                    value={usagePoint.prm}
                    onChange={(event) =>
                      handleUsagePointChange(index, 'prm', event.target.value)
                    }
                  />
                </div>
                <div>
                  <label>Batiment</label>
                  <input
                    required
                    value={usagePoint.building_id}
                    onChange={(event) =>
                      handleUsagePointChange(index, 'building_id', event.target.value)
                    }
                  />
                </div>
                <div>
                  <label>Etiquette</label>
                  <input
                    required
                    value={usagePoint.label}
                    onChange={(event) =>
                      handleUsagePointChange(index, 'label', event.target.value)
                    }
                  />
                </div>
                <div>
                  <label>Consentement</label>
                  <select
                    value={usagePoint.authorization_status}
                    onChange={(event) =>
                      handleUsagePointChange(
                        index,
                        'authorization_status',
                        event.target.value,
                      )
                    }
                  >
                    {Object.entries(authorizationStatusLabels).map(([value, label]) => (
                      <option key={value} value={value}>
                        {label}
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label>Segment</label>
                  <select
                    value={usagePoint.segment}
                    onChange={(event) =>
                      handleUsagePointChange(index, 'segment', event.target.value)
                    }
                  >
                    {['C1', 'C2', 'C3', 'C4', 'C5', 'P1', 'P2', 'P3', 'P4'].map(
                      (segment) => (
                        <option key={segment} value={segment}>
                          {segment}
                        </option>
                      ),
                    )}
                  </select>
                </div>
                <div>
                  <label>Puissance kVA</label>
                  <input
                    min="0"
                    step="1"
                    type="number"
                    value={usagePoint.subscribed_power_kva}
                    onChange={(event) =>
                      handleUsagePointChange(
                        index,
                        'subscribed_power_kva',
                        event.target.value,
                      )
                    }
                  />
                </div>
                <div>
                  <label>Latitude</label>
                  <input
                    max="90"
                    min="-90"
                    step="0.000001"
                    type="number"
                    value={usagePoint.latitude ?? ''}
                    onChange={(event) =>
                      handleUsagePointChange(index, 'latitude', event.target.value)
                    }
                  />
                </div>
                <div>
                  <label>Longitude</label>
                  <input
                    max="180"
                    min="-180"
                    step="0.000001"
                    type="number"
                    value={usagePoint.longitude ?? ''}
                    onChange={(event) =>
                      handleUsagePointChange(index, 'longitude', event.target.value)
                    }
                  />
                </div>
                <button
                  className="btn-danger small"
                  onClick={() => handleRemoveUsagePoint(index)}
                  type="button"
                >
                  Retirer
                </button>
              </div>
            ))}
          </div>
        </section>
      )}

      {config.source_type === 'azure_blob' && (
        <section className="panel">
          <div className="panel-header">
            <div>
              <h3>Mapping des champs</h3>
              <p className="panel-subtitle">CSV et Excel</p>
            </div>
          </div>

          <datalist id="preview-columns">
            {(preview?.columns || []).map((column) => (
              <option key={column} value={column} />
            ))}
          </datalist>

          <div className="mapping-grid">
            {mappingFields.map((field) => (
              <div key={field.key}>
                <label>
                  {field.label}
                  {field.required ? ' *' : ''}
                </label>
                <input
                  list="preview-columns"
                  required={Boolean(field.required)}
                  value={config.field_mapping[field.key] || ''}
                  onChange={(event) =>
                    handleMappingChange(field.key, event.target.value)
                  }
                />
              </div>
            ))}
          </div>
        </section>
      )}

      {preview && (
        <section className="panel">
          <div className="panel-header">
            <div>
              <h3>Apercu</h3>
              <p className="panel-subtitle">{preview.blob_name}</p>
            </div>
            <span className={`status-pill ${preview.is_valid ? 'active' : 'inactive'}`}>
              {preview.is_valid ? 'Valide' : 'Reviser'}
            </span>
          </div>

          {preview.validation_errors.length > 0 && (
            <div className="validation-list">
              {preview.validation_errors.map((item) => (
                <div
                  key={`${item.field}-${item.column}-${item.message}`}
                  className="validation-item"
                >
                  <strong>{item.field}</strong>
                  <span>{item.column || 'fichier'}</span>
                  <p>{item.message}</p>
                </div>
              ))}
            </div>
          )}

          <div className="preview-table-wrap">
            <table className="preview-table">
              <thead>
                <tr>
                  {preview.columns.map((column) => (
                    <th key={column}>{column}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {preview.rows.map((row, index) => (
                  <tr key={`${preview.blob_name}-${index}`}>
                    {preview.columns.map((column) => (
                      <td key={column}>{row[column] ?? '-'}</td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}
    </div>
  )
}

export default DataSourcesAdmin
