// SPDX-License-Identifier: Apache-2.0
import { execFileSync } from 'node:child_process'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { defineConfig, devices } from '@playwright/test'
import { addSecondAtlas } from './e2e/secondAtlas'

// The e2e tests run against the synthetic demo dataset, built into a temporary folder
// outside git. The config is loaded again in every worker, so the folder is built once
// and its path travels in the environment.
function demoDataFolder(): string {
  const existing = process.env.MENTI_E2E_DATA
  if (existing) return existing
  const folder = fs.mkdtempSync(path.join(os.tmpdir(), 'mentisphere-e2e-'))
  const pipeline = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..', 'pipeline')
  // build-demo needs an empty or new folder: give it a child of the fresh temporary one.
  const data = path.join(folder, 'data')
  execFileSync('uv', ['run', '--locked', '--directory', pipeline, 'menti-pipeline', 'build-demo', data], { stdio: 'inherit' })
  addSecondAtlas(data)
  process.env.MENTI_E2E_DATA = data
  process.on('exit', () => fs.rmSync(folder, { recursive: true, force: true }))
  return data
}

const dataFolder = demoDataFolder()

export default defineConfig({
  testDir: './e2e',
  timeout: 30_000,
  expect: {
    timeout: 8_000,
  },
  fullyParallel: true,
  // Pages render with software WebGL; more than two at once starve each other and time out.
  // On CI the 2-core runner keeps Playwright's default of one worker.
  workers: process.env.CI ? 1 : 2,
  reporter: [['list']],
  use: {
    baseURL: 'http://127.0.0.1:3000',
    trace: 'on-first-retry',
  },
  webServer: {
    command: 'npm run dev -- --host 127.0.0.1',
    url: 'http://127.0.0.1:3000',
    reuseExistingServer: !process.env.CI,
    stdout: 'pipe',
    stderr: 'pipe',
    env: { MENTI_DATA: dataFolder },
  },
  projects: [
    {
      name: 'chromium',
      use: { ...devices['Desktop Chrome'] },
    },
  ],
})
