import {
  clone,
  generatedReportResponse,
  reportsResponse,
} from '../support/commands.js'

describe('reports generator', () => {
  it('generates an export and downloads it from history', () => {
    let history = clone(reportsResponse)

    cy.stubAdminCatalog()
    cy.intercept('GET', '/api/v1/reports*', (req) => {
      expect(req.headers.authorization).to.eq('Bearer access-token')
      expect(req.query.tenant_id).to.eq('acme-energy')
      req.reply({ body: history })
    }).as('listReports')
    cy.intercept('POST', '/api/v1/reports', (req) => {
      expect(req.headers.authorization).to.eq('Bearer access-token')
      expect(req.body).to.deep.equal({
        tenant_id: 'acme-energy',
        report_type: 'executive',
        format: 'pdf',
        metrics: ['consumption', 'cost', 'carbon', 'anomalies'],
        date_from: '2024-01-01',
        date_to: '2024-01-31',
      })
      history = {
        ...history,
        items: [generatedReportResponse, ...history.items],
      }
      req.reply({ statusCode: 201, body: generatedReportResponse })
    }).as('createReport')
    cy.intercept('GET', '/api/v1/reports/report-2/download', (req) => {
      expect(req.headers.authorization).to.eq('Bearer access-token')
      req.reply({
        body: '%PDF-1.4 fake report',
        headers: { 'content-type': 'application/pdf' },
        statusCode: 200,
      })
    }).as('downloadReport')

    cy.visitAuthenticated('/reports')
    cy.wait('@tenants')
    cy.wait('@listReports')

    cy.contains('Générateur de rapports').should('be.visible')
    cy.contains('vkallpa-acme-energy-detailed.xlsx').should('be.visible')
    cy.get('input[type="date"]').first().type('2024-01-01')
    cy.get('input[type="date"]').eq(1).type('2024-01-31')

    cy.contains('button', 'Générer').click()
    cy.wait('@createReport')

    cy.contains("Rapport généré et enregistré dans l'historique.").should(
      'be.visible',
    )
    cy.get('[data-testid="report-row-report-2"]').within(() => {
      cy.contains('vkallpa-acme-energy-executive.pdf').should('be.visible')
      cy.contains('PDF').should('be.visible')
      cy.contains('button', 'Télécharger').click()
    })
    cy.wait('@downloadReport')
  })
})
