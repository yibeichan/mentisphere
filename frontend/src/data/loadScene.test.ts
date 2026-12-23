// SPDX-License-Identifier: Apache-2.0
import { afterEach, describe, expect, it, vi } from 'vitest'
import { loadScene, loadVolumeScene, disposeScene, MESH_CONCURRENCY, loadIndex, DataUnavailable, fetchJson, surfaceAvailable, resetSurfaceProbes } from './loadScene'
import { DataError, type Catalog, type CatalogAtlas } from './surfaceData'

/** A one-quad surface (4 vertices, 2 triangles) as binary glTF, vertex i at x = x0 + i. */
function glb(x0: number, nIndices = 6, lastIndex = 3): ArrayBuffer {
  const positions = new Float32Array(12)
  for (let i = 0; i < 4; i++) positions.set([x0 + i, i % 2, 0], i * 3)
  const indices = new Uint32Array([0, 1, 2, 2, 1, lastIndex].slice(0, nIndices))
  const bin = new Uint8Array(indices.byteLength + positions.byteLength)
  bin.set(new Uint8Array(indices.buffer), 0)
  bin.set(new Uint8Array(positions.buffer), indices.byteLength)
  const json = {
    asset: { version: '2.0' },
    scene: 0,
    scenes: [{ nodes: [0] }],
    nodes: [{ mesh: 0 }],
    meshes: [{ primitives: [{ attributes: { POSITION: 1 }, indices: 0, mode: 4 }] }],
    accessors: [
      { bufferView: 0, componentType: 5125, count: nIndices, type: 'SCALAR' },
      { bufferView: 1, componentType: 5126, count: 4, type: 'VEC3', min: [x0, 0, 0], max: [x0 + 3, 1, 0] },
    ],
    bufferViews: [
      { buffer: 0, byteOffset: 0, byteLength: indices.byteLength },
      { buffer: 0, byteOffset: indices.byteLength, byteLength: positions.byteLength },
    ],
    buffers: [{ byteLength: bin.byteLength }],
  }
  const jsonBytes = new TextEncoder().encode(JSON.stringify(json))
  const jsonPadded = new Uint8Array(Math.ceil(jsonBytes.length / 4) * 4).fill(0x20)
  jsonPadded.set(jsonBytes)
  const total = 12 + 8 + jsonPadded.length + 8 + bin.length
  const out = new ArrayBuffer(total)
  const view = new DataView(out)
  view.setUint32(0, 0x46546c67, true)
  view.setUint32(4, 2, true)
  view.setUint32(8, total, true)
  view.setUint32(12, jsonPadded.length, true)
  view.setUint32(16, 0x4e4f534a, true)
  new Uint8Array(out, 20, jsonPadded.length).set(jsonPadded)
  const binStart = 20 + jsonPadded.length
  view.setUint32(binStart, bin.length, true)
  view.setUint32(binStart + 4, 0x004e4942, true)
  new Uint8Array(out, binStart + 8, bin.length).set(bin)
  return out
}

function int32le(values: number[]): ArrayBuffer {
  const buffer = new ArrayBuffer(values.length * 4)
  const view = new DataView(buffer)
  values.forEach((value, i) => view.setInt32(i * 4, value, true))
  return buffer
}

const atlas: CatalogAtlas = { key: 'demo', name: 'Demo', kind: 'surface', template: 'demo-surf', space: 'demo', citation: null, license: null }
const table = [
  { index: 1, label: 'L_1', id: 'demo:L_1', name: 'L1', hemisphere: 'L', color: '#e6194b' },
  { index: 2, label: 'L_2', id: 'demo:L_2', name: 'L2', hemisphere: 'L', color: '#3cb44b' },
  { index: 9, label: 'R_1', id: 'demo:R_1', name: 'R1', hemisphere: 'R', color: '#4363d8' },
]

const catalog: Catalog = {
  atlases: [atlas],
  regions: table.map((row) => ({ id: row.id, atlas: 'demo', label: row.label, index: row.index, name: row.name, hemisphere: row.hemisphere as 'L' | 'R' })),
}

