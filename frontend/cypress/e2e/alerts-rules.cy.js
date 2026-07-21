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

    cy.contains("Règles d'alerte").should('be.visible')
    cy.contains('.alert-snapshot-grid div', 'Règles actives')
      .should('contain', '1')

    field('Nom').clear().type('Costo nocturno')
    field('Condition').select('cost_threshold')
    field('Seuil').clear().type('450')
    field('Destinataires')
      .clear()
      .type('ops@acme.test, finanzas@acme.test')
    cy.contains('label', 'Email').find('input').check()
    cy.contains('button', 'Créer la règle').click()

    cy.wait('@createAlert')
    cy.contains("Règle d'alerte créée.").should('be.visible')
    cy.get('[data-testid="alert-rule-alert-rule-2"]').within(() => {
      cy.contains('Costo nocturno').should('be.visible')
      cy.contains('Coût dépassé').should('be.visible')
    })

    cy.get('[data-testid="alert-rule-alert-rule-1"]').within(() => {
      cy.contains('button', 'Mettre en pause').click()
    })
    cy.wait('@pauseAlert')
    cy.contains('Règle mise en pause.').should('be.visible')
    cy.get('[data-testid="alert-rule-alert-rule-1"]').within(() => {
      cy.contains('En pause').should('be.visible')
    })
  })

  it('shows a live anomaly notification and marks it as read', () => {
    let notification = clone(notificationsResponse.items[0])
    let unreadCount = 1

    cy.stubAdminCatalog()
    cy.intercept('GET', '/api/v1/alerts*', alertRulesResponse).as('listAlerts')
    cy.intercept('GET', '/api/v1/notifications/summary*', (req) => {
      req.reply({ unread_count: unreadCount, total_count: 1 })
    }).as('notificationSummary')
    cy.intercept(
      { method: 'GET', pathname: '/api/v1/notifications' },
      (req) => {
        req.reply({
          body: {
            items: [notification],
            summary: { unread_count: unreadCount, total_count: 1 },
          },
        })
      },
    ).as('notifications')
    cy.intercept('PATCH', '/api/v1/notifications/notification-1/read', (req) => {
      notification = {
        ...notification,
        read_at: '2024-01-05T10:05:00.000Z',
      }
      unreadCount = 0
      req.reply({ body: notification })
    }).as('markNotificationRead')

    cy.visitAuthenticated('/alerts')
    cy.wait('@tenants')
    cy.wait('@listAlerts')
    cy.wait('@notifications')

    cy.get('[data-testid="alert-notification-notification-1"]').within(() => {
      cy.contains('Alerta V-Kallpa: Pico consumo campus').should('be.visible')
      cy.contains('valor detectado 155.20').should('be.visible')
      cy.contains('button', 'Marquer comme lue').click()
    })
    cy.wait('@markNotificationRead')
      .its('response.body.read_at')
      .should('eq', '2024-01-05T10:05:00.000Z')
    cy.wait('@notifications')
    cy.get('[data-testid="alert-notification-notification-1"]')
      .should('not.have.class', 'unread')
      .and('contain', 'Lue')
    cy.contains('.alert-snapshot-grid div', 'Non lues').should('contain', '0')
  })
})
