// SPDX-License-Identifier: Apache-2.0
// The demo volume atlas `demo-sub`: three blobs, blob_1 on the left (red), blob_2 on the right
// (green) and blob_3 on the midline without a hemisphere (blue), inside the demo midthickness
// shell. Seen from the top, screen right is +x and screen up is anterior, so all three show.
import { expect as baseExpect, test, type Page } from '@playwright/test'
import { PNG } from 'pngjs'

// A translucent shell over the whole canvas is slow to draw in software WebGL, much more so on a
// busy machine, so these tests wait longer than the others.
test.describe.configure({ timeout: 120_000 })
const expect = baseExpect.configure({ timeout: 30_000 })

// The page may repeat a request that a test has already seen answered (StrictMode runs effects twice).
test.afterEach(async ({ page }) => {
  await page.unrouteAll({ behavior: 'ignoreErrors' })
})

const TOP = '/?v=1&atlas=demo-sub&view=superior'

type BlobColor = 'red' | 'green' | 'blue'

const isColor: Record<BlobColor, (r: number, g: number, b: number) => boolean> = {
  red: (r, g, b) => r - g > 70 && r - b > 40,
  green: (r, g, b) => g - r > 50 && g - b > 40,
  blue: (r, g, b) => b - r > 50 && b - g > 30,
}

/** Rows of the canvas that the search box (top) and the controls (bottom) lie over; pixel counts skip them. */
const TOP_ROWS = 90
const BOTTOM_ROWS = 140

/** How many canvas pixels have a blob's full color, and where their middle is (page coordinates). */
async function find(page: Page, color: BlobColor): Promise<{ count: number; x: number; y: number }> {
  const canvas = page.locator('canvas')
  const box = await canvas.boundingBox()
  if (!box) throw new Error('no canvas')
  const { width, height, data } = PNG.sync.read(await canvas.screenshot())
  let count = 0
  let sumX = 0
  let sumY = 0
  for (let y = TOP_ROWS; y < height - BOTTOM_ROWS; y++) {
    for (let x = 0; x < width; x++) {
      const p = (width * y + x) << 2
      if (!isColor[color](data[p], data[p + 1], data[p + 2])) continue
      count += 1
      sumX += x
      sumY += y
    }
  }
  return { count, x: box.x + sumX / Math.max(1, count), y: box.y + sumY / Math.max(1, count) }
}

/** How many canvas pixels satisfy a test of their color. */
async function countPixels(page: Page, match: (r: number, g: number, b: number) => boolean): Promise<number> {
  const { width, height, data } = PNG.sync.read(await page.locator('canvas').screenshot())
  let count = 0
  for (let y = TOP_ROWS; y < height - BOTTOM_ROWS; y++) {
    for (let x = 0; x < width; x++) {
      const p = (width * y + x) << 2
      if (match(data[p], data[p + 1], data[p + 2])) count += 1
    }
  }
  return count
}

/** Away from the scene background (#eef2f7): meshes and shell. */
const notBackground = (r: number, g: number, b: number) => Math.abs(r - 0xee) + Math.abs(g - 0xf2) + Math.abs(b - 0xf7) > 20
const drawn = (page: Page) => countPixels(page, notBackground)
/** Drawn and nearly gray: the shell, where no mesh is behind it. */
const grayPixels = (page: Page) => countPixels(page, (r, g, b) => notBackground(r, g, b) && Math.max(r, g, b) - Math.min(r, g, b) < 20)

async function waitForMeshes(page: Page, color: BlobColor = 'blue') {
  await expect(page.getByRole('combobox', { name: 'Atlas' })).toBeVisible()
  await expect(page.getByRole('status', { name: 'Loading' })).toHaveCount(0)
  await expect.poll(async () => (await find(page, color)).count).toBeGreaterThan(200)
}

async function clickBlob(page: Page, color: BlobColor) {
  const { x, y } = await find(page, color)
  await page.mouse.click(x, y)
}

const ids = (page: Page) => new URL(page.url()).searchParams.get('ids')

