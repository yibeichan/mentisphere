// SPDX-License-Identifier: Apache-2.0
import { expect, test } from '@playwright/test'
import { PNG } from 'pngjs'

async function expectCanvasHasRendered(page: import('@playwright/test').Page) {
  const canvas = page.locator('canvas')
  await expect(canvas).toBeVisible()

  await expect
    .poll(async () => {
      const screenshot = await canvas.screenshot()
      const png = PNG.sync.read(screenshot)
      const sampledColors = new Set<string>()
      const stepX = Math.max(1, Math.floor(png.width / 12))
      const stepY = Math.max(1, Math.floor(png.height / 12))

      for (let y = 0; y < png.height; y += stepY) {
        for (let x = 0; x < png.width; x += stepX) {
          const pixelIndex = (png.width * y + x) << 2
          sampledColors.add(
            [
              png.data[pixelIndex],
              png.data[pixelIndex + 1],
              png.data[pixelIndex + 2],
              png.data[pixelIndex + 3],
            ].join(','),
          )
        }
      }

      return sampledColors.size > 1
    })
    .toBe(true)
}

// Matches /data/ at the site root only; Vite also serves source files under src/data/.
const isDataUrl = (url: URL) => url.pathname.startsWith('/data/')

// These tests cover the 12-region placeholder scene, which the app shows when /data/ is not served.
// The data folder is hidden for them; surface.spec.ts covers the scene drawn from data.
test.beforeEach(async ({ page }) => {
  await page.route(isDataUrl, (route) => route.fulfill({ status: 404, body: 'not found' }))
})

test('loads the atlas and renders the 3D canvas', async ({ page }) => {
  await page.goto('/')

  await expect(page.getByPlaceholder('Search brain regions or functions...')).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Region Information' })).toBeVisible()
  await expectCanvasHasRendered(page)
})

test('search selects a region and opens its learning details', async ({ page }) => {
  await page.goto('/')

  await page.getByPlaceholder('Search brain regions or functions...').fill('memory')
  await page.getByRole('button', { name: /Hippocampus/ }).click()

  await expect(page.getByRole('heading', { name: 'Hippocampus' })).toBeVisible()
  await expect(page.getByText('Episodic memory', { exact: true })).toBeVisible()
  await expect(page.getByText(/Scoville and Milner/)).toBeVisible()
})

test('enters quiz mode and shows the first prompt', async ({ page }) => {
  await page.goto('/')

  await page.getByRole('button', { name: 'Quiz' }).click()

  await expect(page.getByRole('heading', { name: 'Find The Region' })).toBeVisible()
  await expect(page.getByText('Prompt')).toBeVisible()
  await expect(page.getByText('Hippocampus')).toBeVisible()
  await expect(page.getByRole('button', { name: 'Next' })).toBeDisabled()
  await expect(page.getByText('Correct').locator('..').getByText('0')).toBeVisible()
  await expect(page.getByText('Answered').locator('..').getByText('0')).toBeVisible()
})

test('view and camera controls are available', async ({ page }) => {
  await page.goto('/')

  await page.getByRole('button', { name: 'Deep' }).click()
  await page.getByRole('button', { name: 'Left' }).click()

  await expect(page.getByRole('button', { name: 'Deep' })).toHaveClass(/bg-slate-950/)
  await expect(page.getByRole('button', { name: 'Left' })).toHaveClass(/bg-sky-700/)
  await expectCanvasHasRendered(page)
})

