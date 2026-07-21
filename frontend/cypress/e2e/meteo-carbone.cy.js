import {
  carboneSummaryResponse,
  meteoSummaryResponse,
} from '../support/commands.js'

describe('meteo and carbone modules', () => {
  it('loads Meteo from the public weather-backed endpoint and filters by site', () => {
    cy.stubAdminCatalog()
    cy.intercept('GET', '/api/v1/meteo/summary*', (req) => {
      expect(req.headers.authorization).to.eq('Bearer access-token')
      req.reply({ body: meteoSummaryResponse })
    }).as('meteoSummary')

    cy.visitAuthenticated('/meteo')
    cy.wait('@tenants')
    cy.wait('@buildings')
    cy.wait('@meteoSummary').its('request.query.tenant_id').should(
      'eq',
      'acme-energy',
    )

    cy.contains('Météo énergétique').should('be.visible')
    cy.contains('18.4 °C').should('be.visible')
    cy.get('[data-testid="meteo-chart"]').should('be.visible')

    cy.contains('label', 'Bâtiment').parent().find('select').select('building-b')
    cy.wait('@meteoSummary').its('request.query.site_id').should(
      'eq',
      'building-b',
    )
  })

  it('loads Carbone totals and sends period filters to the carbon endpoint', () => {
    const carbonQueries = []

    cy.stubAdminCatalog()
    cy.intercept('GET', '/api/v1/carbone/summary*', (req) => {
      carbonQueries.push({ ...req.query })
      expect(req.headers.authorization).to.eq('Bearer access-token')
      req.reply({ body: carboneSummaryResponse })
    }).as('carboneSummary')

    cy.visitAuthenticated('/carbone')
    cy.wait('@tenants')
    cy.wait('@buildings')
    cy.wait('@carboneSummary')

    cy.contains('Empreinte carbone énergétique').should('be.visible')
    cy.contains('31.25 tCO2e').should('be.visible')
    cy.get('[data-testid="carbone-chart"]').should('be.visible')

    cy.get('input[type="date"]').first().type('2024-01-01')
    cy.get('input[type="date"]').eq(1).type('2024-01-31')
    cy.contains('button', 'Actualiser').click()

    cy.wrap(null).should(() => {
      expect(
        carbonQueries.some(
          (query) =>
            query.date_from === '2024-01-01' &&
            query.date_to === '2024-01-31',
        ),
      ).to.eq(true)
    })
  })
})
