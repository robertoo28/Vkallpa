import {
  buildingsResponse,
  clone,
  notificationSummaryResponse,
  tenantAcme,
  tenantEnedis,
} from '../support/commands.js'

const field = (label) =>
  cy.contains('label', label).parent().find('input, select').first()

describe('tenant lifecycle flows', () => {
  beforeEach(() => {
    cy.intercept('GET', '/api/v1/buildings', buildingsResponse).as('buildings')
    cy.intercept(
      'GET',
      '/api/v1/notifications/summary*',
      notificationSummaryResponse,
    ).as('notificationSummary')
  })

  it('creates a tenant with an initial admin user', () => {
    let tenants = [clone(tenantAcme)]

    cy.intercept('GET', '/api/v1/tenants', (req) => {
      req.reply({ items: tenants })
    }).as('tenants')
    cy.intercept('POST', '/api/v1/tenants', (req) => {
      expect(req.body).to.deep.include({
        tenant_id: 'solar-campus',
        name: 'Solar Campus',
        slug: 'solar-campus',
        status: 'active',
        user_quota: 20,
        allowed_building_ids: ['building-a', 'building-b'],
        admin_username: 'admin@solar.test',
        admin_full_name: 'Solar Admin',
        admin_password: 'secret123',
      })
      expect(req.body.enedis_mock).to.deep.include({
        enabled: false,
        building_count: 3,
        initial_sync_days: 30,
        sync_frequency: 'daily',
        authorization_status: 'active',
      })

      const createdTenant = {
        ...clone(tenantAcme),
        id: 'tenant-solar',
        tenant_id: 'solar-campus',
        name: 'Solar Campus',
        slug: 'solar-campus',
        user_count: 1,
      }
      tenants = [...tenants, createdTenant]
      req.reply({
        statusCode: 201,
        body: {
          ...createdTenant,
          initial_admin: {
            username: 'admin@solar.test',
            temporary_password: 'tmp-solar-123',
          },
        },
      })
    }).as('createTenant')

    cy.visitAuthenticated('/admin/companies')

    field('Tenant ID').clear().type('solar-campus')
    field('Nom').clear().type('Solar Campus')
    field('Slug').clear().type('solar-campus')
    field('Quota utilisateurs').clear().type('20')
    field('Utilisateur admin').clear().type('admin@solar.test')
    field('Nom Admin').clear().type('Solar Admin')
    field('Mot de passe admin').clear().type('secret123')
    field('Batiments autorises').select(['building-a', 'building-b'])
    cy.contains('button', 'Creer').click()

    cy.wait('@createTenant')
    cy.contains('Tenant enregistre. Admin initial: admin@solar.test.').should(
      'be.visible',
    )
    cy.contains('Solar Campus').should('be.visible')
  })

  it('creates a tenant with Enedis onboarding enabled', () => {
    let tenants = [clone(tenantAcme)]

    cy.intercept('GET', '/api/v1/tenants', (req) => {
      req.reply({ items: tenants })
    }).as('tenants')
    cy.intercept('POST', '/api/v1/tenants', (req) => {
      expect(req.body).to.deep.include({
        tenant_id: 'enedis-lab',
        name: 'Enedis Lab',
        user_quota: 25,
        allowed_building_ids: ['building-a'],
      })
      expect(req.body.enedis_mock).to.deep.equal({
        enabled: true,
        building_count: 4,
        initial_sync_days: 45,
        sync_frequency: 'weekly',
        authorization_status: 'pending',
      })

      const createdTenant = {
        ...clone(tenantEnedis),
        id: 'tenant-enedis-lab',
        tenant_id: 'enedis-lab',
        name: 'Enedis Lab',
        slug: 'enedis-lab',
        user_count: 1,
      }
      tenants = [...tenants, createdTenant]
      req.reply({
        statusCode: 201,
        body: {
          ...createdTenant,
          initial_admin: {
            username: 'admin@enedis.test',
            temporary_password: 'tmp-enedis-123',
          },
          ml_training: {
            status: 'trained',
            model_type: 'isolation_forest',
            model_blob_path: 'models/enedis-lab/isolation_forest.joblib',
            records_trained: 8640,
          },
        },
      })
    }).as('createEnedisTenant')

    cy.visitAuthenticated('/admin/companies')

    field('Tenant ID').clear().type('enedis-lab')
    field('Nom').clear().type('Enedis Lab')
    field('Slug').clear().type('enedis-lab')
    field('Utilisateur admin').clear().type('admin@enedis.test')
    field('Nom Admin').clear().type('Enedis Admin')
    cy.contains('label', 'Tenant con Enedis').find('input').check()
    field('Edificios Enedis').clear().type('4')
    field('Historial inicial dias').clear().type('45')
    field('Frecuencia SGE').select('weekly')
    field('Consentimiento').select('pending')
    field('Batiments autorises').select(['building-a'])
    cy.contains('button', 'Creer').click()

    cy.wait('@createEnedisTenant')
      .its('response.body.ml_training')
      .should('deep.include', {
        status: 'trained',
        model_type: 'isolation_forest',
        model_blob_path: 'models/enedis-lab/isolation_forest.joblib',
      })
    cy.contains('Tenant enregistre. Admin initial: admin@enedis.test.').should(
      'be.visible',
    )
    cy.contains('Enedis Lab').should('be.visible')
  })

  it('deactivates a tenant through the tenant status edit flow', () => {
    let tenants = [clone(tenantAcme)]

    cy.intercept('GET', '/api/v1/tenants', (req) => {
      req.reply({ items: tenants })
    }).as('tenants')
    cy.intercept('PUT', '/api/v1/tenants/acme-energy', (req) => {
      expect(req.body.status).to.eq('inactive')
      expect(req.body.user_quota).to.eq(20)
      tenants = [{ ...tenants[0], status: 'inactive' }]
      req.reply({ body: tenants[0] })
    }).as('deactivateTenant')

    cy.visitAuthenticated('/admin/companies')

    cy.contains('.table-row', 'Acme Energy').within(() => {
      cy.contains('button', 'Modifier').click()
    })
    field('Statut').select('inactive')
    cy.contains('button', 'Mettre a jour').click()

    cy.wait('@deactivateTenant')
    cy.contains('Tenant mis a jour correctement.').should('be.visible')
    cy.contains('.table-row', 'Acme Energy').within(() => {
      cy.contains('Inactif').should('be.visible')
    })
  })
})