type Files = Record<string, ArrayBuffer | object>

function serve(files: Files): void {
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string) => {
      const key = String(url).replace(/^\/data\//, '')
      const body = files[key]
      if (body === undefined) return new Response('not found', { status: 404 })
      if (body instanceof ArrayBuffer) return new Response(body, { status: 200 })
      return new Response(JSON.stringify(body), { status: 200 })
    }),
  )
}

const good = (): Files => ({
  'labels/demo/table.json': table,
  'surfaces/demo-surf/L.inflated.glb': glb(-10),
  'surfaces/demo-surf/R.inflated.glb': glb(10),
  'labels/demo/demo-surf/L.labels.bin': int32le([1, 2, 1, 0]),
  'labels/demo/demo-surf/R.labels.bin': int32le([9, 9, 0, 9]),
})

afterEach(() => vi.unstubAllGlobals())

describe('loadScene', () => {
  it('pairs each hemisphere with its own mesh and labels', async () => {
    serve(good())
    const scene = await loadScene(atlas, 'inflated', catalog)
    const left = scene.hemis.L
    const right = scene.hemis.R
    expect(left.hemi).toBe('L')
    expect(right.hemi).toBe('R')
    // Left mesh sits at x = -10..-7, right mesh at x = 10..13.
    expect(left.geometry.getAttribute('position').getX(0)).toBe(-10)
    expect(right.geometry.getAttribute('position').getX(0)).toBe(10)
    expect(Array.from(left.labels)).toEqual([1, 2, 1, 0])
    expect(Array.from(right.labels)).toEqual([9, 9, 0, 9])
    expect(left.colorAttribute.count).toBe(4)
    // Border vertices are computed from the triangles (0,1,2) and (2,1,3): the larger label marks an edge between parcels, a parcel marks an edge to unlabeled, and an unlabeled vertex is never marked.
    expect(Array.from(left.border)).toEqual([0, 1, 1, 0])
    expect(Array.from(right.border)).toEqual([1, 1, 0, 1])
  })

  it('refuses when the right labels file is the left one (wrong hemisphere)', async () => {
    const files = good()
    files['labels/demo/demo-surf/R.labels.bin'] = int32le([1, 2, 1, 0])
    serve(files)
    await expect(loadScene(atlas, 'inflated', catalog)).rejects.toThrow(/R labels: label 1 \(demo:L_1\) belongs to the L hemisphere/)
  })

  it('refuses a label file with one value too many or too few (off by one)', async () => {
    for (const labels of [[1, 2, 1, 0, 1], [1, 2, 1]]) {
      const files = good()
      files['labels/demo/demo-surf/L.labels.bin'] = int32le(labels)
      serve(files)
      await expect(loadScene(atlas, 'inflated', catalog)).rejects.toThrow(/L labels: \d values but the L surface has 4 vertices/)
    }
  })

  it('reports a listed but missing file as a data error, not as no data', async () => {
    const files = good()
    delete files['surfaces/demo-surf/R.inflated.glb']
    serve(files)
    const error = await loadScene(atlas, 'inflated', catalog).catch((e: unknown) => e)
    expect(error).toBeInstanceOf(DataError)
    expect((error as Error).message).toMatch(/inflated surface of template demo-surf \(R\) is not in the data folder/)
  })

  it('refuses a file that is not a GLB', async () => {
    const files = good()
    files['surfaces/demo-surf/L.inflated.glb'] = new Uint8Array([1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20]).buffer
    serve(files)
    await expect(loadScene(atlas, 'inflated', catalog)).rejects.toThrow(/not a readable GLB/)
  })
})

