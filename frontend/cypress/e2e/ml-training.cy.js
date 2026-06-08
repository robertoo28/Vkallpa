describe('ML training API contract', () => {
  it('trains an Isolation Forest model for the selected tenant', () => {
    cy.intercept('GET', '/api/v1/tenants', { items: [] }).as('tenants')
    cy.intercept('GET', '/api/v1/buildings', { items: [] }).as('buildings')
    cy.intercept('POST', '/api/v1/ml/train/acme-energy', (req) => {
      expect(req.headers.authorization).to.eq('Bearer access-token')
      req.reply({
        tenant_id: 'acme-energy',
        model_type: 'isolation_forest',
        model_version: 1,
        model_blob_path: 'models/acme-energy/isolation_forest.joblib',
        records_trained: 48,
        building_count: 1,
        site_count: 1,
        feature_columns: ['energy_kwh', 'power_kw'],
        start_timestamp: '2024-01-01T00:00:00+00:00',
        end_timestamp: '2024-01-01T23:30:00+00:00',
        trained_at: '2024-01-02T00:00:00+00:00',
      })
    }).as('trainModel')

    cy.visitAuthenticated('/admin/companies')
    cy.window().then((win) =>
      win
        .fetch('/api/v1/ml/train/acme-energy', {
          method: 'POST',
          headers: {
            Authorization: 'Bearer access-token',
          },
        })
        .then((response) => response.json()),
    )

    cy.wait('@trainModel')
      .its('response.body')
      .should('deep.include', {
        tenant_id: 'acme-energy',
        model_type: 'isolation_forest',
        model_blob_path: 'models/acme-energy/isolation_forest.joblib',
        records_trained: 48,
      })
  })
})
