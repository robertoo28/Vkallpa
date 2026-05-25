import { defineConfig } from 'cypress'

export default defineConfig({
  trashAssetsBeforeRuns: true,
  video: false,
  viewportHeight: 1100,
  viewportWidth: 1440,
  e2e: {
    baseUrl: 'http://127.0.0.1:5178',
    supportFile: 'cypress/support/e2e.js',
  },
  component: {
    devServer: {
      framework: 'react',
      bundler: 'vite',
    },
    supportFile: 'cypress/support/component.js',
  },
})
