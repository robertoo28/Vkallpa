import { clone, predictionForecastResponse } from '../support/commands.js'

const field = (label) =>
  cy.contains('label', label).parent().find('input, select').first()

describe('prediction forecasting', () => {
  it('loads the forecast chart and applies tenant energy filters', () => {
    cy.stubAdminCatalog()

    cy.intercept('GET', '/api/v1/prediction/forecast*', (req) => {
      expect(req.headers.authorization).to.eq('Bearer access-token')
      expect(req.query.tenant_id).to.eq('acme-energy')
      req.reply({ body: clone(predictionForecastResponse) })
    }).as('forecast')

    cy.visitAuthenticated('/prediction')
    cy.wait('@tenants')
    cy.wait('@buildings')
    cy.wait('@forecast')

    cy.contains('Pronostico energetico').should('be.visible')
    cy.contains('Energia proyectada').should('be.visible')
    cy.get('[data-testid="forecast-chart"]').should('be.visible')
    cy.get('[data-testid="forecast-chart"] .js-plotly-plot').should('exist')

    field('Edificio').select('building-a')
    cy.wait('@forecast')
      .its('request.url')
      .should('include', 'building_id=building-a')

    field('Horizonte').select('48')
    cy.wait('@forecast')
      .its('request.url')
      .should('include', 'horizon_hours=48')
  })
})