test('loading a URL with view state sets the UI', async ({ page }) => {
  await page.goto('/?v=1&ids=proxy:hippocampus&view=posterior')

  await expect(page.getByRole('heading', { name: 'Hippocampus' })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Back' })).toHaveClass(/bg-sky-700/)
})

test('interaction updates the URL without adding history entries', async ({ page }) => {
  await page.goto('/')
  const historyLength = await page.evaluate(() => window.history.length)

  await page.getByRole('button', { name: 'Top' }).click()
  await expect.poll(() => new URL(page.url()).searchParams.get('view')).toBe('superior')

  await page.getByPlaceholder('Search brain regions or functions...').fill('memory')
  await page.getByRole('button', { name: /Hippocampus/ }).click()
  await expect.poll(() => new URL(page.url()).searchParams.get('ids')).toBe('proxy:hippocampus')

  expect(await page.evaluate(() => window.history.length)).toBe(historyLength)

  await page.reload()
  await expect(page.getByRole('heading', { name: 'Hippocampus' })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Top' })).toHaveClass(/bg-sky-700/)
})

test('a hand-typed URL is not rewritten on load and problems are shown', async ({ page }) => {
  const typed = '/?v=2&hemi=left&foo=1&opacity=7'
  await page.goto(typed)

  const notice = page.getByRole('status', { name: 'URL notice' })
  await expect(notice).toContainText('foo: unknown parameter ignored')
  await expect(notice).toContainText('newer URL version 2')
  expect(page.url()).toBe(`http://127.0.0.1:3000${typed}`)

  // A newer version stays read-only even after interaction.
  await page.getByRole('button', { name: 'Top' }).click()
  await expect(page.getByRole('button', { name: 'Top' })).toHaveClass(/bg-sky-700/)
  expect(page.url()).toBe(`http://127.0.0.1:3000${typed}`)

  await notice.getByRole('button', { name: 'Dismiss' }).click()
  await expect(notice).toHaveCount(0)
})

test('unknown parameters survive a rewrite and values are shown as text', async ({ page }) => {
  await page.goto('/?foo=1&atlas=%3Cimg%20src%3Dx%20onerror%3Dwindow.__x%3D1%3E&view=medial')
  expect(page.url()).toContain('foo=1')
  await expect(page.getByRole('status', { name: 'URL notice' })).toContainText('<img src=x')
  await expect(page.locator('[role=status] img')).toHaveCount(0)

  await page.getByRole('button', { name: 'Top' }).click()
  await expect.poll(() => new URL(page.url()).searchParams.get('view')).toBe('superior')
  const params = new URL(page.url()).searchParams
  expect(params.get('foo')).toBe('1')
  expect(params.get('v')).toBe('1')
  expect(await page.evaluate(() => (window as unknown as { __x?: number }).__x)).toBeUndefined()
})

test('free preset keeps the URL view and back navigation re-reads the URL', async ({ page }) => {
  await page.goto('/?view=inferior')
  await page.getByRole('button', { name: 'Free' }).click()
  await page.getByRole('button', { name: 'Deep' }).click()
  await page.getByRole('button', { name: 'Left' }).click()
  await expect.poll(() => new URL(page.url()).searchParams.get('hemi')).toBe('left')
  await page.getByRole('button', { name: 'Free' }).click()
  expect(new URL(page.url()).searchParams.get('hemi')).toBe('left')

  await page.evaluate(() => {
    window.history.pushState(null, '', '/?v=1&view=posterior')
    window.dispatchEvent(new PopStateEvent('popstate'))
  })
  await expect(page.getByRole('button', { name: 'Back' })).toHaveClass(/bg-sky-700/)
  expect(page.url()).toContain('view=posterior')
})

test('without a data folder the placeholder regions work and a notice says why', async ({ page }) => {
  await page.goto('/')

  const notice = page.getByRole('status', { name: 'Data notice' })
  await expect(notice).toContainText('No data folder is available')
  await expect(notice).toContainText('12 placeholder regions')
  await expect(notice).toContainText('docs/DATA.md')
  await expect(page.getByRole('status', { name: 'Demo data' })).toHaveCount(0)

  await page.getByPlaceholder('Search brain regions or functions...').fill('memory')
  await page.getByRole('button', { name: /Hippocampus/ }).click()
  await expect(page.getByRole('heading', { name: 'Hippocampus' })).toBeVisible()
})

test('a dev server answering /data/ with its HTML page counts as no data', async ({ page }) => {
  await page.route(isDataUrl, (route) => route.fulfill({ status: 200, contentType: 'text/html', body: '<!doctype html><html></html>' }))
  await page.goto('/')
  await expect(page.getByRole('status', { name: 'Data notice' })).toContainText('HTML page, not data')
  await expect(page.getByPlaceholder('Search brain regions or functions...')).toBeVisible()
})
