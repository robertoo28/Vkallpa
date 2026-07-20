import {
  buildQuotaUsers,
  buildingsResponse,
  businessModuleKeys,
  clone,
  companyAdminUserItem,
  companyUserItem,
  notificationSummaryResponse,
  tenantAcme,
  usersResponse,
} from '../support/commands.js'

const field = (label) =>
  cy.contains('label', label).parent().find('input, select').first()

const openUserForm = () => {
  cy.contains('button', 'Nouvel utilisateur').click()
  cy.get('.modal-panel').should('be.visible')
}

describe('user lifecycle and permission flows', () => {
  beforeEach(() => {
    cy.intercept('GET', '/api/v1/buildings', buildingsResponse).as('buildings')
    cy.intercept('GET', '/api/v1/admin/companies', { items: [tenantAcme] }).as(
      'companies',
    )
    cy.intercept(
      'GET',
      '/api/v1/notifications/summary*',
      notificationSummaryResponse,
    ).as('notificationSummary')
  })

  it('creates a company admin with full permissions', () => {
    let users = clone(usersResponse.items)

    cy.intercept('GET', '/api/v1/users', (req) => {
      req.reply({ items: users })
    }).as('users')
    cy.intercept('POST', '/api/v1/users', (req) => {
      expect(req.body).to.deep.include({
        username: 'full-admin@acme.test',
        full_name: 'Full Permission Admin',
        role: 'company_admin',
        status: 'active',
        company_id: 'tenant-1',
        module_permissions: [],
        allowed_building_ids: ['building-a', 'building-b'],
        password: 'secret123',
      })

      const createdUser = {
        ...clone(companyAdminUserItem),
        id: 'user-full-admin',
        username: 'full-admin@acme.test',
        full_name: 'Full Permission Admin',
      }
      users = [...users, createdUser]
      req.reply({
        statusCode: 201,
        body: {
          ...createdUser,
          temporary_password: 'tmp-user-123',
        },
      })
    }).as('createFullAdmin')

    cy.visitAuthenticated('/admin/users')
    openUserForm()

    cy.get('.modal-panel').within(() => {
      field('Nom complet').clear().type('Full Permission Admin')
      field('Email').clear().type('full-admin@acme.test')
      field('Mot de passe').clear().type('secret123')
      field('Role').select('company_admin')
      field('Tenant').select('tenant-1')
      cy.contains('Admin Entreprise obtient un acces complet').should('be.visible')
      cy.contains('button', 'Creer').click()
    })

    cy.wait('@createFullAdmin')
    cy.contains('Utilisateur enregistre et invite.').should('be.visible')
    cy.contains('Full Permission Admin').should('be.visible')
  })

  it('creates a company user with selected modules and buildings only', () => {
    let users = clone(usersResponse.items)

    cy.intercept('GET', '/api/v1/users', (req) => {
      req.reply({ items: users })
    }).as('users')
    cy.intercept('POST', '/api/v1/users', (req) => {
      expect(req.body).to.deep.include({
        username: 'limited@acme.test',
        full_name: 'Limited User',
        role: 'company_user',
        status: 'active',
        company_id: 'tenant-1',
        module_permissions: ['accueil', 'parc-immobilier'],
        allowed_building_ids: ['building-b'],
      })

      const createdUser = {
        ...clone(companyUserItem),
        id: 'user-limited',
        username: 'limited@acme.test',
        full_name: 'Limited User',
        effective_module_permissions: ['accueil', 'parc-immobilier'],
        allowed_building_ids: ['building-b'],
        effective_building_ids: ['building-b'],
      }
      users = [...users, createdUser]
      req.reply({ statusCode: 201, body: createdUser })
    }).as('createLimitedUser')

    cy.visitAuthenticated('/admin/users')
    openUserForm()

    cy.get('.modal-panel').within(() => {
      field('Nom complet').clear().type('Limited User')
      field('Email').clear().type('limited@acme.test')
      field('Role').select('company_user')
      field('Tenant').select('tenant-1')
      cy.contains('label.checkbox-item', 'Monitoring').find('input').uncheck()
      cy.contains('label.checkbox-item', 'Parc immobilier').find('input').check()
      field('Batiments autorises').select(['building-b'])
      cy.contains('button', 'Creer').click()
    })

    cy.wait('@createLimitedUser')
    cy.contains('Utilisateur enregistre et invite correctement.').should('be.visible')
    cy.contains('Limited User').should('be.visible')
    cy.contains('.table-row', 'Limited User').within(() => {
      cy.contains('Accueil, Parc immobilier').should('be.visible')
    })
  })

  it('deactivates a user from the users table', () => {
    let users = [
      ...clone(usersResponse.items),
      {
        ...clone(companyUserItem),
        id: 'user-limited',
        username: 'limited@acme.test',
        full_name: 'Limited User',
      },
    ]

    cy.intercept('GET', '/api/v1/users', (req) => {
      req.reply({ items: users })
    }).as('users')
    cy.intercept('PATCH', '/api/v1/users/user-limited', (req) => {
      expect(req.body).to.deep.equal({ status: 'inactive' })
      users = users.map((user) =>
        user.id === 'user-limited' ? { ...user, status: 'inactive' } : user,
      )
      req.reply({ body: users.find((user) => user.id === 'user-limited') })
    }).as('deactivateUser')

    cy.visitAuthenticated('/admin/users')

    cy.contains('.table-row', 'Limited User').within(() => {
      cy.contains('button', 'Desactiver').click()
    })

    cy.wait('@deactivateUser')
    cy.contains('Utilisateur desactive correctement.').should('be.visible')
    cy.contains('.table-row', 'Limited User').within(() => {
      cy.contains('Inactif').should('be.visible')
    })
  })

  it('shows the quota error when a capped tenant exceeds 20 users', () => {
    const quotaTenant = {
      ...tenantAcme,
      user_count: 20,
      user_quota: 20,
    }
    const quotaUsers = buildQuotaUsers(20)

    cy.intercept('GET', '/api/v1/admin/companies', { items: [quotaTenant] }).as(
      'quotaCompanies',
    )
    cy.intercept('GET', '/api/v1/users', { items: quotaUsers }).as('quotaUsers')
    cy.intercept('POST', '/api/v1/users', {
      statusCode: 409,
      body: { detail: 'User quota exceeded' },
    }).as('quotaExceeded')

    cy.visitAuthenticated('/admin/users')
    openUserForm()

    cy.get('.modal-panel').within(() => {
      field('Nom complet').clear().type('User 21')
      field('Email').clear().type('user21@acme.test')
      field('Role').select('company_user')
      field('Tenant').select('tenant-1')
      businessModuleKeys
        .filter((moduleKey) => moduleKey === 'accueil')
        .forEach(() => {
          cy.contains('label.checkbox-item', 'Accueil').find('input').check()
        })
      field('Batiments autorises').select(['building-a'])
      cy.contains('button', 'Creer').click()
    })

    cy.wait('@quotaExceeded')
    cy.contains("Impossible d'enregistrer l'utilisateur.").should('be.visible')
  })
})
