describe('implemented application screens', () => {
  beforeEach(() => {
    cy.stubAdminCatalog()
    cy.stubAnalyticsScreens()
    cy.stubTenantConfiguration()
    cy.stubAzureDataSource()
    cy.stubAnomalies()
    cy.stubReports()
    cy.stubPrediction()
    cy.stubAlerts()
  })

  it('opens every available screen from the current application routes', () => {
    const open = (path, expectedText) => {
      cy.visitAuthenticated(path)
      cy.contains(expectedText).should('be.visible')
    }

    open('/accueil', 'Consommation Annuelle Totale')
    open('/parc-immobilier', 'Consommation totale')
    open('/monitoring', 'Graphiques')
    cy.contains('button', 'Heatmap').click()
    cy.contains('Heatmap temporelle').should('be.visible')
    cy.contains('button', 'Calendar').click()
    cy.contains('Jours').should('be.visible')
    cy.contains('button', 'Boxplots').click()
    cy.contains('Distribution par jour').should('be.visible')

    open('/profils', 'Profil')
    open('/puissance-max', 'Puissance maximale')
    open('/comparaison-puissance', 'Comparer')
    cy.wait('@buildingRange')
    cy.get('input[type="date"]').first().should('have.value', '2024-01-07')
    cy.contains('button', 'Comparer').click()
    cy.wait('@powerComparison')
    cy.contains('Comparaison Puissance').should('be.visible')

    open('/comparaison-periode', 'Normaliser jours')
    cy.wait('@buildingRange')
    cy.contains('button', 'Comparer').click()
    cy.wait('@periodComparison')
    cy.contains('Consommation totale').should('be.visible')

    open('/comparatif-batiments', 'Normaliser')
    cy.wait('@buildingRange')
    cy.get('select[multiple]').should(($select) => {
      expect($select.val()).to.deep.equal(['building-a', 'building-b'])
    })
    cy.get('input[type="date"]').eq(0).should('have.value', '2024-01-01')
    cy.get('input[type="date"]').eq(1).should('have.value', '2024-01-07')
    cy.contains('button', 'Comparer').click()
    cy.wait('@buildingComparison')
    cy.contains('Insights').should('be.visible')

    open('/nilm', 'Lancer la simulation')
    cy.contains('button', 'Lancer la simulation').click()
    cy.contains('Consommation totale').should('be.visible')

    open('/meteo', 'Meteo')
    open('/carbone', 'Carbone')
    open('/autoconsommation', 'Autoconsommation')
    open('/changepoints', 'Changepoints')
    open('/anomalies', 'Anomalies')
    open('/alerts', 'Reglas de alerta')
    open('/reports', 'Generador de reportes')
    open('/prediction', 'Pronostico energetico')

    open('/admin/users', 'Utilisateurs')
    open('/admin/companies', 'Tenants')
    open('/admin/tenant-config', 'Configuration operationnelle')
    open('/admin/data-sources', 'Source Azure Blob Storage')
  })
})
