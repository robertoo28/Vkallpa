import { mount } from 'cypress/react'

import ChartSkeleton from '../../src/components/ChartSkeleton.jsx'

describe('ChartSkeleton', () => {
  it('keeps a stable chart-sized loading state', () => {
    mount(<ChartSkeleton height={360} label="Chargement test" />)

    cy.get('[role="status"]')
      .should('have.attr', 'aria-label', 'Chargement test')
      .and('have.css', 'min-height', '360px')
    cy.get('.chart-skeleton-bars span').should('have.length', 8)
    cy.get('.chart-skeleton-grid-lines span').should('have.length', 5)
  })
})
