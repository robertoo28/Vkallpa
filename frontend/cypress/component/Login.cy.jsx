import { mount } from 'cypress/react'
import { MemoryRouter } from 'react-router-dom'

import { AuthContext } from '../../src/auth/auth-context.js'
import Login from '../../src/pages/Login.jsx'

const companyUser = {
  full_name: 'Maria Energia',
  role: 'company_user',
  module_permissions: ['accueil'],
  company: { name: 'Acme Energy' },
}

const buildAuthContextValue = (overrides = {}) => ({
  beginOAuthLogin: cy.stub(),
  finishOAuthLogin: cy.stub(),
  loadOAuthProviders: cy.stub().resolves([]),
  login: cy.stub().resolves(companyUser),
  user: null,
  ...overrides,
})

const mountLogin = ({ initialEntry = '/login', login } = {}) => {
  const loginStub = login || cy.stub().resolves(companyUser).as('login')
  mount(
    <AuthContext.Provider
      value={buildAuthContextValue({
        login: loginStub,
      })}
    >
      <MemoryRouter initialEntries={[initialEntry]}>
        <Login />
      </MemoryRouter>
    </AuthContext.Provider>,
  )
}

describe('Login', () => {
  it('submits credentials through the auth context', () => {
    mountLogin()

    cy.contains('label', 'Email')
      .find('input')
      .should('have.value', '')
      .type('user@acme.test')
    cy.contains('label', 'Mot de passe')
      .find('input')
      .should('have.value', '')
      .type('secret123')
    cy.contains('button', 'Se connecter').click()

    cy.get('@login').should('have.been.calledWith', 'user@acme.test', 'secret123')
  })

  it('shows a recovery notice after requesting a password reset', () => {
    cy.intercept('POST', '/api/v1/auth/password-reset/request', {
      statusCode: 200,
      body: {},
    }).as('resetRequest')
    mountLogin()

    cy.contains('button', 'Mot de passe oublie').click()
    cy.contains('label', 'Email').find('input').clear().type('user@acme.test')
    cy.contains('button', 'Envoyer le lien').click()

    cy.wait('@resetRequest')
    cy.contains(
      'Si le compte existe, nous enverrons les instructions de recuperation.',
    ).should('be.visible')
  })

  it('starts the configured OAuth provider flow', () => {
    const loadOAuthProviders = cy
      .stub()
      .resolves([{ id: 'google', label: 'Google' }])
      .as('loadOAuthProviders')
    const beginOAuthLogin = cy
      .stub()
      .resolves({ authorization_url: '#oauth-redirect' })
      .as('beginOAuthLogin')

    mount(
      <AuthContext.Provider
        value={buildAuthContextValue({ beginOAuthLogin, loadOAuthProviders })}
      >
        <MemoryRouter initialEntries={['/login']}>
          <Login />
        </MemoryRouter>
      </AuthContext.Provider>,
    )

    cy.contains('button', 'Continuer avec Google').click()
    cy.location('origin').then((origin) => {
      cy.get('@beginOAuthLogin').should(
        'have.been.calledWith',
        'google',
        `${origin}/login/oauth/callback/google`,
      )
    })
    cy.location('hash').should('eq', '#oauth-redirect')
  })

  it('validates password confirmation before calling the reset API', () => {
    mountLogin({ initialEntry: '/login?reset_token=reset-token' })

    cy.contains('label', 'Nouveau mot de passe').find('input').type('secret123')
    cy.contains('label', 'Confirmer le mot de passe')
      .find('input')
      .type('different')
    cy.contains('button', 'Enregistrer le mot de passe').click()

    cy.contains('Les mots de passe ne correspondent pas.').should('be.visible')
  })
})