describe('loadScene checks', () => {
  it('refuses a catalog that disagrees with the label table', async () => {
    serve(good())
    const wrong: Catalog = { ...catalog, regions: catalog.regions.map((r, i) => (i === 1 ? { ...r, name: 'WRONG NAME' } : r)) }
    await expect(loadScene(atlas, 'inflated', wrong)).rejects.toThrow(/disagree about demo:L_2/)
  })

  it('refuses midthickness meshes that are swapped between hemispheres', async () => {
    const files = good()
    files['surfaces/demo-surf/L.midthickness.glb'] = glb(10)
    files['surfaces/demo-surf/R.midthickness.glb'] = glb(-10)
    serve(files)
    await expect(loadScene(atlas, 'midthickness', catalog)).rejects.toThrow(/wrong side/)
  })

  it('accepts midthickness meshes on the right sides, and does not check inflated ones', async () => {
    const files = good()
    files['surfaces/demo-surf/L.midthickness.glb'] = glb(-10)
    files['surfaces/demo-surf/R.midthickness.glb'] = glb(10)
    serve(files)
    await expect(loadScene(atlas, 'midthickness', catalog)).resolves.toBeDefined()
    const swapped = good()
    swapped['surfaces/demo-surf/L.inflated.glb'] = glb(10)
    serve(swapped)
    await expect(loadScene(atlas, 'inflated', catalog)).resolves.toBeDefined()
  })

  it('says a surface the folder lacks is missing, without calling the data corrupt', async () => {
    serve(good())
    const error = await loadScene(atlas, 'veryinflated', catalog).catch((e: unknown) => e)
    expect((error as Error).message).toBe('the veryinflated surface of template demo-surf (L) is not in the data folder')
  })
})

describe('fetch failures while loading a scene', () => {
  it('reports a network failure as retryable and not as a missing file', async () => {
    const files = good()
    vi.stubGlobal(
      'fetch',
      vi.fn(async (url: string) => {
        if (String(url).endsWith('R.labels.bin')) throw new TypeError('offline')
        const body = files[String(url).replace(/^\/data\//, '')]
        return body instanceof ArrayBuffer ? new Response(body) : new Response(JSON.stringify(body))
      }),
    )
    const error = (await loadScene(atlas, 'inflated', catalog).catch((e: unknown) => e)) as DataError
    expect(error).toBeInstanceOf(DataError)
    expect(error.retryable).toBe(true)
    expect(error.message).toMatch(/network error/)
    expect(error.message).not.toMatch(/not in the data folder/)
  })

  it('reports an HTTP error as retryable and a 404 as a missing file that is not', async () => {
    const files = good()
    vi.stubGlobal(
      'fetch',
      vi.fn(async (url: string) => {
        if (String(url).endsWith('L.labels.bin')) return new Response('oops', { status: 503 })
        const body = files[String(url).replace(/^\/data\//, '')]
        return body instanceof ArrayBuffer ? new Response(body) : new Response(JSON.stringify(body))
      }),
    )
    const http = (await loadScene(atlas, 'inflated', catalog).catch((e: unknown) => e)) as DataError
    expect(http.retryable).toBe(true)
    expect(http.message).toMatch(/HTTP 503/)
    delete files['labels/demo/demo-surf/L.labels.bin']
    serve(files)
    const missing = (await loadScene(atlas, 'inflated', catalog).catch((e: unknown) => e)) as DataError
    expect(missing.retryable).toBe(false)
    expect(missing.message).toMatch(/not in the data folder/)
  })
})

describe('loadIndex', () => {
  const manifest = { layout_version: 0, demo: true, complete: true }
  const catalogJson = { layout_version: 0, atlases: [{ key: 'demo', name: 'D', kind: 'surface', template: 'demo-surf' }], regions: [] }

  it('reads a complete folder', async () => {
    serve({ 'build-manifest.json': manifest, 'catalog.json': catalogJson })
    await expect(loadIndex()).resolves.toMatchObject({ manifest: { demo: true } })
  })

  it('treats nothing served (both files missing) as unavailable', async () => {
    serve({})
    await expect(loadIndex()).rejects.toBeInstanceOf(DataUnavailable)
  })

  it('treats one file served and the other missing as a data error', async () => {
    serve({ 'catalog.json': catalogJson })
    await expect(loadIndex()).rejects.toThrow(/build-manifest.json was not found, but catalog.json is served/)
    serve({ 'build-manifest.json': manifest })
    await expect(loadIndex()).rejects.toBeInstanceOf(DataError)
  })

  it('treats an incomplete or unsupported folder as a data error', async () => {
    serve({ 'build-manifest.json': { ...manifest, complete: false }, 'catalog.json': catalogJson })
    await expect(loadIndex()).rejects.toThrow(/incomplete/)
    serve({ 'build-manifest.json': { ...manifest, layout_version: 5 }, 'catalog.json': catalogJson })
    await expect(loadIndex()).rejects.toThrow(/layout_version/)
  })

  it('treats a catalog without a surface atlas as a data error', async () => {
    serve({ 'build-manifest.json': manifest, 'catalog.json': { ...catalogJson, atlases: [] } })
    await expect(loadIndex()).rejects.toThrow(/no surface atlas/)
  })
})

describe('fetchJson', () => {
  it('treats an HTML page served in place of the file as no data', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response('<!doctype html><html></html>', { status: 200 })))
    await expect(fetchJson('catalog.json')).rejects.toBeInstanceOf(DataUnavailable)
  })

  it('treats corrupt JSON as a data error, not as no data', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response('{"layout_version": 0,', { status: 200 })))
    await expect(fetchJson('catalog.json')).rejects.toBeInstanceOf(DataError)
  })

  it('treats a network failure and a 404 as no data', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => Promise.reject(new TypeError('network'))))
    await expect(fetchJson('catalog.json')).rejects.toBeInstanceOf(DataUnavailable)
    serve({})
    await expect(fetchJson('catalog.json')).rejects.toBeInstanceOf(DataUnavailable)
  })
})

