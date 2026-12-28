// SPDX-License-Identifier: Apache-2.0
// Scene drawn from the data folder. playwright.config.ts builds the synthetic demo dataset
// and serves it at /data/: the surface is an ellipsoid per hemisphere whose parcels are the
// eight octants of the sphere (label n of 1..8 for L, 9..16 for R; octant = 4*(x>0) + 2*(y>0) + (z>0)),
// with the two poles unlabeled.
import { expect, test, type Page } from '@playwright/test'
import { PNG } from 'pngjs'

// The page may repeat a request that a test has already seen answered (StrictMode runs effects twice).
test.afterEach(async ({ page }) => {
  await page.unrouteAll({ behavior: 'ignoreErrors' })
})

const RIGHT = '/?v=1&atlas=demo&hemi=right&view=lateral&surface=inflated'
const LEFT = '/?v=1&atlas=demo&hemi=left&view=lateral&surface=inflated'

async function canvasBox(page: Page) {
  const box = await page.locator('canvas').boundingBox()
  if (!box) throw new Error('no canvas')
  return box
}

/**
 * In a lateral view from the right (camera on +x, z up) screen-right is anterior (+y); from the left
 * it is posterior. A click up and to the right of the center therefore lands on y > 0, z > 0 for the
 * right hemisphere (R octant 7, label 16, id demo:R_8) and y < 0, z > 0 for the left (octant 1, label 2, id demo:L_2).
 */
async function clickUpRight(page: Page) {
  const box = await canvasBox(page)
  await page.mouse.click(box.x + box.width / 2 + 60, box.y + box.height / 2 - 60)
}

async function pixelUpRight(page: Page): Promise<[number, number, number]> {
  let shot: Buffer
  try {
    shot = await page.locator('canvas').screenshot()
  } catch {
    return [0xee, 0xf2, 0xf7] // the canvas was being replaced: count as background and poll again
  }
  const png = PNG.sync.read(shot)
  const x = Math.floor(png.width / 2) + 60
  const y = Math.floor(png.height / 2) - 60
  const i = (png.width * y + x) << 2
  return [png.data[i], png.data[i + 1], png.data[i + 2]]
}

const distanceFromBackground = ([r, g, b]: number[]) => Math.abs(r - 0xee) + Math.abs(g - 0xf2) + Math.abs(b - 0xf7)
const spread = ([r, g, b]: number[]) => Math.max(r, g, b) - Math.min(r, g, b)

async function waitForSurface(page: Page) {
  // The canvas is replaced when the data index arrives; wait for the surface-mode controls first.
  await expect(page.getByRole('combobox', { name: 'Atlas' })).toBeVisible()
  await expect(page.getByRole('status', { name: 'Loading' })).toHaveCount(0)
  await expect(page.locator('canvas')).toBeVisible()
  // The surface is drawn once the pixel stops being the scene background (#eef2f7).
  await expect.poll(async () => distanceFromBackground(await pixelUpRight(page))).toBeGreaterThan(40)
}

test('shows the demo banner and the atlas switch', async ({ page }) => {
  await page.goto('/')

  await expect(page.getByRole('status', { name: 'Demo data' })).toContainText('synthetic demo data')
  await expect(page.getByRole('status', { name: 'Demo data' })).toContainText('docs/DATA.md')
  const atlas = page.getByRole('combobox', { name: 'Atlas' })
  await expect(atlas.locator('option')).toHaveText([
    'Demo parcellation (synthetic)',
    'Demo subcortical blobs (synthetic)',
    'Second demo parcellation (synthetic)',
  ])
  await expect(page.getByRole('status', { name: 'No data folder' })).toHaveCount(0)
  await waitForSurface(page)
})

test('a click on the right hemisphere selects the right region and writes the URL', async ({ page }) => {
  await page.goto(RIGHT)
  await waitForSurface(page)
  await clickUpRight(page)

  await expect(page.getByRole('heading', { name: 'Demo parcel 8 (R)' })).toBeVisible()
  await expect(page.locator('aside code')).toHaveText('demo:R_8')
  await expect(page.locator('aside')).toContainText('Right')
  await expect.poll(() => new URL(page.url()).searchParams.get('ids')).toBe('demo:R_8')

  await page.reload()
  await expect(page.getByRole('heading', { name: 'Demo parcel 8 (R)' })).toBeVisible()
})

