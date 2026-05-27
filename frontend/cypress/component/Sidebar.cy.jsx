import { mount } from 'cypress/react'
import { MemoryRouter } from 'react-router-dom'

import { AuthContext } from '../../src/auth/auth-context.js'
import Sidebar from '../../src/components/Sidebar.jsx'

const mountSidebar = (user, logout = cy.stub().as('logout')) => {
  mount(
    <AuthContext.Provider value={{ user, logout }}>
      <MemoryRouter>
        <Sidebar />
      </MemoryRouter>
    </AuthContext.Provider>,
  )
}

describe('Sidebar', () => {
  it('renders only modules available to a company user', () => {
    mountSidebar({
      full_name: 'Maria Energia',
      role: 'company_user',
      module_permissions: ['accueil', 'monitoring'],
      company: { name: 'Acme Energy' },
    })

    cy.contains('Maria Energia').should('be.visible')
    cy.contains('Utilisateur Entreprise').should('be.visible')
    cy.contains('Acme Energy').should('be.visible')
    cy.contains('Accueil').should('be.visible')
    cy.contains('Monitoring').should('be.visible')
    cy.contains('Utilisateurs').should('not.exist')
    cy.contains('Tenants').should('not.exist')
  })

  it('calls logout from the auth context', () => {
    mountSidebar({
      full_name: 'Roberto Alvarado',
      role: 'vkallpa_admin',
      module_permissions: [],
      company: null,
    })

    cy.contains('button', 'Deconnexion').click()
    cy.get('@logout').should('have.been.calledOnce')
  })
})
