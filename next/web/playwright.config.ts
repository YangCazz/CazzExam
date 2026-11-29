import { defineConfig } from '@playwright/test'

const apiPort = '18011'
const webPort = '15175'
const apiUrl = 'http://127.0.0.1:' + apiPort
const webUrl = 'http://127.0.0.1:' + webPort

export default defineConfig({
  testDir: './tests',
  workers: 1,
  use: {
    baseURL: webUrl,
    launchOptions: { executablePath: process.env.CHROMIUM_PATH, args: ['--no-sandbox'] },
  },
  webServer: [
    {
      command: 'node tests/serve-api.mjs',
      env: { CAZZEXAM_STUDY_DB: ':memory:', CAZZEXAM_TEST_API_PORT: apiPort },
      url: apiUrl + '/api/v1/study',
    },
    {
      command: 'npm run dev -- --port ' + webPort,
      env: { CAZZEXAM_NEXT_API: apiUrl },
      url: webUrl,
    },
  ],
})
