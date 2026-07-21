import { useEffect, useMemo, useState } from 'react'

import { apiFetch } from '../api/client.js'
import { EmptyState, FeedbackMessage, LoadingState } from '../components/PageState.jsx'

const emptyForm = {
  id: null,
  original_tenant_id: '',
  tenant_id: '',
  name: '',
  slug: '',
  status: 'active',
  user_quota: 25,
  allowed_building_ids: [],
  admin_username: '',
  admin_full_name: '',
  admin_password: '',
  enedis_enabled: false,
  enedis_building_count: 3,
  enedis_initial_sync_days: 30,
  enedis_sync_frequency: 'daily',
  enedis_authorization_status: 'active',
}

const statusLabels = {
  active: 'Actif',
  inactive: 'Inactif',
}

const CompaniesAdmin = () => {
  const [tenants, setTenants] = useState([])
  const [buildings, setBuildings] = useState([])
  const [form, setForm] = useState(emptyForm)
  const [loading, setLoading] = useState(true)
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState(null)
  const [notice, setNotice] = useState(null)

  const buildingLabels = useMemo(
    () => Object.fromEntries(buildings.map((item) => [item.id, item.label])),
    [buildings],
  )

  const isEditing = Boolean(form.id)

  const loadData = async () => {
    setLoading(true)
    setError(null)

    try {
      const [tenantsResponse, buildingsResponse] = await Promise.all([
        apiFetch('/tenants'),
        apiFetch('/buildings'),
      ])
      setTenants(tenantsResponse.items)
      setBuildings(buildingsResponse.items)
    } catch {
      setError('Impossible de charger les tenants.')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    loadData()
  }, [])

  const buildPayload = () => {
    const payload = {
      tenant_id: form.tenant_id,
      name: form.name,
      slug: form.slug || null,
      status: form.status,
      user_quota: Number(form.user_quota),
      allowed_building_ids: form.allowed_building_ids,
    }

    if (!isEditing) {
      payload.admin_username = form.admin_username || null
      payload.admin_full_name = form.admin_full_name || null
      payload.admin_password = form.admin_password || null
      payload.enedis_mock = {
        enabled: form.enedis_enabled,
        building_count: Number(form.enedis_building_count),
        initial_sync_days: Number(form.enedis_initial_sync_days),
        sync_frequency: form.enedis_sync_frequency,
        authorization_status: form.enedis_authorization_status,
      }
    }

    return payload
  }

  const handleSubmit = async (event) => {
    event.preventDefault()
    setSubmitting(true)
    setError(null)
    setNotice(null)

    try {
      const payload = buildPayload()
      const response = isEditing
        ? await apiFetch(`/tenants/${form.original_tenant_id || form.tenant_id}`, {
            method: 'PUT',
            body: JSON.stringify(payload),
          })
        : await apiFetch('/tenants', {
            method: 'POST',
            body: JSON.stringify(payload),
          })

      const admin = response.initial_admin
      setNotice(
        admin?.temporary_password
          ? `Tenant enregistre. Admin initial: ${admin.username}. Mot de passe temporaire: ${admin.temporary_password}.`
          : admin
          ? `Tenant enregistre. Admin initial: ${admin.username}.`
          : 'Tenant mis a jour correctement.',
      )
      setForm(emptyForm)
      await loadData()
    } catch {
      setError("Impossible d'enregistrer le tenant.")
    } finally {
      setSubmitting(false)
    }
  }

  const handleEdit = (tenant) => {
    setForm({
      ...emptyForm,
      id: tenant.id,
      original_tenant_id: tenant.tenant_id,
      tenant_id: tenant.tenant_id,
      name: tenant.name,
      slug: tenant.slug,
      status: tenant.status,
      user_quota: tenant.user_quota,
      allowed_building_ids: tenant.allowed_building_ids,
      admin_username: '',
      admin_full_name: '',
      admin_password: '',
    })
    setNotice(null)
  }

  if (loading) {
    return <LoadingState title="Chargement des tenants" />
  }

  return (
    <div className="page">
      {error && <FeedbackMessage variant="error">{error}</FeedbackMessage>}
      {notice && <FeedbackMessage variant="success">{notice}</FeedbackMessage>}

      <section className="panel">
        <div className="panel-header">
          <div>
            <h3>Tenants</h3>
            <p className="panel-subtitle">
              Enregistrez les organisations clientes, les batiments autorises et leur admin initial.
            </p>
          </div>
        </div>

        <form className="admin-form" onSubmit={handleSubmit}>
          <div>
            <label>Tenant ID</label>
            <input
              value={form.tenant_id}
              onChange={(e) => setForm((current) => ({ ...current, tenant_id: e.target.value }))}
              placeholder="acme-energy"
              required
            />
          </div>
          <div>
            <label>Nom</label>
            <input
              value={form.name}
              onChange={(e) => setForm((current) => ({ ...current, name: e.target.value }))}
              required
            />
          </div>
          <div>
            <label>Slug</label>
            <input
              value={form.slug}
              onChange={(e) => setForm((current) => ({ ...current, slug: e.target.value }))}
              placeholder="optionnel"
            />
          </div>
          <div>
            <label>Statut</label>
            <select
              value={form.status}
              onChange={(e) => setForm((current) => ({ ...current, status: e.target.value }))}
            >
              <option value="active">Actif</option>
              <option value="inactive">Inactif</option>
            </select>
          </div>
          <div>
            <label>Quota utilisateurs</label>
            <input
              type="number"
              min="1"
              value={form.user_quota}
              onChange={(e) =>
                setForm((current) => ({ ...current, user_quota: e.target.value }))
              }
              required
            />
          </div>

          {!isEditing && (
            <>
              <div>
                <label>Utilisateur admin</label>
                <input
                  value={form.admin_username}
                  onChange={(e) =>
                    setForm((current) => ({ ...current, admin_username: e.target.value }))
                  }
                  placeholder="admin@tenant"
                />
              </div>
              <div>
                <label>Nom Admin</label>
                <input
                  value={form.admin_full_name}
                  onChange={(e) =>
                    setForm((current) => ({ ...current, admin_full_name: e.target.value }))
                  }
                  placeholder="Admin Tenant"
                />
              </div>
              <div>
                <label>Mot de passe admin</label>
                <input
                  type="password"
                  value={form.admin_password}
                  onChange={(e) =>
                    setForm((current) => ({ ...current, admin_password: e.target.value }))
                  }
                  placeholder="genere si le champ reste vide"
                />
              </div>
            </>
          )}

          {!isEditing && (
            <>
              <div className="admin-form-full">
                <label className="checkbox-item">
                  <input
                    type="checkbox"
                    checked={form.enedis_enabled}
                    onChange={(e) =>
                      setForm((current) => ({
                        ...current,
                        enedis_enabled: e.target.checked,
                      }))
                    }
                  />
                  <span>Tenant avec Enedis</span>
                </label>
              </div>

              {form.enedis_enabled && (
                <>
                  <div>
                    <label>Bâtiments Enedis</label>
                    <input
                      type="number"
                      min="1"
                      max="12"
                      value={form.enedis_building_count}
                      onChange={(e) =>
                        setForm((current) => ({
                          ...current,
                          enedis_building_count: e.target.value,
                        }))
                      }
                      required
                    />
                  </div>
                  <div>
                    <label>Historique initial (jours)</label>
                    <input
                      type="number"
                      min="0"
                      max="90"
                      value={form.enedis_initial_sync_days}
                      onChange={(e) =>
                        setForm((current) => ({
                          ...current,
                          enedis_initial_sync_days: e.target.value,
                        }))
                      }
                      required
                    />
                  </div>
                  <div>
                    <label>Fréquence SGE</label>
                    <select
                      value={form.enedis_sync_frequency}
                      onChange={(e) =>
                        setForm((current) => ({
                          ...current,
                          enedis_sync_frequency: e.target.value,
                        }))
                      }
                    >
                      <option value="daily">Quotidienne</option>
                      <option value="weekly">Hebdomadaire</option>
                      <option value="monthly">Mensuelle</option>
                      <option value="manual">Manuelle</option>
                    </select>
                  </div>
                  <div>
                    <label>Consentement</label>
                    <select
                      value={form.enedis_authorization_status}
                      onChange={(e) =>
                        setForm((current) => ({
                          ...current,
                          enedis_authorization_status: e.target.value,
                        }))
                      }
                    >
                      <option value="active">Actif</option>
                      <option value="pending">En attente</option>
                      <option value="revoked">Révoqué</option>
                      <option value="expired">Expiré</option>
                    </select>
                  </div>
                </>
              )}
            </>
          )}

          <div className="admin-form-full">
            <label>Batiments autorises</label>
            <select
              multiple
              value={form.allowed_building_ids}
              onChange={(e) =>
                setForm((current) => ({
                  ...current,
                  allowed_building_ids: Array.from(
                    e.target.selectedOptions,
                    (option) => option.value,
                  ),
                }))
              }
            >
              {buildings.map((building) => (
                <option key={building.id} value={building.id}>
                  {building.label}
                </option>
              ))}
            </select>
          </div>
          <div className="form-actions admin-form-full">
            <button className="btn-primary" disabled={submitting} type="submit">
              {submitting ? 'Enregistrement...' : isEditing ? 'Mettre a jour' : 'Creer'}
            </button>
            <button
              className="btn-secondary"
              type="button"
              onClick={() => setForm(emptyForm)}
              disabled={submitting}
            >
              Reinitialiser
            </button>
          </div>
        </form>
      </section>

      <section className="panel">
        <div className="table">
          <div className="table-row table-header">
            <span>Tenant</span>
            <span>Tenant ID</span>
            <span>Statut</span>
            <span>Batiments</span>
            <span>Utilisateurs</span>
            <span>Quota</span>
            <span>Action</span>
          </div>
          {tenants.length === 0 ? (
            <EmptyState
              message="Créez le premier tenant avant d'enregistrer des utilisateurs ou des données."
              title="Aucun tenant disponible"
            />
          ) : (
            tenants.map((tenant) => (
              <div key={tenant.id} className="table-row">
                <span>{tenant.name}</span>
                <span>{tenant.tenant_id}</span>
                <span>
                  <span className={`status-pill ${tenant.status}`}>
                    {statusLabels[tenant.status] || tenant.status}
                  </span>
                </span>
                <span>
                  {tenant.allowed_building_ids.length > 0
                    ? tenant.allowed_building_ids
                        .slice(0, 3)
                        .map((id) => buildingLabels[id] || id)
                        .join(', ')
                    : 'Sans batiments'}
                </span>
                <span>{tenant.user_count}</span>
                <span>{tenant.user_quota}</span>
                <span>
                  <button
                    className="btn-secondary small"
                    onClick={() => handleEdit(tenant)}
                  >
                    Modifier
                  </button>
                </span>
              </div>
            ))
          )}
        </div>
      </section>
    </div>
  )
}

export default CompaniesAdmin
