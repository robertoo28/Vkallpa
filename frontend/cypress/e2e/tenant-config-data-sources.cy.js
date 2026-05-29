import {
  clone,
  enedisDataSourceResponse,
  syncHistoryResponse,
  tenantConfigResponse,
} from '../support/commands.js'

const field = (label) =>
  cy.contains('label', label).parent().find('input, select').first()

describe('tenant configuration and Enedis data source flows', () => {
  beforeEach(() => {
    cy.stubAdminCatalog()
  })

  it('updates tenant operational energy settings', () => {
    cy.stubTenantConfiguration()
    cy.intercept('PATCH', '/api/v1/tenants/acme-energy/config', (req) => {
      expect(req.body).to.deep.equal({
        energy: {
          tariff_per_kwh: 0.18,
          carbon_factor_kg_per_kwh: 0.31,
          energy_unit: 'MWh',
        },
      })
      req.reply({
        body: {
          ...clone(tenantConfigResponse),
          energy: req.body.energy,
        },
      })
    }).as('updateTenantConfig')

    cy.visitAuthenticated('/admin/tenant-config')

    cy.contains('button', 'Energie').click()
    field('Tarif par kWh').clear().type('0.18')
    field('Facteur carbone kg/kWh').clear().type('0.31')
    field('Unite energetique').select('MWh')
    cy.contains('button', 'Enregistrer').click()

    cy.wait('@updateTenantConfig')
    cy.contains('Configuration enregistree pour Acme Energy.').should('be.visible')
  })

  it('configures an Enedis source and runs a manual synchronization', () => {
    let history = []

    cy.stubAzureDataSource()
    cy.intercept('PUT', '/api/v1/data-sources', (req) => {
      expect(req.body).to.deep.include({
        tenant_id: 'acme-energy',
        source_type: 'enedis_mock',
        name: 'Enedis mock SGE',
        sync_frequency: 'weekly',
        connection_status: 'connected',
      })
      expect(req.body.usage_points).to.have.length(1)
      expect(req.body.usage_points[0]).to.deep.include({
        prm: '98765432101234',
        building_id: 'building-a',
        label: 'Campus A Linky',
        authorization_status: 'active',
      })
      req.reply({
        body: {
          ...clone(enedisDataSourceResponse),
          ...req.body,
        },
      })
    }).as('saveDataSource')
    cy.intercept('POST', '/api/v1/data-sources/sync', (req) => {
      expect(req.body).to.deep.equal({ tenant_id: 'acme-energy' })
      history = clone(syncHistoryResponse.items)
      req.reply({
        body: {
          records_loaded: 48,
          next_sync_at: '2024-01-06T10:00:00.000Z',
        },
      })
    }).as('syncEnedis')
    cy.intercept(
      { method: 'GET', pathname: '/api/v1/data-sources/sync/history' },
      (req) => {
        req.reply({ items: history })
      },
    ).as('syncHistory')

    cy.visitAuthenticated('/admin/data-sources')

    field('Type de source').select('enedis_mock')
    field('Frequence SGE').select('weekly')
    cy.contains('PRM et batiments Enedis').should('be.visible')
    field('PRM').clear()
    field('PRM').type('98765432101234')
    field('Batiment').clear()
    field('Batiment').type('building-a')
    field('Etiquette').clear()
    field('Etiquette').type('Campus A Linky')
    cy.contains('button', 'Enregistrer').click()

    cy.wait('@saveDataSource')
    cy.contains('Source de donnees enregistree pour Acme Energy.').should(
      'be.visible',
    )

    cy.contains('button', 'Synchroniser').click()
    cy.wait('@saveDataSource')
    cy.wait('@syncEnedis')
    cy.contains('Synchronisation Enedis terminee: 48 enregistrements.').should(
      'be.visible',
    )
    cy.contains('.sync-history-row', '48').should('be.visible')
  })

  it('loads generated Enedis profile metadata without leaking it on save', () => {
    const generatedSource = clone(enedisDataSourceResponse)
    generatedSource.usage_points[0].reference_profile = {
      generation_fingerprint: 'excel-profile-1',
      geo: {
        code_region: '84',
        code_departement: '69',
        code_epci: '200000001',
      },
      consumption: {
        annual_consumption_mwh: 120,
      },
      production: {
        primary_filiere: 'photovoltaique',
        annual_production_mwh: 24,
      },
    }

    cy.intercept(
      { method: 'GET', pathname: '/api/v1/data-sources' },
      generatedSource,
    ).as('generatedDataSource')
    cy.intercept(
      { method: 'GET', pathname: '/api/v1/data-sources/sync/history' },
      { items: [] },
    )
    cy.intercept('PUT', '/api/v1/data-sources', (req) => {
      expect(req.body.usage_points[0]).not.to.have.property('reference_profile')
      req.reply({
        body: {
          ...generatedSource,
          ...req.body,
        },
      })
    }).as('saveGeneratedDataSource')

    cy.visitAuthenticated('/admin/data-sources')
    cy.wait('@generatedDataSource')

    field('Type de source').should('have.value', 'enedis_mock')
    field('PRM').should('have.value', '12345678901234')
    field('Batiment').should('have.value', 'building-a')
    cy.contains('PRM actifs').should('be.visible')
    cy.contains('button', 'Enregistrer').click()

    cy.wait('@saveGeneratedDataSource')
    cy.contains('Source de donnees enregistree pour Acme Energy.').should(
      'be.visible',
    )
  })
})
