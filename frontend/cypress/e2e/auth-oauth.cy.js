import {
  adminUser,
  buildingsResponse,
  loginResponse,
  notificationSummaryResponse,
  tenantsResponse,
} from '../support/commands.js'

describe('OAuth login flow', () => {
  beforeEach(() => {
    cy.intercept('GET', '/api/v1/auth/oauth/providers', {
      items: [{ id: 'google', label: 'Google' }],
    }).as('oauthProviders')
    cy.intercept('POST', '/api/v1/auth/oauth/google/start', {
      provider: 'google',
      state: 'oauth-state',
      authorization_url:
        '/login/oauth/callback/google?code=oauth-code&state=oauth-state',
    }).as('oauthStart')
    cy.intercept('POST', '/api/v1/auth/oauth/google/callback', loginResponse).as(
      'oauthCallback',
    )
    cy.intercept('GET', '/api/v1/auth/me', adminUser).as('me')
    cy.intercept('GET', '/api/v1/tenants', tenantsResponse).as('tenants')
    cy.intercept('GET', '/api/v1/buildings', buildingsResponse).as('buildings')
    cy.intercept(
      'GET',
      '/api/v1/notifications/summary*',
      notificationSummaryResponse,
    ).as('notificationSummary')
  })

  it('exchanges an OAuth callback and opens the default protected route', () => {
    cy.visit('/login')
    cy.wait('@oauthProviders')

    cy.contains('button', 'Continuer avec Google').click()
    cy.wait('@oauthStart')
      .its('request.body.redirect_uri')
      .should('include', '/login/oauth/callback/google')

    cy.wait('@oauthCallback')
      .its('request.body')
      .should('deep.equal', { code: 'oauth-code', state: 'oauth-state' })
    cy.wait('@tenants')
    cy.wait('@buildings')
    cy.location('pathname').should('eq', '/admin/companies')
    cy.contains('Roberto Alvarado').should('be.visible')
  })
})