test('a click on the left hemisphere selects the left region, not its right-hand twin', async ({ page }) => {
  await page.goto(LEFT)
  await waitForSurface(page)
  await clickUpRight(page)

  await expect(page.getByRole('heading', { name: 'Demo parcel 2 (L)' })).toBeVisible()
  await expect(page.locator('aside code')).toHaveText('demo:L_2')
  await expect(page.locator('aside')).toContainText('Left')
  await expect.poll(() => new URL(page.url()).searchParams.get('ids')).toBe('demo:L_2')
})

test('the URL highlights the region it names and a click elsewhere moves the highlight', async ({ page }) => {
  await page.goto(`${RIGHT}&ids=demo:R_8`)
  await expect(page.locator('aside code')).toHaveText('demo:R_8')
  await waitForSurface(page)
  const selected = await pixelUpRight(page)

  await page.goto(`${RIGHT}&ids=demo:R_1`)
  await expect(page.locator('aside code')).toHaveText('demo:R_1')
  await waitForSurface(page)
  const faded = await pixelUpRight(page)

  // The same pixel is full color when its region is selected and faded when another one is.
  expect(spread(selected)).toBeGreaterThan(spread(faded) + 20)
})

/** Canvas pixels at least as dark as a lit outline. */
async function darkPixels(page: Page): Promise<number> {
  const png = PNG.sync.read(await page.locator('canvas').screenshot())
  let n = 0
  for (let i = 0; i < png.data.length; i += 4) if (Math.max(png.data[i], png.data[i + 1], png.data[i + 2]) < 60) n++
  return n
}

test('a selected region in view gets a dark outline', async ({ page }) => {
  // Both views fade the right hemisphere; only the second has its selected region in it.
  await page.goto(`${RIGHT}&ids=demo:L_1`)
  await expect(page.locator('aside code')).toHaveText('demo:L_1')
  await waitForSurface(page)
  const without = await darkPixels(page)

  await page.goto(`${RIGHT}&ids=demo:R_8`)
  await expect(page.locator('aside code')).toHaveText('demo:R_8')
  await waitForSurface(page)
  await expect.poll(() => darkPixels(page)).toBeGreaterThan(without + 500)
})

test('selection keeps ids of other atlases and a click on the background clears only this atlas', async ({ page }) => {
  await page.goto(`${RIGHT}&ids=other:hippocampus`)
  await waitForSurface(page)
  await clickUpRight(page)
  await expect.poll(() => new URL(page.url()).searchParams.get('ids')).toBe('other:hippocampus,demo:R_8')
  await expect(page.locator('aside')).toContainText('1 highlighted id(s) belong to other atlases')

  const box = await canvasBox(page)
  await page.mouse.click(box.x + 6, box.y + box.height - 60)
  await expect.poll(() => new URL(page.url()).searchParams.get('ids')).toBe('other:hippocampus')
})

test('atlas, surface, hemisphere and view controls update the URL and survive a reload', async ({ page }) => {
  await page.goto('/')
  await waitForSurface(page)

  await page.getByRole('button', { name: 'Midthickness' }).click()
  await page.getByRole('button', { name: 'LH' }).click()
  await page.getByRole('button', { name: 'Medial' }).click()
  await expect.poll(() => new URL(page.url()).searchParams.get('surface')).toBe('midthickness')
  const params = new URL(page.url()).searchParams
  expect(params.get('hemi')).toBe('left')
  expect(params.get('view')).toBe('medial')

  await page.getByRole('combobox', { name: 'Atlas' }).selectOption('demo2')
  await expect.poll(() => new URL(page.url()).searchParams.get('atlas')).toBe('demo2')

  await page.reload()
  await expect(page.getByRole('button', { name: 'Midthickness' })).toHaveAttribute('aria-pressed', 'true')
  await expect(page.getByRole('button', { name: 'LH' })).toHaveAttribute('aria-pressed', 'true')
  await expect(page.getByRole('button', { name: 'Medial' })).toHaveAttribute('aria-pressed', 'true')
  await waitForSurface(page)
})

test('search lists regions of the atlas and selects one', async ({ page }) => {
  await page.goto(RIGHT)
  await waitForSurface(page)

  await page.getByPlaceholder('Search regions of this atlas...').fill('parcel 3')
  await page.getByRole('button', { name: /demo:R_3/ }).click()
  await expect(page.getByRole('heading', { name: 'Demo parcel 3 (R)' })).toBeVisible()
  await expect.poll(() => new URL(page.url()).searchParams.get('ids')).toBe('demo:R_3')
})

