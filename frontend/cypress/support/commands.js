export const adminUser = {
  id: 'user-1',
  username: 'admin',
  full_name: 'Roberto Alvarado',
  role: 'vkallpa_admin',
  module_permissions: ['admin-companies', 'admin-users', 'accueil'],
  company: null,
}

export const loginResponse = {
  access_token: 'access-token',
  refresh_token: 'refresh-token',
  user: adminUser,
}

Cypress.Commands.add('loginByApi', () => {
  cy.window().then((win) => {
    win.localStorage.setItem('vk_access_token', loginResponse.access_token)
    win.localStorage.setItem('vk_refresh_token', loginResponse.refresh_token)
  })
})