describe('surfaceAvailable', () => {
  afterEach(() => resetSurfaceProbes())

  /** Answers HEAD requests for the listed paths with 200 and every other path with the given status and type. */
  function serveHead(present: string[], fallback: { status: number; type: string } = { status: 404, type: 'text/plain' }) {
    const calls: Array<{ url: string; method: string | undefined }> = []
    vi.stubGlobal(
      'fetch',
      vi.fn(async (url: string, init?: RequestInit) => {
        calls.push({ url: String(url), method: init?.method })
        if (present.includes(String(url))) return new Response(null, { status: 200, headers: { 'Content-Type': 'model/gltf-binary' } })
        return new Response(null, { status: fallback.status, headers: { 'Content-Type': fallback.type } })
      }),
    )
    return calls
  }

  const both = ['/data/surfaces/demo-surf/L.veryinflated.glb', '/data/surfaces/demo-surf/R.veryinflated.glb']

  it('is true when both hemispheres of the surface are served, asking with HEAD', async () => {
    const calls = serveHead(both)
    await expect(surfaceAvailable('demo-surf', 'veryinflated')).resolves.toBe(true)
    expect(calls.map((c) => c.method)).toEqual(['HEAD', 'HEAD'])
  })

  it('is false when one hemisphere is missing', async () => {
    serveHead([both[0]])
    await expect(surfaceAvailable('demo-surf', 'veryinflated')).resolves.toBe(false)
  })

  it('is false when the server answers with an HTML page', async () => {
    serveHead([], { status: 200, type: 'text/html; charset=utf-8' })
    await expect(surfaceAvailable('demo-surf', 'veryinflated')).resolves.toBe(false)
  })

  it('keeps an answer per template and surface, and asks again after a network failure', async () => {
    const calls = serveHead(both)
    await surfaceAvailable('demo-surf', 'veryinflated')
    await surfaceAvailable('demo-surf', 'veryinflated')
    expect(calls).toHaveLength(2)
    resetSurfaceProbes()
    vi.stubGlobal('fetch', vi.fn(async () => Promise.reject(new TypeError('offline'))))
    await expect(surfaceAvailable('demo-surf', 'veryinflated')).resolves.toBe(false)
    serveHead(both)
    await expect(surfaceAvailable('demo-surf', 'veryinflated')).resolves.toBe(true)
  })
})

