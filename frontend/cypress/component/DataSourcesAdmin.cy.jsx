import { mount } from 'cypress/react'

import { AuthContext } from '../../src/auth/auth-context.js'
import DataSourcesAdmin from '../../src/pages/DataSourcesAdmin.jsx'

const tenant = {
  id: 'tenant-object-id',
  tenant_id: 'enedis-tenant',
  name: 'Enedis Tenant',
}

const enedisConfig = {
  id: 'source-object-id',
  tenant_id: 'enedis-tenant',
  source_type: 'enedis_mock',
  name: 'Enedis',
  container_name: null,
  blob_prefix: null,
  default_sheet_name: null,
  field_mapping: {
    timestamp: 'Date',
    energy_kwh: 'Energie_periode_kWh',
    power_kw: 'Puissance_moyenne_kW',
    site: 'Batiment',
    energy_type: null,
    location: null,
  },
  sync_frequency: 'daily',
  connection_status: 'connected',
  last_sync_at: '2026-05-28T10:00:00+00:00',
  next_sync_at: '2026-05-29T10:00:00+00:00',
  usage_points: [
    {
      id: 'usage-point-id',
      tenant_id: 'enedis-tenant',
      prm: '12345678901234',
      building_id: 'enedis-campus-a',
      label: 'Campus Enedis A',
      authorization_status: 'active',
      meter_type: 'Linky',
      segment: 'C5',
      subscribed_power_kva: 36,
      address: '12 Rue de l Energie, Lyon',
      latitude: 45.75,
      longitude: 4.85,
      reference_profile: { source: 'enedis_excel_population' },
      created_at: '2026-05-28T09:00:00+00:00',
      updated_at: '2026-05-28T09:00:00+00:00',
    },
  ],
  created_at: '2026-05-28T09:00:00+00:00',
  updated_at: '2026-05-28T09:00:00+00:00',
}

const mountDataSourcesAdmin = () => {
  mount(
    <AuthContext.Provider
      value={{
        user: { role: 'vkallpa_admin' },
      }}
    >
      <DataSourcesAdmin />
    </AuthContext.Provider>,
  )
}

describe('DataSourcesAdmin', () => {
  it('sends only editable Enedis config fields before syncing', () => {
    cy.intercept('GET', '/api/v1/tenants', { body: { items: [tenant] } }).as(
      'tenants',
    )
    cy.intercept(
      {
        method: 'GET',
        pathname: '/api/v1/data-sources',
        query: { tenant_id: 'enedis-tenant' },
      },
      { body: enedisConfig },
    ).as('config')
    cy.intercept(
      {
        method: 'GET',
        pathname: '/api/v1/data-sources/sync/history',
        query: { tenant_id: 'enedis-tenant' },
      },
      { body: { items: [] } },
    ).as('history')
    cy.intercept('PUT', '/api/v1/data-sources', {
      body: enedisConfig,
    }).as('saveSource')
    cy.intercept('POST', '/api/v1/data-sources/sync', {
      body: {
        ingestion_run_id: 'sync-run-id',
        tenant_id: 'enedis-tenant',
        status: 'completed',
        records_loaded: 50,
        period_start: '2026-05-28',
        period_end: '2026-05-28',
        next_sync_at: '2026-05-30T10:00:00+00:00',
      },
    }).as('sync')

    mountDataSourcesAdmin()
    cy.wait(['@tenants', '@config', '@history'])

    cy.contains('button', 'Synchroniser').click()

    cy.wait('@saveSource').then(({ request }) => {
      expect(request.body).to.deep.equal({
        tenant_id: 'enedis-tenant',
        source_type: 'enedis_mock',
        name: 'Enedis',
        container_name: null,
        blob_prefix: null,
        default_sheet_name: null,
        field_mapping: {
          timestamp: 'Date',
          energy_kwh: 'Energie_periode_kWh',
          power_kw: 'Puissance_moyenne_kW',
          site: 'Batiment',
          energy_type: null,
          location: null,
        },
        sync_frequency: 'daily',
        connection_status: 'connected',
        usage_points: [
          {
            prm: '12345678901234',
            building_id: 'enedis-campus-a',
            label: 'Campus Enedis A',
            authorization_status: 'active',
            meter_type: 'Linky',
            segment: 'C5',
            subscribed_power_kva: 36,
            address: '12 Rue de l Energie, Lyon',
            latitude: 45.75,
            longitude: 4.85,
          },
        ],
      })
    })
    cy.wait('@sync')
    cy.contains('Synchronisation Enedis terminee: 50 enregistrements.').should(
      'be.visible',
    )
  })
})
