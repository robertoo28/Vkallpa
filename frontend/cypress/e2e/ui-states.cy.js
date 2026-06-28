describe('shared UI states', () => {
  beforeEach(() => {
    cy.stubAdminCatalog()
  })

  it('shows the shared empty state in report history', () => {
    cy.intercept('GET', '/api/v1/reports*', {
      items: [],
      tenant_id: 'acme-energy',
    }).as('emptyReports')

    cy.visitAuthenticated('/reports')
    cy.wait('@emptyReports')

    cy.get('.state-panel.empty')
      .should('be.visible')
      .and('contain', 'Sin reportes generados')
  })

  it('shows the shared error state when alerts cannot load', () => {
    cy.intercept('GET', '/api/v1/alerts*', {
      statusCode: 500,
      body: { detail: 'boom' },
    }).as('alertsError')
    cy.intercept('GET', '/api/v1/notifications*', {
      items: [],
      summary: { total_count: 0, unread_count: 0 },
    })

    cy.visitAuthenticated('/alerts')
    cy.wait('@alertsError')

    cy.get('.state-panel.error')
      .should('be.visible')
      .and('contain', 'No se pudieron cargar las reglas de alerta.')
  })
})