describe('surfaceAvailable with a transient server error', () => {
  afterEach(() => resetSurfaceProbes())

  it('does not keep a 5xx answer, and keeps a 404 and 410', async () => {
    let status = 503
    const fetchMock = vi.fn(async () => new Response(null, { status, headers: { 'Content-Type': 'text/plain' } }))
    vi.stubGlobal('fetch', fetchMock)
    await expect(surfaceAvailable('demo-surf', 'veryinflated')).resolves.toBe(false)
    status = 200
    await expect(surfaceAvailable('demo-surf', 'veryinflated')).resolves.toBe(true)

    resetSurfaceProbes()
    for (const missing of [404, 410]) {
      status = missing
      fetchMock.mockClear()
      await expect(surfaceAvailable('demo-surf', 'veryinflated')).resolves.toBe(false)
      status = 200
      await expect(surfaceAvailable('demo-surf', 'veryinflated')).resolves.toBe(false)
      expect(fetchMock).toHaveBeenCalledTimes(2)
      resetSurfaceProbes()
    }
  })

  it('does not keep a 5xx error page served as HTML', async () => {
    let status = 502
    vi.stubGlobal('fetch', vi.fn(async () => new Response(null, { status, headers: { 'Content-Type': 'text/html' } })))
    await expect(surfaceAvailable('demo-surf', 'veryinflated')).resolves.toBe(false)
    status = 200
    vi.stubGlobal('fetch', vi.fn(async () => new Response(null, { status, headers: { 'Content-Type': 'model/gltf-binary' } })))
    await expect(surfaceAvailable('demo-surf', 'veryinflated')).resolves.toBe(true)
  })
})

