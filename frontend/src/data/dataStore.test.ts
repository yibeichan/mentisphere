// SPDX-License-Identifier: Apache-2.0
import { beforeEach, describe, expect, it, vi } from 'vitest'
import type { SurfaceScene } from './loadScene'
import type { Catalog, CatalogAtlas } from './surfaceData'

const loads: Array<{ key: string; signal?: AbortSignal; resolve: (scene: SurfaceScene) => void; reject: (error: Error) => void }> = []
const disposed: string[] = []

vi.mock('./loadScene', () => ({
  DataUnavailable: class extends Error {},
  loadIndex: vi.fn(),
  loadScene: vi.fn(
    (atlas: CatalogAtlas, surface: string) =>
      new Promise<SurfaceScene>((resolve, reject) => loads.push({ key: `${atlas.key}|${surface}`, resolve, reject })),
  ),
  loadVolumeScene: vi.fn(
    (atlas: CatalogAtlas, _catalog: unknown, signal: AbortSignal) =>
      new Promise<SurfaceScene>((resolve, reject) => loads.push({ key: atlas.key, signal, resolve, reject })),
  ),
  disposeScene: vi.fn((scene: SurfaceScene) => disposed.push((scene as unknown as { tag: string }).tag)),
}))

const { useDataStore } = await import('./dataStore')
const { DataError } = await import('./surfaceData')

const atlas = (key: string): CatalogAtlas => ({ key, name: key, kind: 'surface', template: 't', space: 's', citation: null, license: null })
const scene = (tag: string) => ({ tag }) as unknown as SurfaceScene
const catalog: Catalog = { atlases: [], regions: [] }

beforeEach(() => {
  loads.length = 0
  disposed.length = 0
  useDataStore.setState({ index: { status: 'ready', manifest: { demo: true, complete: true }, catalog }, scene: { status: 'idle' } })
})

describe('data store scene loading', () => {
  it('ignores a response that arrives after a newer request and disposes what it built', async () => {
    const a = useDataStore.getState().loadScene(atlas('a'), 'inflated')
    const b = useDataStore.getState().loadScene(atlas('b'), 'inflated')
    loads[1].resolve(scene('B'))
    await b
    loads[0].resolve(scene('A-late'))
    await a
    const state = useDataStore.getState().scene
    expect(state).toMatchObject({ status: 'ready', key: 'b|inflated' })
    expect(disposed).toEqual(['A-late'])
  })

  it('ignores a stale failure', async () => {
    const a = useDataStore.getState().loadScene(atlas('a'), 'inflated')
    const b = useDataStore.getState().loadScene(atlas('b'), 'inflated')
    loads[1].resolve(scene('B'))
    await b
    loads[0].reject(new Error('boom'))
    await a
    expect(useDataStore.getState().scene).toMatchObject({ status: 'ready', key: 'b|inflated' })
  })

  it('does not start a second load for the key already loading', async () => {
    void useDataStore.getState().loadScene(atlas('a'), 'inflated')
    void useDataStore.getState().loadScene(atlas('a'), 'inflated')
    expect(loads).toHaveLength(1)
  })

  it('ignores the late failure of an older load of the same atlas after A, B, A', async () => {
    const a1 = useDataStore.getState().loadScene(atlas('a'), 'inflated')
    void useDataStore.getState().loadScene(atlas('b'), 'inflated')
    const a2 = useDataStore.getState().loadScene(atlas('a'), 'inflated')
    loads[2].resolve(scene('A2'))
    await a2
    loads[0].reject(new DataError('could not load /data/x (HTTP 500)', true))
    await a1
    expect(useDataStore.getState().scene).toMatchObject({ status: 'ready', key: 'a|inflated' })
    expect(disposed).toEqual([])
  })

  it('tells a volume load that is left to stop', async () => {
    const volume: CatalogAtlas = { ...atlas('v'), kind: 'volume', template: null }
    void useDataStore.getState().loadScene(volume, 'inflated')
    expect(loads[0].signal?.aborted).toBe(false)
    void useDataStore.getState().loadScene(atlas('a'), 'inflated')
    expect(loads[0].signal?.aborted).toBe(true)
  })

  it('keeps one scene for a volume atlas whatever the surface, and replaces it like any other', async () => {
    const volume: CatalogAtlas = { ...atlas('v'), kind: 'volume', template: null }
    const first = useDataStore.getState().loadScene(volume, 'inflated')
    loads[0].resolve(scene('V'))
    await first
    await useDataStore.getState().loadScene(volume, 'midthickness')
    expect(loads).toHaveLength(1)
    expect(useDataStore.getState().scene).toMatchObject({ status: 'ready', key: 'v|volume' })
    void useDataStore.getState().loadScene(atlas('a'), 'inflated')
    expect(disposed).toEqual(['V'])
  })

  it('disposes the ready scene when another is requested', async () => {
    const a = useDataStore.getState().loadScene(atlas('a'), 'inflated')
    loads[0].resolve(scene('A'))
    await a
    void useDataStore.getState().loadScene(atlas('b'), 'inflated')
    expect(disposed).toEqual(['A'])
  })

  it('disposes the first of two loads of the same atlas after A, B, A', async () => {
    const a1 = useDataStore.getState().loadScene(atlas('a'), 'inflated')
    const b = useDataStore.getState().loadScene(atlas('b'), 'inflated')
    const a2 = useDataStore.getState().loadScene(atlas('a'), 'inflated')
    loads[0].resolve(scene('A1'))
    await a1
    loads[2].resolve(scene('A2'))
    await a2
    loads[1].resolve(scene('B'))
    await b
    const state = useDataStore.getState().scene
    expect(state).toMatchObject({ status: 'ready', key: 'a|inflated' })
    expect((state as unknown as { scene: { tag: string } }).scene.tag).toBe('A2')
    expect(disposed.sort()).toEqual(['A1', 'B'])
  })

  it('marks a retryable failure and loads again on retry', async () => {
    const first = useDataStore.getState().loadScene(atlas('a'), 'inflated')
    loads[0].reject(new DataError('could not load /data/x (network error)', true))
    await first
    expect(useDataStore.getState().scene).toMatchObject({ status: 'error', retryable: true })

    const retry = useDataStore.getState().retryScene(atlas('a'), 'inflated')
    expect(loads).toHaveLength(2)
    loads[1].resolve(scene('A'))
    await retry
    expect(useDataStore.getState().scene).toMatchObject({ status: 'ready', key: 'a|inflated' })
  })

  it('does not mark a data error as retryable', async () => {
    const first = useDataStore.getState().loadScene(atlas('a'), 'inflated')
    loads[0].reject(new DataError('the labels are wrong'))
    await first
    expect(useDataStore.getState().scene).toMatchObject({ status: 'error', retryable: false })
  })
})
