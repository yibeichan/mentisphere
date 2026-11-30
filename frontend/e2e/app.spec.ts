// SPDX-License-Identifier: Apache-2.0
// URL state and the no-data page. The surface itself is covered in surface.spec.ts.
import { expect, test, type Page } from '@playwright/test'

// Matches /data/ at the site root only; Vite also serves source files under src/data/.
const isDataUrl = (url: URL) => url.pathname.startsWith('/data/')
const origin = 'http://127.0.0.1:3000'

async function hideData(page: Page) {
  await page.route(isDataUrl, (route) => route.fulfill({ status: 404, body: 'not found' }))
}

test('without a data folder the page says so and shows how to build and serve one', async ({ page }) => {
  await hideData(page)
  await page.goto('/')

  const panel = page.getByRole('status', { name: 'No data folder' })
  await expect(panel).toContainText('No data folder is being served')
  await expect(panel).toContainText('cd pipeline && uv run --locked menti-pipeline build-demo <dir>')
  await expect(panel).toContainText('MENTI_DATA=<dir> npm run dev')
  await expect(panel).toContainText('menti serve --data <dir>')
  await expect(panel).toContainText('docs/DATA.md')
  await expect(page.locator('canvas')).toHaveCount(0)
  await expect(page.getByRole('alert')).toHaveCount(0)
})

test('a network failure on /data/ says the folder could not be reached, with the reason', async ({ page }) => {
  await page.route(isDataUrl, (route) => route.abort('failed'))
  await page.goto('/')

  const panel = page.getByRole('status', { name: 'No data folder' })
  await expect(panel).toContainText('The data folder could not be reached')
  await expect(panel).toContainText('network error')
  await expect(panel).not.toContainText('No data folder is being served')
  await expect(panel).toContainText('menti serve --data <dir>')
})

test('a dev server answering /data/ with its HTML page counts as no data', async ({ page }) => {
  await page.route(isDataUrl, (route) => route.fulfill({ status: 200, contentType: 'text/html', body: '<!doctype html><html></html>' }))
  await page.goto('/')
  await expect(page.getByRole('status', { name: 'No data folder' })).toContainText('HTML page, not data')
})

test('a link from the time of the placeholder regions loads, names what is ignored and keeps the rest', async ({ page }) => {
  await page.goto('/?v=1&ids=proxy:hippocampus,demo:R_8&view=posterior')

  const notice = page.getByRole('status', { name: 'URL notice' })
  await expect(notice).toContainText('proxy:hippocampus')
  await expect(notice).toContainText('removed placeholder region')
  await expect(page.getByRole('heading', { name: 'Demo parcel 8 (R)' })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Back' })).toHaveAttribute('aria-pressed', 'true')
  await expect(page.getByRole('alert')).toHaveCount(0)
})

test('loading a URL with view state sets the UI', async ({ page }) => {
  await page.goto('/?v=1&ids=demo:L_2&view=posterior&hemi=left')

  await expect(page.getByRole('heading', { name: 'Demo parcel 2 (L)' })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Back' })).toHaveAttribute('aria-pressed', 'true')
  await expect(page.getByRole('button', { name: 'LH' })).toHaveAttribute('aria-pressed', 'true')
})

test('interaction updates the URL without adding history entries', async ({ page }) => {
  await page.goto('/')
  await expect(page.getByRole('combobox', { name: 'Atlas' })).toBeVisible()
  const historyLength = await page.evaluate(() => window.history.length)

  await page.getByRole('button', { name: 'Top' }).click()
  await expect.poll(() => new URL(page.url()).searchParams.get('view')).toBe('superior')

  await page.getByPlaceholder('Search regions of this atlas...').fill('parcel 3')
  await page.getByRole('button', { name: /demo:R_3/ }).click()
  await expect.poll(() => new URL(page.url()).searchParams.get('ids')).toBe('demo:R_3')

  expect(await page.evaluate(() => window.history.length)).toBe(historyLength)

  await page.reload()
  await expect(page.getByRole('heading', { name: 'Demo parcel 3 (R)' })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Top' })).toHaveAttribute('aria-pressed', 'true')
})

test('a hand-typed URL is not rewritten on load and problems are shown', async ({ page }) => {
  const typed = '/?v=2&hemi=left&foo=1&opacity=7'
  await page.goto(typed)

  const notice = page.getByRole('status', { name: 'URL notice' })
  await expect(notice).toContainText('foo: unknown parameter ignored')
  await expect(notice).toContainText('newer URL version 2')
  expect(page.url()).toBe(`${origin}${typed}`)

  // A newer version stays read-only even after interaction.
  await page.getByRole('button', { name: 'Top' }).click()
  await expect(page.getByRole('button', { name: 'Top' })).toHaveAttribute('aria-pressed', 'true')
  expect(page.url()).toBe(`${origin}${typed}`)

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

test('back navigation re-reads the URL', async ({ page }) => {
  await page.goto('/?view=inferior')
  await page.getByRole('button', { name: 'LH' }).click()
  await expect.poll(() => new URL(page.url()).searchParams.get('hemi')).toBe('left')

  await page.evaluate(() => {
    window.history.pushState(null, '', '/?v=1&view=posterior')
    window.dispatchEvent(new PopStateEvent('popstate'))
  })
  await expect(page.getByRole('button', { name: 'Back' })).toHaveAttribute('aria-pressed', 'true')
  await expect(page.getByRole('button', { name: 'Both' })).toHaveAttribute('aria-pressed', 'true')
  expect(page.url()).toContain('view=posterior')
})
