import { mount } from 'cypress/react'

import {
  EmptyState,
  FeedbackMessage,
  LoadingState,
} from '../../src/components/PageState.jsx'

describe('PageState', () => {
  it('renders a stable accessible loading state', () => {
    mount(<LoadingState message="Chargement des donnees" title="Chargement" />)

    cy.get('[role="status"]')
      .should('have.class', 'state-panel')
      .and('contain', 'Chargement')
      .and('contain', 'Chargement des donnees')
  })

  it('renders compact feedback and empty states consistently', () => {
    mount(
      <>
        <FeedbackMessage variant="error">Impossible de charger.</FeedbackMessage>
        <EmptyState
          message="Aucun resultat ne correspond aux filtres."
          title="Aucun resultat"
        />
      </>,
    )

    cy.get('.state-panel.error.compact').should(
      'contain',
      'Impossible de charger.',
    )
    cy.get('.state-panel.empty')
      .should('contain', 'Aucun resultat')
      .and('contain', 'Aucun resultat ne correspond aux filtres.')
  })
})
