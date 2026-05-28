describe('energy location heatmap', () => {
  beforeEach(() => {
    cy.stubAdminCatalog()
    cy.stubAnalyticsScreens()
  })

  it('shows colored site markers and click-through site detail', () => {
    cy.visitAuthenticated('/parc-immobilier')
    cy.wait('@heatmap')

    cy.get('[data-testid="energy-heatmap-map"]').should('be.visible')
    cy.get('.leaflet-interactive').should('have.length.at.least', 2)
    cy.contains('.heatmap-detail-grid', 'Campus B').should('be.visible')
    cy.contains('.heatmap-detail-grid', 'Rouge').should('be.visible')

    cy.contains('.heatmap-site-button', 'Campus A').click()
    cy.contains('.heatmap-detail-grid', 'Campus A').should('be.visible')
    cy.contains('.heatmap-detail-grid', 'Vert').should('be.visible')
    cy.contains('.heatmap-site-button.active', /80[\s\u202f]000 kWh/).should(
      'be.visible',
    )

    cy.get('.leaflet-interactive').first().click({ force: true })
    cy.contains('.heatmap-detail-grid', 'Campus B').should('be.visible')
  })

  it('requests heatmap data for the selected tenant and period', () => {
    cy.visitAuthenticated('/parc-immobilier')
    cy.wait('@heatmap')
      .its('request.query.tenant_id')
      .should('eq', 'acme-energy')

    cy.get('input[type="date"]').eq(0).type('2024-01-05')
    cy.wait('@heatmap')
      .its('request.query.start_date')
      .should('eq', '2024-01-05')

    cy.get('input[type="date"]').eq(1).type('2024-01-12')
    cy.wait('@heatmap')
      .its('request.query.end_date')
      .should('eq', '2024-01-12')
  })
})
