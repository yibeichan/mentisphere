// SPDX-License-Identifier: Apache-2.0
import { create } from 'zustand'
import type { Surface } from '@/state/viewUrl'
import { DataError, type BuildManifest, type Catalog, type CatalogAtlas } from './surfaceData'
import { DataUnavailable, disposeScene, loadIndex, loadScene, loadVolumeScene, type Scene } from './loadScene'

/**
 * `unavailable`: nothing is served at /data/ (the no-data page is shown); `network` is true when the
 * requests failed instead of being answered with 404 or an HTML page.
 * `error`: a data folder is served but cannot be used (nothing is drawn, the message is shown).
 */
export type IndexState =
  | { status: 'loading' }
  | { status: 'unavailable'; reason: string; network: boolean }
  | { status: 'error'; message: string }
  | { status: 'ready'; manifest: BuildManifest; catalog: Catalog }

export type SceneState =
  | { status: 'idle' }
  | { status: 'loading'; key: string }
  | { status: 'ready'; key: string; scene: Scene }
  | { status: 'error'; key: string; message: string; retryable: boolean }

interface DataStore {
  index: IndexState
  scene: SceneState
  loadIndex: () => Promise<void>
  loadScene: (atlas: CatalogAtlas, surface: Surface) => Promise<void>
  /** Loads a scene that failed again (after a network or server error). */
  retryScene: (atlas: CatalogAtlas, surface: Surface) => Promise<void>
}

/** A volume atlas has one scene whatever the URL's surface is, so changing it does not reload the meshes. */
export const sceneKey = (atlas: CatalogAtlas, surface: Surface) => `${atlas.key}|${atlas.kind === 'volume' ? 'volume' : surface}`

/** Counts the loads that were started. Only the newest one may set the scene, whether it succeeds or fails. */
let generation = 0
/** Tells the load that is no longer wanted to start no further requests. */
let abandon = new AbortController()

export const useDataStore = create<DataStore>((set, get) => ({
  index: { status: 'loading' },
  scene: { status: 'idle' },
  loadIndex: async () => {
    try {
      const { manifest, catalog } = await loadIndex()
      set({ index: { status: 'ready', manifest, catalog } })
    } catch (error) {
      if (error instanceof DataUnavailable) {
        set({ index: { status: 'unavailable', reason: error.message, network: error.network } })
      } else {
        const message = error instanceof DataError ? error.message : `unexpected error: ${error instanceof Error ? error.message : String(error)}`
        set({ index: { status: 'error', message } })
      }
    }
  },
  loadScene: async (atlas, surface) => {
    const key = sceneKey(atlas, surface)
    const current = get().scene
    if ((current.status === 'ready' || current.status === 'loading' || current.status === 'error') && current.key === key) return
    const index = get().index
    if (index.status !== 'ready') return
    const mine = ++generation
    abandon.abort()
    abandon = new AbortController()
    const { signal } = abandon
    if (current.status === 'ready') disposeScene(current.scene)
    set({ scene: { status: 'loading', key } })
    try {
      const scene =
        atlas.kind === 'volume' ? await loadVolumeScene(atlas, index.catalog, signal) : await loadScene(atlas, surface, index.catalog)
      if (mine !== generation) {
        disposeScene(scene)
        return
      }
      set({ scene: { status: 'ready', key, scene } })
    } catch (error) {
      if (mine !== generation) return
      set({
        scene: {
          status: 'error',
          key,
          message: error instanceof Error ? error.message : String(error),
          retryable: error instanceof DataError && error.retryable,
        },
      })
    }
  },
  retryScene: async (atlas, surface) => {
    const current = get().scene
    if (current.status === 'error' && current.key === sceneKey(atlas, surface)) set({ scene: { status: 'idle' } })
    await get().loadScene(atlas, surface)
  },
}))