test('an atlas the folder does not have is reported and the first atlas is shown', async ({ page }) => {
  await page.goto('/?atlas=nope')
  await expect(page.getByRole('status', { name: 'Atlas notice' })).toContainText('nope is not in this data folder')
  await expect(page.getByRole('combobox', { name: 'Atlas' })).toHaveValue('demo')
})

test('a label file one value short is refused with a visible error', async ({ page }) => {
  await page.route('**/data/labels/demo/demo-surf/L.labels.bin', async (route) => {
    const response = await route.fetch()
    const body = await response.body()
    await route.fulfill({ response, body: body.subarray(0, body.length - 4) })
  })
  await page.goto(LEFT)

  await expect(page.getByRole('alert')).toContainText(/L labels: \d+ values but the L surface has \d+ vertices/)
  await expect(page.getByRole('alert')).toContainText('Not drawn')
})

test('the right hemisphere labels served as the left ones are refused', async ({ page }) => {
  await page.route('**/data/labels/demo/demo-surf/L.labels.bin', async (route) => {
    const response = await route.fetch({ url: new URL('/data/labels/demo/demo-surf/R.labels.bin', page.url()).toString() })
    await route.fulfill({ response, body: await response.body() })
  })
  await page.goto(LEFT)

  await expect(page.getByRole('alert')).toContainText('belongs to the R hemisphere')
})

test('switching atlas keeps the other atlas ids and each atlas colors its own regions', async ({ page }) => {
  await page.goto(`${RIGHT}&ids=demo:R_8`)
  await waitForSurface(page)
  await expect(page.getByRole('heading', { name: 'Demo parcel 8 (R)' })).toBeVisible()
  const first = await pixelUpRight(page)

  await page.getByRole('combobox', { name: 'Atlas' }).selectOption('demo2')
  await expect.poll(() => new URL(page.url()).searchParams.get('atlas')).toBe('demo2')
  await expect(page.locator('aside')).toContainText('1 highlighted id(s) belong to other atlases')
  // Click only once the second atlas is drawn: same label array, rotated colors, so the pixel changes.
  await expect.poll(async () => (await pixelUpRight(page)).join()).not.toBe(first.join())
  await clickUpRight(page)
  await expect(page.getByRole('heading', { name: 'Second demo parcel R_8' })).toBeVisible()
  await expect(page.locator('aside code')).toHaveText('demo2:R_8')
  await expect.poll(() => new URL(page.url()).searchParams.get('ids')).toBe('demo:R_8,demo2:R_8')

  await page.getByRole('combobox', { name: 'Atlas' }).selectOption('demo')
  await expect(page.getByRole('heading', { name: 'Demo parcel 8 (R)' })).toBeVisible()
  await expect.poll(async () => (await pixelUpRight(page)).join()).toBe(first.join())
})

test('a medial view with both hemispheres hides the near hemisphere and keeps hemi as chosen', async ({ page }) => {
  await page.goto('/?v=1&atlas=demo&hemi=both&view=medial&surface=inflated')
  await waitForSurface(page)
  // From the right, with the right hemisphere hidden, up-right is the left hemisphere's medial wall: octant 7, label 8.
  await clickUpRight(page)
  await expect(page.getByRole('heading', { name: 'Demo parcel 8 (L)' })).toBeVisible()
  await expect(page.locator('aside code')).toHaveText('demo:L_8')
  // `both` is the default, so it is absent from the URL; the button still says both hemispheres are chosen.
  expect(new URL(page.url()).searchParams.get('hemi')).toBeNull()
  await expect(page.getByRole('button', { name: 'Both' })).toHaveAttribute('aria-pressed', 'true')
})

test('the panel says when the selected region is on a hemisphere that is not drawn', async ({ page }) => {
  await page.goto(`${LEFT}&ids=demo:R_8`)
  await expect(page.getByRole('status', { name: 'Hidden hemisphere' })).toContainText('right hemisphere')
  await page.goto('/?v=1&atlas=demo&hemi=both&view=medial&ids=demo:R_8')
  await expect(page.getByRole('status', { name: 'Hidden hemisphere' })).toContainText('hidden in the medial view')
  await page.goto('/?v=1&atlas=demo&hemi=both&view=lateral&ids=demo:R_8')
  await expect(page.locator('aside code')).toHaveText('demo:R_8')
  await expect(page.getByRole('status', { name: 'Hidden hemisphere' })).toHaveCount(0)
})

