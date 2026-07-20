import {
  adminUser,
  notificationSummaryResponse,
} from '../support/commands.js'

describe('Enedis Accueil hierarchy', () => {
  it('shows generated Enedis submeters under the parent building', () => {
    cy.intercept(
      'GET',
      '/api/v1/notifications/summary*',
      notificationSummaryResponse,
    ).as('notificationSummary')
    cy.intercept('GET', '/api/v1/accueil/summary', {
      body: {
        total_annual_kwh: 12000,
        monthly_avg_kwh: 1000,
        daily_avg_kwh: 33,
        estimated_cost_eur: 3360,
        table: [
          {
            building: 'Campus Enedis A',
            consumption_kwh: 12000,
            level: 0,
            type: 'parent',
          },
          {
            building: 'Campus Enedis A - Compteur CVC',
            consumption_kwh: 4200,
            level: 1,
            type: 'child',
          },
          {
            building: 'Campus Enedis A - Zone prises de courant',
            consumption_kwh: 1800,
            level: 1,
            type: 'child',
          },
        ],
      },
    }).as('accueilSummary')

    cy.visitAuthenticated('/accueil', adminUser)
    cy.wait('@accueilSummary')

    cy.contains('.table-row.level-0', 'Campus Enedis A').should('be.visible')
    cy.contains('.table-row.level-1', 'Campus Enedis A - Compteur CVC').should(
      'be.visible',
    )
    cy.contains(
      '.table-row.level-1',
      'Campus Enedis A - Zone prises de courant',
    ).should('be.visible')
  })
})