test('draws one mesh per region in its color, inside the shell', async ({ page }) => {
  await page.goto(TOP)
  await waitForMeshes(page)
  const red = await find(page, 'red')
  const green = await find(page, 'green')
  const blue = await find(page, 'blue')
  expect(red.count).toBeGreaterThan(200)
  expect(green.count).toBeGreaterThan(200)
  // Left is left, right is right, and the midline blob lies between them.
  expect(red.x).toBeLessThan(blue.x)
  expect(blue.x).toBeLessThan(green.x)
  // The shell covers much more of the canvas than the blobs.
  expect(await drawn(page)).toBeGreaterThan(3 * (red.count + green.count + blue.count))
  await expect(page.getByRole('status', { name: 'No brain outline' })).toHaveCount(0)
  await expect(page.getByRole('alert')).toHaveCount(0)
})

for (const [color, id, name, hemisphere] of [
  ['red', 'demo-sub:blob_1', 'Demo blob 1', 'Left'],
  ['green', 'demo-sub:blob_2', 'Demo blob 2', 'Right'],
  ['blue', 'demo-sub:blob_3', 'Demo blob 3', 'Not specified'],
] as const) {
  test(`a click on ${id} through the shell selects it and the link reopens it`, async ({ page }) => {
    await page.goto(TOP)
    await waitForMeshes(page)
    await clickBlob(page, color)
    await expect(page.getByRole('heading', { name })).toBeVisible()
    await expect(page.locator('aside code')).toHaveText(id)
    await expect(page.locator('aside')).toContainText(hemisphere)
    await expect.poll(() => ids(page)).toBe(id)

    await page.reload()
    await expect(page.getByRole('heading', { name })).toBeVisible()
    await waitForMeshes(page, color)
  })
}

test('ids in the link highlight their region and fade the others; a background click clears them', async ({ page }) => {
  await page.goto(`${TOP}&ids=demo-sub:blob_2,demo:R_8`)
  await waitForMeshes(page, 'green')
  await expect.poll(async () => (await find(page, 'red')).count).toBe(0)
  expect((await find(page, 'blue')).count).toBe(0)
  await expect(page.locator('aside')).toContainText('1 highlighted id(s) belong to other atlases')

  const box = await page.locator('canvas').boundingBox()
  await page.mouse.click(box!.x + 6, box!.y + box!.height / 2)
  await expect.poll(() => ids(page)).toBe('demo:R_8')
  await expect.poll(async () => (await find(page, 'red')).count).toBeGreaterThan(200)
})

test('a selected region hidden behind another one still shows through it', async ({ page }) => {
  const reddish = () => countPixels(page, (r, g) => r - g > 30)
  // From the right, blob_1 lies almost wholly behind blob_2.
  await page.goto('/?v=1&atlas=demo-sub')
  await waitForMeshes(page, 'green')
  const before = await reddish()
  await page.goto('/?v=1&atlas=demo-sub&ids=demo-sub:blob_1')
  await expect(page.locator('aside code')).toHaveText('demo-sub:blob_1')
  await expect(page.getByRole('status', { name: 'Loading' })).toHaveCount(0)
  // blob_1's color is drawn faintly over the faded blob_2, on far more pixels than peek out beside it.
  await expect.poll(reddish).toBeGreaterThan(before + 2000)
})

test('the hemisphere choice filters the meshes and always keeps the region without a hemisphere', async ({ page }) => {
  await page.goto(TOP)
  await waitForMeshes(page)

  await page.getByRole('button', { name: 'LH' }).click()
  await expect.poll(async () => (await find(page, 'green')).count).toBe(0)
  expect((await find(page, 'red')).count).toBeGreaterThan(200)
  expect((await find(page, 'blue')).count).toBeGreaterThan(200)

  await page.getByRole('button', { name: 'RH' }).click()
  await expect.poll(async () => (await find(page, 'red')).count).toBe(0)
  expect((await find(page, 'green')).count).toBeGreaterThan(200)
  expect((await find(page, 'blue')).count).toBeGreaterThan(200)
})

test('a medial view with both hemispheres hides the right-hand meshes', async ({ page }) => {
  await page.goto('/?v=1&atlas=demo-sub&view=medial&ids=demo-sub:blob_2')
  await expect(page.getByRole('status', { name: 'Hidden hemisphere' })).toContainText('hidden in the medial view')
  await expect(page.getByRole('status', { name: 'Loading' })).toHaveCount(0)
  // blob_1 and blob_3 are drawn faded, blob_2 not at all.
  await expect.poll(() => drawn(page)).toBeGreaterThan(200)
  expect((await find(page, 'green')).count).toBe(0)
})

