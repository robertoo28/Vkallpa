const describeAzure = Cypress.env('AZURE_SMOKE') ? describe : describe.skip

describeAzure('Azure private test deployment', () => {
  const username =
    Cypress.env('AZURE_ADMIN_USERNAME') || 'roberto.alvarado@udla.edu.ec'
  const password = Cypress.env('AZURE_ADMIN_PASSWORD')

  it('keeps data private and allows the configured administrator flow', () => {
    expect(password, 'AZURE_ADMIN_PASSWORD').to.be.a('string').and.not.be.empty

    cy.request('/api/v1/readiness').then((response) => {
      expect(response.status).to.eq(200)
      expect(response.body).to.include({ status: 'ready' })
    })

    for (const credentials of [
      { email: username, password: 'invalid-password' },
      { email: 'admin@andes-demo.local', password: 'Demo2026!' },
    ]) {
      cy.request({
        method: 'POST',
        url: '/api/v1/auth/login',
        body: credentials,
        failOnStatusCode: false,
      }).its('status').should('eq', 401)
    }

    cy.visit('/login')
    cy.contains('label', 'Email').find('input').type(username)
    cy.contains('label', 'Mot de passe')
      .find('input')
      .type(password, { log: false })
    cy.contains('button', 'Se connecter').click()

    cy.location('pathname', { timeout: 30000 }).should(
      'eq',
      '/admin/companies',
    )
    cy.reload()
    cy.location('pathname').should('eq', '/admin/companies')

    for (const path of ['/anomalies', '/reports']) {
      cy.visit(path)
      cy.location('pathname').should('eq', path)
      cy.get('body').should('be.visible')
    }

    cy.viewport(390, 844)
    cy.visit('/parc-immobilier')
    cy.location('pathname').should('eq', '/parc-immobilier')
    cy.get('main.app-main')
      .should('be.visible')
      .then(($main) => {
        const bounds = $main[0].getBoundingClientRect()
        const viewportWidth = $main[0].ownerDocument.documentElement.clientWidth
        expect(bounds.left).to.be.at.least(0)
        expect(bounds.right).to.be.at.most(viewportWidth + 1)
      })
    cy.document().then((document) => {
      expect(document.documentElement.scrollWidth).to.be.at.most(
        document.documentElement.clientWidth + 1,
      )
    })
    cy.contains('Demo Andes Campus').should('be.visible')

    cy.viewport(1440, 1100)
    cy.contains('button', 'Deconnexion').click()
    cy.location('pathname').should('eq', '/login')
  })
})
