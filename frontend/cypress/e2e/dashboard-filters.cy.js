describe('dashboard filters', () => {
  const filterSelect = (label) => cy.contains('label', label).parent().find('select')
  const filterInput = (label) => cy.contains('label', label).parent().find('input')

  beforeEach(() => {
    cy.stubAdminCatalog()
    cy.stubAnalyticsScreens()
  })

  it('updates all dashboard requests and persists filters during the session', () => {
    cy.visitAuthenticated('/parc-immobilier')
    cy.wait('@dashboardSummary')
    cy.wait('@analyticsKpis')
    cy.wait('@analyticsTrends')

    filterSelect('Site').select('building-a')
    cy.wait(['@dashboardSummary', '@analyticsKpis', '@analyticsTrends'])
    filterSelect('Energie').select('electricity')
    cy.wait(['@dashboardSummary', '@analyticsKpis', '@analyticsTrends'])
    filterInput('Debut').type('2024-01-01')
    cy.wait(['@dashboardSummary', '@analyticsKpis', '@analyticsTrends'])
    filterInput('Fin').type('2024-01-07')
    cy.wait(['@dashboardSummary', '@analyticsKpis', '@analyticsTrends'])

    cy.reload()
    cy.wait('@me')

    cy.wait('@dashboardSummary')
      .its('request.url')
      .should('include', 'site_id=building-a')
      .and('include', 'energy_type=electricity')
      .and('include', 'date_from=2024-01-01')
      .and('include', 'date_to=2024-01-07')
    cy.wait('@analyticsKpis')
      .its('request.url')
      .should('include', 'site_id=building-a')
    cy.wait('@analyticsTrends')
      .its('request.url')
      .should('include', 'date_to=2024-01-07')

    filterSelect('Site').should('have.value', 'building-a')
    filterSelect('Energie').should('have.value', 'electricity')
    filterInput('Debut').should('have.value', '2024-01-01')
    filterInput('Fin').should('have.value', '2024-01-07')
  })
})
