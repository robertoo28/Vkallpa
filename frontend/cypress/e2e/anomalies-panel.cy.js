import { anomaliesResponse, clone } from '../support/commands.js'

const field = (label) =>
  cy.contains('label', label).parent().find('input, select').first()

describe('anomaly panel', () => {
  it('lists detected anomalies and updates their workflow status', () => {
    let listedResponse = clone(anomaliesResponse)

    cy.stubAdminCatalog()
    cy.intercept('GET', '/api/v1/anomalies*', (req) => {
      expect(req.headers.authorization).to.eq('Bearer access-token')
      expect(req.query.tenant_id).to.eq('acme-energy')
      req.reply({ body: listedResponse })
    }).as('listAnomalies')
    cy.intercept('PATCH', '/api/v1/anomalies/anomaly-1/status', (req) => {
      expect(req.headers.authorization).to.eq('Bearer access-token')
      expect(req.body).to.deep.equal({
        status: 'resolved',
        resolution_comment: 'Derive corrigee',
      })

      const updated = {
        ...clone(anomaliesResponse.items[0]),
        status: 'resolved',
        resolution_comment: 'Derive corrigee',
        resolved_at: '2024-01-01T12:00:00.000Z',
        comments: [
          {
            body: 'Derive corrigee',
            status: 'resolved',
            actor_user_id: 'user-1',
            created_at: '2024-01-01T12:00:00.000Z',
          },
        ],
      }
      listedResponse = {
        ...listedResponse,
        summary: {
          total: 2,
          by_status: {
            pending: 0,
            in_review: 1,
            resolved: 1,
          },
          by_severity: listedResponse.summary.by_severity,
        },
        items: [updated, listedResponse.items[1]],
      }
      req.reply({ body: updated })
    }).as('updateAnomaly')

    cy.visitAuthenticated('/anomalies')
    cy.wait('@tenants')
    cy.wait('@listAnomalies')

    cy.contains('Panel anomalies').should('be.visible')
    cy.contains('.anomaly-summary-card', 'Haute severite')
      .should('contain', '1')
    cy.get('[data-testid="anomaly-row-anomaly-1"]').within(() => {
      cy.contains('Campus A').should('be.visible')
      cy.contains('Haute').should('be.visible')
      cy.contains('Pendante').should('be.visible')
    })

    field('Severite').select('high')
    cy.wait('@listAnomalies')
      .its('request.url')
      .should('include', 'severity=high')

    cy.get('[data-testid="anomaly-row-anomaly-1"]').within(() => {
      cy.get('input[aria-label="Commentaire Campus A"]').type('Derive corrigee')
      cy.get('select[aria-label="Statut Campus A"]').select('resolved')
      cy.contains('button', 'Mettre a jour').click()
    })

    cy.wait('@updateAnomaly')
    cy.wait('@listAnomalies')
    cy.contains('Statut anomalie mis a jour.').should('be.visible')
    cy.get('[data-testid="anomaly-row-anomaly-1"]').within(() => {
      cy.contains('Resolue').should('be.visible')
    })
  })
})