test('search finds a region of the volume atlas and selects it', async ({ page }) => {
  await page.goto(TOP)
  await waitForMeshes(page)
  await page.getByPlaceholder('Search regions of this atlas...').fill('blob 3')
  await page.getByRole('button', { name: /demo-sub:blob_3/ }).click()
  await expect(page.getByRole('heading', { name: 'Demo blob 3' })).toBeVisible()
  await expect.poll(() => ids(page)).toBe('demo-sub:blob_3')
})

test('switching between surface and volume atlases keeps the surface choice and all ids', async ({ page }) => {
  await page.goto('/?v=1&atlas=demo&view=superior&surface=midthickness&ids=demo:R_8')
  await expect(page.getByRole('status', { name: 'Loading' })).toHaveCount(0)
  const atlas = page.getByRole('combobox', { name: 'Atlas' })
  const midthickness = page.getByRole('button', { name: 'Midthickness' })
  await expect(midthickness).toHaveAttribute('aria-pressed', 'true')

  for (let round = 0; round < 2; round++) {
    await atlas.selectOption('demo-sub')
    await waitForMeshes(page)
    await expect(midthickness).toBeDisabled()
    await expect(page.getByRole('button', { name: 'Inflated', exact: true })).toBeDisabled()
    await expect(page.getByRole('group', { name: 'Surface' })).toContainText('not used here')
    await expect(page.getByRole('group', { name: 'Surface' })).toHaveAccessibleDescription('not used here')
    expect(new URL(page.url()).searchParams.get('surface')).toBe('midthickness')
    if (round === 0) await clickBlob(page, 'blue')
    await expect.poll(() => ids(page)).toBe('demo:R_8,demo-sub:blob_3')

    await atlas.selectOption('demo')
    await expect(page.getByRole('heading', { name: 'Demo parcel 8 (R)' })).toBeVisible()
    await expect(midthickness).toBeEnabled()
    await expect(midthickness).toHaveAttribute('aria-pressed', 'true')
    await expect(page.getByRole('group', { name: 'Surface' })).not.toContainText('not used')
  }
  await expect(page.getByRole('alert')).toHaveCount(0)
})

test('a volume atlas in a space no surface atlas has is drawn without a shell, and says so', async ({ page }) => {
  await page.goto(TOP)
  await waitForMeshes(page)
  expect(await grayPixels(page)).toBeGreaterThan(20_000)

  await page.route('**/data/catalog.json', async (route) => {
    const response = await route.fetch()
    const catalog = await response.json()
    catalog.atlases.find((atlas: { key: string }) => atlas.key === 'demo-sub').space = 'another-space'
    await route.fulfill({ response, json: catalog })
  })
  await page.reload()
  await expect(page.getByRole('status', { name: 'No brain outline' })).toContainText('without an outline')
  await waitForMeshes(page)
  // Only the dark side faces of the blobs may count as gray now.
  expect(await grayPixels(page)).toBeLessThan(2000)
})

const mesh = (label: string) => `**/data/subcortex/demo-sub/${label}.glb`

test('meshes swapped between hemispheres are refused and nothing is drawn', async ({ page }) => {
  await page.route(mesh('blob_1'), async (route) => {
    const response = await route.fetch({ url: new URL('/data/subcortex/demo-sub/blob_2.glb', page.url()).toString() })
    await route.fulfill({ response, body: await response.body() })
  })
  await page.goto(TOP)
  await expect(page.getByRole('alert')).toContainText('Not drawn')
  await expect(page.getByRole('alert')).toContainText('wrong side')
  expect(await drawn(page)).toBe(0)
})

test('a missing or unreadable region mesh is refused', async ({ page }) => {
  await page.route(mesh('blob_3'), (route) => route.fulfill({ status: 404, body: 'not found' }))
  await page.goto(TOP)
  await expect(page.getByRole('alert')).toContainText('the mesh of region demo-sub:blob_3 is not in the data folder')
  expect(await drawn(page)).toBe(0)

  await page.unroute(mesh('blob_3'))
  await page.route(mesh('blob_3'), (route) => route.fulfill({ status: 200, body: 'not a mesh at all, just text' }))
  await page.reload()
  await expect(page.getByRole('alert')).toContainText('blob_3.glb is not a readable GLB file')
  expect(await drawn(page)).toBe(0)
})