test('an incomplete data folder is refused with an alert, not replaced by the no-data page', async ({ page }) => {
  await page.route('**/data/build-manifest.json', async (route) => {
    const response = await route.fetch()
    const manifest = await response.json()
    await route.fulfill({ response, json: { ...manifest, complete: false } })
  })
  await page.goto('/')
  await expect(page.getByRole('alert')).toContainText('incomplete')
  await expect(page.getByRole('alert')).toContainText('cannot be used')
  await expect(page.getByRole('status', { name: 'No data folder' })).toHaveCount(0)
})

test('a catalog without its manifest is a data error, not "no data"', async ({ page }) => {
  await page.route('**/data/build-manifest.json', (route) => route.fulfill({ status: 404, body: 'not found' }))
  await page.goto('/')
  await expect(page.getByRole('alert')).toContainText('build-manifest.json was not found, but catalog.json is served')
  await expect(page.getByRole('status', { name: 'No data folder' })).toHaveCount(0)
})

test('a catalog that disagrees with the label table is refused', async ({ page }) => {
  await page.route('**/data/catalog.json', async (route) => {
    const response = await route.fetch()
    const catalog = await response.json()
    catalog.regions[1].name = 'WRONG NAME from catalog'
    await route.fulfill({ response, json: catalog })
  })
  await page.goto(LEFT)
  await expect(page.getByRole('alert')).toContainText('disagree about')
})

test('a surface the folder lacks is reported as missing, not as corrupt data', async ({ page }) => {
  await page.goto('/?v=1&atlas=demo&surface=veryinflated')
  await expect(page.getByRole('alert')).toContainText('the veryinflated surface of template demo-surf (L) is not in the data folder')
  await expect(page.getByRole('alert')).not.toContainText('rebuild')
})

