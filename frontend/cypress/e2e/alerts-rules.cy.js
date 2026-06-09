import {
  alertRulesResponse,
  clone,
  notificationsResponse,
} from '../support/commands.js'

const field = (label) =>
  cy.contains('label', label).parent().find('input, select, textarea').first()

describe('alert rules', () => {
  it('creates a threshold rule and toggles an existing alert', () => {
    let rulesResponse = clone(alertRulesResponse)

    cy.stubAdminCatalog()
    cy.intercept('GET', '/api/v1/alerts*', (req) => {
      expect(req.headers.authorization).to.eq('Bearer access-token')
      expect(req.query.tenant_id).to.eq('acme-energy')
      req.reply({ body: rulesResponse })
    }).as('listAlerts')
    cy.intercept(
      { method: 'GET', pathname: '/api/v1/notifications' },
      notificationsResponse,
    ).as('notifications')
    cy.intercept('POST', '/api/v1/alerts', (req) => {
      expect(req.body).to.deep.equal({
        tenant_id: 'acme-energy',
        name: 'Costo nocturno',
        condition_type: 'cost_threshold',
        threshold: 450,
        severity: null,
        channels: ['in_app', 'email'],
        recipients: ['ops@acme.test', 'finanzas@acme.test'],
        active: true,
      })
      const created = {
        id: 'alert-rule-2',
        tenant_id: 'acme-energy',
        name: 'Costo nocturno',
        condition_type: 'cost_threshold',
        threshold: 450,
        severity: null,
        channels: ['in_app', 'email'],
        recipients: ['ops@acme.test', 'finanzas@acme.test'],
        active: true,
        trigger_count: 0,
        last_triggered_at: null,
        created_at: '2024-01-06T10:00:00.000Z',
        updated_at: '2024-01-06T10:00:00.000Z',
      }
      rulesResponse = {
        ...rulesResponse,
        items: [created, ...rulesResponse.items],
      }
      req.reply({ statusCode: 201, body: created })
    }).as('createAlert')
    cy.intercept('PATCH', '/api/v1/alerts/alert-rule-1', (req) => {
      expect(req.body).to.deep.equal({ active: false })
      const paused = {
        ...rulesResponse.items.find((item) => item.id === 'alert-rule-1'),
        active: false,
      }
      rulesResponse = {
        ...rulesResponse,
        items: rulesResponse.items.map((item) =>
          item.id === paused.id ? paused : item,
        ),
      }
      req.reply({ body: paused })
    }).as('pauseAlert')

    cy.visitAuthenticated('/alerts')
    cy.wait('@tenants')
    cy.wait('@listAlerts')

    cy.contains('Reglas de alerta').should('be.visible')
    cy.contains('.alert-snapshot-grid div', 'Reglas activas')
      .should('contain', '1')

    field('Nombre').clear().type('Costo nocturno')
    field('Condicion').select('cost_threshold')
    field('Umbral').clear().type('450')
    field('Destinatarios')
      .clear()
      .type('ops@acme.test, finanzas@acme.test')
    cy.contains('label', 'Email').find('input').check()
    cy.contains('button', 'Crear regla').click()

    cy.wait('@createAlert')
    cy.contains('Regla de alerta creada.').should('be.visible')
    cy.get('[data-testid="alert-rule-alert-rule-2"]').within(() => {
      cy.contains('Costo nocturno').should('be.visible')
      cy.contains('Costo superado').should('be.visible')
    })

    cy.get('[data-testid="alert-rule-alert-rule-1"]').within(() => {
      cy.contains('button', 'Pausar').click()
    })
    cy.wait('@pauseAlert')
    cy.contains('Regla pausada.').should('be.visible')
    cy.get('[data-testid="alert-rule-alert-rule-1"]').within(() => {
      cy.contains('Pausada').should('be.visible')
    })
  })
})