test('a volume atlas whose table disagrees with the catalog is refused', async ({ page }) => {
  await page.route('**/data/labels/demo-sub/table.json', async (route) => {
    const response = await route.fetch()
    const table = await response.json()
    table[0].name = 'WRONG NAME'
    await route.fulfill({ response, json: table })
  })
  await page.goto(TOP)
  await expect(page.getByRole('alert')).toContainText('disagree about demo-sub:blob_1')
  expect(await drawn(page)).toBe(0)
})

test('a click where two meshes overlap selects the near one', async ({ page }) => {
  // Seen from the right, blob_1 lies almost wholly behind blob_2.
  await page.goto('/?v=1&atlas=demo-sub')
  await waitForMeshes(page, 'green')
  await clickBlob(page, 'green')
  await expect(page.locator('aside code')).toHaveText('demo-sub:blob_2')
  await expect.poll(() => ids(page)).toBe('demo-sub:blob_2')
})

test('a drag that starts on a mesh does not select it', async ({ page }) => {
  // The faded blob_3 is found by where the unfaded view has it.
  await page.goto(TOP)
  await waitForMeshes(page)
  const blue = await find(page, 'blue')
  await page.goto(`${TOP}&ids=demo-sub:blob_1`)
  await expect(page.locator('aside code')).toHaveText('demo-sub:blob_1')
  await waitForMeshes(page, 'red')
  // A short drag: the mesh is still under the pointer when the button is released.
  await page.mouse.move(blue.x, blue.y)
  await page.mouse.down()
  await page.mouse.move(blue.x + 8, blue.y, { steps: 4 })
  await page.mouse.up()
  await page.waitForTimeout(500)
  expect(ids(page)).toBe('demo-sub:blob_1')
  await expect(page.locator('aside code')).toHaveText('demo-sub:blob_1')
})

test('a volume atlas offers the same surface buttons as the atlases of its shell, disabled', async ({ page }) => {
  await page.route('**/data/surfaces/demo-surf/*.veryinflated.glb', (route) => route.fulfill({ status: 200, body: '' }))
  await page.goto(TOP)
  await expect(page.getByRole('button', { name: 'Very inflated' })).toBeDisabled()
})

/** GPU buffers that exist now: counted at the WebGL calls, so it holds whatever the app says it freed. */
async function countBuffers(page: Page) {
  await page.addInitScript(() => {
    const live = new Set<WebGLBuffer>()
    const proto = WebGL2RenderingContext.prototype
    const { createBuffer, deleteBuffer } = proto
    proto.createBuffer = function () {
      const buffer = createBuffer.call(this)
      live.add(buffer)
      return buffer
    }
    proto.deleteBuffer = function (buffer) {
      if (buffer) live.delete(buffer)
      deleteBuffer.call(this, buffer)
    }
    Object.assign(window, { liveBuffers: () => live.size })
  })
}

test('switching atlases again and again leaves no geometry behind', async ({ page }) => {
  await countBuffers(page)
  const buffers = () => page.evaluate(() => (window as unknown as { liveBuffers: () => number }).liveBuffers())
  await page.goto('/?v=1&atlas=demo&view=superior')
  const atlas = page.getByRole('combobox', { name: 'Atlas' })
  const counts: Record<string, number[]> = { demo: [], 'demo-sub': [], demo2: [] }

  async function show(key: string) {
    await atlas.selectOption(key)
    await expect(page.getByRole('status', { name: 'Loading' })).toHaveCount(0)
    if (key === 'demo-sub') await waitForMeshes(page)
    // Let the frames after the switch be drawn: they are when buffers are uploaded and freed.
    await page.waitForTimeout(700)
    counts[key].push(await buffers())
  }

  await expect(atlas).toBeVisible()
  for (let round = 0; round < 3; round++) for (const key of ['demo', 'demo-sub', 'demo2']) await show(key)

  for (const key of Object.keys(counts)) {
    expect(counts[key][0], key).toBeGreaterThan(0)
    expect(counts[key], key).toEqual([counts[key][0], counts[key][0], counts[key][0]])
  }
})