test('the very inflated button is offered only when the folder has that surface', async ({ page }) => {
  await page.goto(RIGHT)
  await waitForSurface(page)
  await expect(page.getByRole('button', { name: 'Inflated', exact: true })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Very inflated' })).toHaveCount(0)
})

test('the very inflated button selects the surface and writes the URL', async ({ page }) => {
  // The demo folder has no very inflated mesh: serve the inflated files under that name.
  await page.route('**/data/surfaces/demo-surf/*.veryinflated.glb', async (route) => {
    const url = new URL(route.request().url())
    url.pathname = url.pathname.replace('veryinflated', 'inflated')
    const response = await route.fetch({ url: url.toString() })
    await route.fulfill({ response, body: route.request().method() === 'HEAD' ? undefined : await response.body() })
  })
  await page.goto(RIGHT)
  await waitForSurface(page)
  const button = page.getByRole('button', { name: 'Very inflated' })
  await expect(button).toHaveAttribute('aria-pressed', 'false')
  await button.click()
  await expect(button).toHaveAttribute('aria-pressed', 'true')
  await expect.poll(() => new URL(page.url()).searchParams.get('surface')).toBe('veryinflated')
  await expect(page.getByRole('alert')).toHaveCount(0)
  await waitForSurface(page)
})

test('midthickness meshes served for the wrong hemisphere are refused', async ({ page }) => {
  await page.route('**/data/surfaces/demo-surf/L.midthickness.glb', async (route) => {
    const response = await route.fetch({ url: new URL('/data/surfaces/demo-surf/R.midthickness.glb', page.url()).toString() })
    await route.fulfill({ response, body: await response.body() })
  })
  await page.goto('/?v=1&atlas=demo&surface=midthickness')
  await expect(page.getByRole('alert')).toContainText('wrong side')
})

test('a blocked clipboard is reported next to the copy button', async ({ page }) => {
  await page.addInitScript(() => {
    Object.defineProperty(navigator, 'clipboard', { value: { writeText: () => Promise.reject(new Error('blocked')) }, configurable: true })
  })
  await page.goto(`${RIGHT}&ids=demo:R_8`)
  await page.getByRole('button', { name: 'Copy' }).click()
  await expect(page.getByRole('status').filter({ hasText: 'Copying failed' })).toBeVisible()
})

test('in the medial view with both hemispheres the note does not suggest choosing Both', async ({ page }) => {
  await page.goto('/?v=1&atlas=demo&hemi=both&view=medial&ids=demo:R_8')
  const note = page.getByRole('status', { name: 'Hidden hemisphere' })
  await expect(note).toContainText('Choose RH or another view')
  await expect(note).not.toContainText('Choose RH or Both')
})

test('a network failure is reported as such, offers Retry, and the panel does not claim to be loading', async ({ page }) => {
  const labels = '**/data/labels/demo/demo-surf/L.labels.bin'
  await page.route(labels, (route) => route.abort('failed'))
  await page.goto(`${LEFT}&ids=demo:L_2`)

  const alert = page.getByRole('alert')
  await expect(alert).toContainText('network error')
  await expect(alert).not.toContainText('not in the data folder')
  await expect(page.locator('aside')).not.toContainText('Loading region')

  await page.unroute(labels)
  await alert.getByRole('button', { name: 'Retry' }).click()
  await expect(page.getByRole('alert')).toHaveCount(0)
  await expect(page.getByRole('heading', { name: 'Demo parcel 2 (L)' })).toBeVisible()
})

test('a missing file is not retryable and a server error is', async ({ page }) => {
  await page.route('**/data/labels/demo/demo-surf/L.labels.bin', (route) => route.fulfill({ status: 404, body: 'not found' }))
  await page.goto(LEFT)
  await expect(page.getByRole('alert')).toContainText('not in the data folder')
  await expect(page.getByRole('button', { name: 'Retry' })).toHaveCount(0)

  await page.unroute('**/data/labels/demo/demo-surf/L.labels.bin')
  await page.route('**/data/labels/demo/demo-surf/R.labels.bin', (route) => route.fulfill({ status: 500, body: 'oops' }))
  await page.goto(RIGHT)
  await expect(page.getByRole('alert')).toContainText('HTTP 500')
  await expect(page.getByRole('button', { name: 'Retry' })).toBeVisible()
})

test('a link with placeholder ids is not rewritten on load', async ({ page }) => {
  const typed = '/?v=1&atlas=demo&ids=proxy:hippocampus,demo:R_8&view=lateral&hemi=right'
  await page.goto(typed)
  await expect(page.getByRole('status', { name: 'URL notice' })).toContainText('proxy:hippocampus')
  await expect(page.getByRole('heading', { name: 'Demo parcel 8 (R)' })).toBeVisible()
  await waitForSurface(page)
  expect(page.url()).toBe(`http://127.0.0.1:3000${typed}`)
})

test('a link with only placeholder ids loads with nothing selected and drops them at the next change', async ({ page }) => {
  const typed = '/?v=1&atlas=demo&ids=proxy:hippocampus&view=lateral&hemi=right'
  await page.goto(typed)
  await expect(page.getByRole('status', { name: 'URL notice' })).toContainText('removed placeholder region')
  await expect(page.getByRole('alert')).toHaveCount(0)
  await expect(page.locator('aside')).toContainText('Click a region on the surface')
  await waitForSurface(page)
  expect(page.url()).toBe(`http://127.0.0.1:3000${typed}`)

  await clickUpRight(page)
  await expect.poll(() => new URL(page.url()).searchParams.get('ids')).toBe('demo:R_8')
})

test('a newer-version link with placeholder ids is read-only: ignored ids are listed and the URL stays', async ({ page }) => {
  const typed = '/?v=2&atlas=demo&ids=proxy:hippocampus,demo:R_8&hemi=right'
  await page.goto(typed)
  const notice = page.getByRole('status', { name: 'URL notice' })
  await expect(notice).toContainText('newer URL version 2')
  await expect(notice).toContainText('proxy:hippocampus')
  await expect(page.getByRole('heading', { name: 'Demo parcel 8 (R)' })).toBeVisible()
  await page.getByRole('button', { name: 'Top' }).click()
  await expect(page.getByRole('button', { name: 'Top' })).toHaveAttribute('aria-pressed', 'true')
  expect(page.url()).toBe(`http://127.0.0.1:3000${typed}`)
})

/** Which canvas pixels are drawn on: the outline of the brain, whatever its colors are. */
async function outline(page: Page): Promise<Uint8Array> {
  const { width, height, data } = PNG.sync.read(await page.locator('canvas').screenshot())
  const drawn = new Uint8Array(width * height)
  for (let i = 0, p = 0; i < drawn.length; i += 1, p += 4) {
    drawn[i] = Math.abs(data[p] - 0xee) + Math.abs(data[p + 1] - 0xf2) + Math.abs(data[p + 2] - 0xf7) > 40 ? 1 : 0
  }
  return drawn
}

function changed(a: Uint8Array, b: Uint8Array): number {
  let count = 0
  for (let i = 0; i < a.length; i += 1) if (a[i] !== b[i]) count += 1
  return count
}

/** The outline once two looks in a row agree: orbiting eases out over several frames. */
async function settledOutline(page: Page): Promise<Uint8Array> {
  let last = await outline(page)
  await expect
    .poll(
      async () => {
        const next = await outline(page)
        const moved = changed(last, next)
        last = next
        return moved
      },
      { intervals: [300], timeout: 20_000 },
    )
    .toBe(0)
  return last
}

/** Drags from a point given relative to the center of the canvas. */
async function drag(page: Page, fromX: number, fromY: number) {
  test.slow() // software WebGL draws every step of the drag and the easing after it
  const box = await canvasBox(page)
  const x = box.x + box.width / 2 + fromX
  const y = box.y + box.height / 2 + fromY
  await page.mouse.move(x, y)
  await page.mouse.down()
  await page.mouse.move(x + 120, y + 36, { steps: 12 })
  await page.mouse.up()
}

/** Opens the right hemisphere and orbits by dragging on the background left of it. */
async function openAndOrbit(page: Page) {
  await page.goto(RIGHT)
  await waitForSurface(page)
  const preset = await settledOutline(page)
  const box = await canvasBox(page)
  await drag(page, 12 - box.width / 2, 0)
  const orbited = await settledOutline(page)
  const moved = changed(preset, orbited)
  expect(moved).toBeGreaterThan(5000)
  return { preset, orbited, moved }
}

test('the camera stays where the user orbits it, also when a region is selected', async ({ page }) => {
  const { orbited } = await openAndOrbit(page)
  await page.waitForTimeout(1500)
  expect(changed(orbited, await outline(page))).toBeLessThan(50)

  await clickUpRight(page)
  await expect(page.locator('aside code')).toHaveText(/^demo:R_/)
  expect(changed(orbited, await settledOutline(page))).toBeLessThan(1000)
})

test('switching atlas keeps the orbited camera', async ({ page }) => {
  const { orbited, moved } = await openAndOrbit(page)
  const before = (await pixelUpRight(page)).join()
  await page.getByRole('combobox', { name: 'Atlas' }).selectOption('demo2')
  await expect(page.getByRole('status', { name: 'Loading' })).toHaveCount(0)
  await waitForSurface(page)
  await expect.poll(async () => (await pixelUpRight(page)).join()).not.toBe(before)
  // Some pale pixels change with the colors, so compare with how far the orbit moved the outline.
  expect(changed(orbited, await settledOutline(page))).toBeLessThan(moved / 4)
})

test('switching surface frames the new surface', async ({ page }) => {
  await page.goto(RIGHT.replace('inflated', 'midthickness'))
  await waitForSurface(page)
  const framed = await settledOutline(page)

  await openAndOrbit(page)
  await page.getByRole('button', { name: 'Midthickness' }).click()
  await expect.poll(async () => changed(framed, await outline(page))).toBeLessThan(1000)
})

test('the active view button returns to its view after orbiting', async ({ page }) => {
  const { preset } = await openAndOrbit(page)
  await page.getByRole('button', { name: 'Lateral' }).click()
  await expect.poll(async () => changed(preset, await outline(page))).toBeLessThan(1000)
})

test('a view chosen while the brain is still turning is reached exactly', async ({ page }) => {
  const { preset } = await openAndOrbit(page)
  await drag(page, -60, 0)
  await page.getByRole('button', { name: 'Lateral' }).click()
  expect(changed(preset, await settledOutline(page))).toBeLessThan(1000)
})

test('dragging across the brain turns it without changing the selection', async ({ page }) => {
  await page.goto(`${RIGHT}&ids=demo:R_8`)
  await waitForSurface(page)
  const preset = await settledOutline(page)
  await drag(page, -60, 0)
  expect(changed(preset, await settledOutline(page))).toBeGreaterThan(5000)
  await expect(page.locator('aside code')).toHaveText('demo:R_8')
  expect(new URL(page.url()).searchParams.get('ids')).toBe('demo:R_8')

  await clickUpRight(page)
  await expect(page.locator('aside code')).not.toHaveText('demo:R_8')
})