describe('loadVolumeScene', () => {
  const volume: CatalogAtlas = { key: 'vol', name: 'Vol', kind: 'volume', template: null, space: 'demo', citation: null, license: null }
  const rows = [
    { index: 1, label: 'a', id: 'vol:a', name: 'A', hemisphere: 'L', color: '#e6194b' },
    { index: 2, label: 'b', id: 'vol:b', name: 'B', hemisphere: 'R', color: '#3cb44b' },
    { index: 3, label: 'c', id: 'vol:c', name: 'C', hemisphere: null, color: '#4363d8' },
  ] as const
  const withRows = (list: ReadonlyArray<{ index: number; label: string; id: string; name: string; hemisphere: 'L' | 'R' | null }>): Catalog => ({
    atlases: [atlas, volume],
    regions: list.map((row) => ({ id: row.id, atlas: 'vol', label: row.label, index: row.index, name: row.name, hemisphere: row.hemisphere })),
  })
  const files = (): Files => ({
    'labels/vol/table.json': rows,
    'subcortex/vol/a.glb': glb(-10),
    'subcortex/vol/b.glb': glb(10),
    'subcortex/vol/c.glb': glb(-1.5),
    'surfaces/demo-surf/L.midthickness.glb': glb(-40),
    'surfaces/demo-surf/R.midthickness.glb': glb(40),
  })

  it('pairs each region with its own mesh and adds the midthickness shell of the same space', async () => {
    serve(files())
    const scene = await loadVolumeScene(volume, withRows(rows))
    expect(scene.regions.map((r) => [r.row.id, r.geometry.getAttribute('position').getX(0)])).toEqual([
      ['vol:a', -10],
      ['vol:b', 10],
      ['vol:c', -1.5],
    ])
    expect(scene.shell?.L.geometry.getAttribute('position').getX(0)).toBe(-40)
    expect(scene.shell?.R.geometry.getAttribute('position').getX(0)).toBe(40)
  })

  it('draws without a shell when no surface atlas shares the space', async () => {
    serve(files())
    await expect(loadVolumeScene({ ...volume, space: 'elsewhere' }, withRows(rows))).resolves.toMatchObject({ shell: null })
  })

  it('refuses a mesh on the wrong side for its hemisphere', async () => {
    for (const [label, x0, message] of [['a', 10, /the L region vol:a has mean x 11.5, on the wrong side/], ['b', -10, /the R region vol:b .* wrong side/]] as const) {
      serve({ ...files(), [`subcortex/vol/${label}.glb`]: glb(x0) })
      await expect(loadVolumeScene(volume, withRows(rows))).rejects.toThrow(message)
    }
  })

  it('refuses a missing, unreadable or empty mesh, naming it', async () => {
    const missing = files()
    delete missing['subcortex/vol/b.glb']
    serve(missing)
    await expect(loadVolumeScene(volume, withRows(rows))).rejects.toThrow('the mesh of region vol:b is not in the data folder')
    serve({ ...files(), 'subcortex/vol/b.glb': new Uint8Array(24).buffer })
    await expect(loadVolumeScene(volume, withRows(rows))).rejects.toThrow(/subcortex\/vol\/b.glb is not a readable GLB/)
    serve({ ...files(), 'subcortex/vol/c.glb': glb(0, 0) })
    await expect(loadVolumeScene(volume, withRows(rows))).rejects.toThrow(/subcortex\/vol\/c.glb/)
    serve({ ...files(), 'subcortex/vol/c.glb': glb(Number.NaN) })
    await expect(loadVolumeScene(volume, withRows(rows))).rejects.toThrow(/c.glb has a vertex that is not a finite number/)
    serve({ ...files(), 'subcortex/vol/c.glb': glb(0, 6, 9) })
    await expect(loadVolumeScene(volume, withRows(rows))).rejects.toThrow(/c.glb has a triangle pointing outside its vertices/)
  })

  it('refuses a table that disagrees with the catalog, and an atlas without regions', async () => {
    serve(files())
    await expect(loadVolumeScene(volume, withRows(rows.map((r) => (r.label === 'a' ? { ...r, name: 'WRONG' } : r))))).rejects.toThrow(
      /disagree about vol:a/,
    )
    serve({ 'labels/vol/table.json': [] })
    await expect(loadVolumeScene(volume, withRows([]))).rejects.toThrow(/has no regions/)
  })

  it('refuses swapped or missing shell meshes', async () => {
    serve({ ...files(), 'surfaces/demo-surf/L.midthickness.glb': glb(40) })
    await expect(loadVolumeScene(volume, withRows(rows))).rejects.toThrow(/wrong side/)
    const missing = files()
    delete missing['surfaces/demo-surf/R.midthickness.glb']
    serve(missing)
    await expect(loadVolumeScene(volume, withRows(rows))).rejects.toThrow(/midthickness surface of template demo-surf \(R\) is not in/)
  })

  it('fetches only a few meshes at a time and disposes every geometry', async () => {
    const many = Array.from({ length: 20 }, (_, i) => ({ index: i + 1, label: `r${i}`, id: `vol:r${i}`, name: `R${i}`, hemisphere: null, color: '#000000' }))
    let inFlight = 0
    let most = 0
    vi.stubGlobal(
      'fetch',
      vi.fn(async (url: string) => {
        if (String(url).endsWith('table.json')) return new Response(JSON.stringify(many))
        inFlight += 1
        most = Math.max(most, inFlight)
        await new Promise((resolve) => setTimeout(resolve, 2))
        inFlight -= 1
        return new Response(glb(0))
      }),
    )
    const scene = await loadVolumeScene({ ...volume, space: 'elsewhere' }, withRows(many))
    expect(most).toBe(MESH_CONCURRENCY)
    expect(scene.regions.map((r) => r.row.label)).toEqual(many.map((r) => r.label))
    let freed = 0
    for (const region of scene.regions) region.geometry.addEventListener('dispose', () => (freed += 1))
    disposeScene(scene)
    expect(freed).toBe(20)
  })

  it('disposes the shell with the region meshes', async () => {
    serve(files())
    const scene = await loadVolumeScene(volume, withRows(rows))
    let freed = 0
    const parts = [...scene.regions, scene.shell!.L, scene.shell!.R]
    for (const part of parts) part.geometry.addEventListener('dispose', () => (freed += 1))
    disposeScene(scene)
    expect(freed).toBe(5)
  })

  const many = Array.from({ length: 20 }, (_, i) => ({ index: i + 1, label: `r${i}`, id: `vol:r${i}`, name: `R${i}`, hemisphere: null, color: '#000000' }))

  /** Serves the twenty-region table and answers each mesh request with `mesh`, which gets the request's number. */
  function serveMany(mesh: (request: number) => Response): { requests: () => number } {
    let requests = 0
    vi.stubGlobal(
      'fetch',
      vi.fn(async (url: string) => {
        if (String(url).endsWith('table.json')) return new Response(JSON.stringify(many))
        const request = requests++
        await new Promise((resolve) => setTimeout(resolve, 2))
        return mesh(request)
      }),
    )
    return { requests: () => requests }
  }

  const settle = () => new Promise((resolve) => setTimeout(resolve, 40))

  it('starts no further mesh request after one fails', async () => {
    const served = serveMany((request) => (request === 0 ? new Response('not found', { status: 404 }) : new Response(glb(0))))
    await expect(loadVolumeScene({ ...volume, space: 'elsewhere' }, withRows(many))).rejects.toThrow(/vol:r0 is not in the data folder/)
    await settle()
    expect(served.requests()).toBe(MESH_CONCURRENCY)
  })

  it('starts no further mesh request once the load is abandoned, and does not return a partial scene', async () => {
    const controller = new AbortController()
    const served = serveMany(() => {
      controller.abort()
      return new Response(glb(0))
    })
    await expect(loadVolumeScene({ ...volume, space: 'elsewhere' }, withRows(many), controller.signal)).rejects.toThrow(/abandoned/)
    await settle()
    expect(served.requests()).toBe(MESH_CONCURRENCY)
  })

  // Two left regions; a mesh from `glb(x0)` has its mean at (x0 + 1.5, 0.5, 0).
  const pair = [
    { index: 1, label: 'a', id: 'vol:a', name: 'A', hemisphere: 'L', color: '#e6194b' },
    { index: 2, label: 'b', id: 'vol:b', name: 'B', hemisphere: 'L', color: '#3cb44b' },
  ] as const
  const placed = (...centroids: Array<[number, number, number] | undefined>): Catalog => ({
    ...withRows(pair),
    regions: withRows(pair).regions.map((region, i) => ({ ...region, centroid: centroids[i] })),
  })
  const pairFiles = (a: number, b: number): Files => ({ 'labels/vol/table.json': pair, 'subcortex/vol/a.glb': glb(a), 'subcortex/vol/b.glb': glb(b) })
  const unshelled = { ...volume, space: 'elsewhere' }

  it('refuses two mesh files swapped within one hemisphere, by the catalog centroids', async () => {
    const catalog = placed([-28.5, 0.5, 0], [-8.5, 0.5, 0])
    serve(pairFiles(-30, -10))
    await expect(loadVolumeScene(unshelled, catalog)).resolves.toBeDefined()
    serve(pairFiles(-10, -30))
    await expect(loadVolumeScene(unshelled, catalog)).rejects.toThrow(
      /the mesh of region vol:(a lies where the catalog puts vol:b|b lies where the catalog puts vol:a)/,
    )
  })

  it('does not check the place of a region the catalog gives no centroid', async () => {
    serve(pairFiles(-10, -30))
    await expect(loadVolumeScene(unshelled, placed(undefined, undefined))).resolves.toBeDefined()
    await expect(loadVolumeScene(unshelled, placed([-28.5, 0.5, 0], undefined))).resolves.toBeDefined()
  })
})
