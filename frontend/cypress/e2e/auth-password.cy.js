import { loginResponse } from '../support/commands.js'

describe('authentication and password recovery', () => {
  it('logs in with credentials and reaches the admin default screen', () => {
    cy.intercept('POST', '/api/v1/auth/login', loginResponse).as('login')
    cy.intercept('GET', '/api/v1/auth/me', loginResponse.user).as('me')
    cy.intercept('GET', '/api/v1/tenants', { items: [] }).as('tenants')
    cy.intercept('GET', '/api/v1/buildings', { items: [] }).as('buildings')

    cy.visit('/login')

    cy.contains('label', 'Email').find('input').clear().type('admin')
    cy.contains('label', 'Mot de passe').find('input').clear().type('admin')
    cy.contains('button', 'Se connecter').click()

    cy.wait('@login')
    cy.location('pathname').should('eq', '/admin/companies')
    cy.contains('.panel h3', 'Tenants').should('be.visible')
  })

  it('requests a password reset email', () => {
    cy.intercept('POST', '/api/v1/auth/password-reset/request', {
      statusCode: 200,
      body: {},
    }).as('resetRequest')

    cy.visit('/login')

    cy.contains('button', 'Mot de passe oublie').click()
    cy.contains('label', 'Email').find('input').clear().type('user@acme.test')
    cy.contains('button', 'Envoyer le lien').click()

    cy.wait('@resetRequest').its('request.body').should('deep.equal', {
      email: 'user@acme.test',
    })
    cy.contains(
      'Si le compte existe, nous enverrons les instructions de recuperation.',
    ).should('be.visible')
  })

  it('confirms a password reset from a recovery token', () => {
    cy.intercept('POST', '/api/v1/auth/password-reset/confirm', {
      statusCode: 200,
      body: {},
    }).as('resetConfirm')

    cy.visit('/login?reset_token=reset-token-123')

    cy.contains('label', 'Nouveau mot de passe').find('input').type('new-secret')
    cy.contains('label', 'Confirmer le mot de passe')
      .find('input')
      .type('new-secret')
    cy.contains('button', 'Enregistrer le mot de passe').click()

    cy.wait('@resetConfirm').its('request.body').should('deep.equal', {
      token: 'reset-token-123',
      password: 'new-secret',
    })
    cy.contains('Mot de passe mis a jour correctement.').should('be.visible')
    cy.location('search').should('eq', '')
  })
})
