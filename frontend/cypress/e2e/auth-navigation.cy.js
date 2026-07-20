import {
  adminUser,
  loginResponse,
  notificationSummaryResponse,
} from '../support/commands.js'

const tenantsResponse = {
  items: [
    {
      id: 'tenant-1',
      tenant_id: 'acme-energy',
      name: 'Acme Energy',
      slug: 'acme-energy',
      status: 'active',
      allowed_building_ids: ['building-a'],
      user_count: 3,
      user_quota: 25,
    },
  ],
}

const buildingsResponse = {
  items: [{ id: 'building-a', label: 'Campus A' }],
}

describe('authenticated administration flow', () => {
  beforeEach(() => {
    cy.intercept('POST', '/api/v1/auth/login', loginResponse).as('login')
    cy.intercept('GET', '/api/v1/auth/me', adminUser).as('me')
    cy.intercept('GET', '/api/v1/tenants', tenantsResponse).as('tenants')
    cy.intercept('GET', '/api/v1/buildings', buildingsResponse).as('buildings')
    cy.intercept(
      'GET',
      '/api/v1/notifications/summary*',
      notificationSummaryResponse,
    ).as('notificationSummary')
  })

  it('logs in and opens the tenants administration screen', () => {
    cy.visit('/login')

    cy.contains('Bienvenue').should('be.visible')
    cy.contains('label', 'Email').find('input').clear().type('admin')
    cy.contains('label', 'Mot de passe').find('input').clear().type('admin')
    cy.contains('button', 'Se connecter').click()

    cy.wait('@login')
    cy.wait('@tenants')
    cy.wait('@buildings')
    cy.location('pathname').should('eq', '/admin/companies')
    cy.contains('.panel h3', 'Tenants').should('be.visible')
    cy.contains('Acme Energy').should('be.visible')
    cy.contains('Campus A').should('be.visible')
  })

  it('redirects a stored session to the default route', () => {
    cy.visit('/', {
      onBeforeLoad(win) {
        win.localStorage.setItem('vk_access_token', 'access-token')
        win.localStorage.setItem('vk_refresh_token', 'refresh-token')
      },
    })

    cy.wait('@me')
    cy.location('pathname').should('eq', '/admin/companies')
    cy.contains('Roberto Alvarado').should('be.visible')
  })
})
