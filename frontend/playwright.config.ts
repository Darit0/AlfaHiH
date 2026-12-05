import { defineConfig } from '@playwright/test'

const port = process.env.PLAYWRIGHT_PORT ?? (process.env.CHAT_PROPOSAL_PROBE === '1' ? '5174' : '5173')
const baseURL = `http://127.0.0.1:${port}`

export default defineConfig({
  testDir: './tests',
  testMatch: '**/*.spec.ts',
  use: {
    baseURL,
    viewport: { width: 1280, height: 720 },
    trace: 'retain-on-failure',
  },
  webServer: {
    command: `npm run dev -- --strictPort --port ${port}`,
    url: baseURL,
    reuseExistingServer: !process.env.API_PROXY_TARGET && process.env.CHAT_PROPOSAL_PROBE !== '1',
  },
})
