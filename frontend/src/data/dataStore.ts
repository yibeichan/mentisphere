// SPDX-License-Identifier: Apache-2.0
import { create } from 'zustand'
import type { Surface } from '@/state/viewUrl'
import { DataError, type BuildManifest, type Catalog, type CatalogAtlas } from './surfaceData'
import { DataUnavailable, disposeScene, loadIndex, loadScene, type SurfaceScene } from './loadScene'

export type IndexState =
  | { status: 'loading' }
  | { status: 'unavailable'; reason: string }
  | { status: 'ready'; manifest: BuildManifest; catalog: Catalog }

export type SceneState =
  | { status: 'idle' }
  | { status: 'loading'; key: string }
  | { status: 'ready'; key: string; scene: SurfaceScene }
  | { status: 'error'; key: string; message: string }

interface DataStore {
  index: IndexState
  scene: SceneState
  loadIndex: () => Promise<void>
  loadScene: (atlas: CatalogAtlas, surface: Surface) => Promise<void>
}

export const sceneKey = (atlas: string, surface: Surface) => `${atlas}|${surface}`

let latestScene = ''

export const useDataStore = create<DataStore>((set, get) => ({
  index: { status: 'loading' },
  scene: { status: 'idle' },
  loadIndex: async () => {
    try {
      const { manifest, catalog } = await loadIndex()
      if (!catalog.atlases.some((atlas) => atlas.kind === 'surface')) {
        set({ index: { status: 'unavailable', reason: 'the catalog lists no surface atlas' } })
        return
      }
      set({ index: { status: 'ready', manifest, catalog } })
    } catch (error) {
      const reason =
        error instanceof DataUnavailable || error instanceof DataError
          ? error.message
          : `unexpected error: ${error instanceof Error ? error.message : String(error)}`
      set({ index: { status: 'unavailable', reason } })
    }
  },
  loadScene: async (atlas, surface) => {
    const key = sceneKey(atlas.key, surface)
    const current = get().scene
    if ((current.status === 'ready' || current.status === 'loading' || current.status === 'error') && current.key === key) return
    latestScene = key
    if (current.status === 'ready') disposeScene(current.scene)
    set({ scene: { status: 'loading', key } })
    try {
      const scene = await loadScene(atlas, surface)
      if (latestScene !== key) {
        disposeScene(scene)
        return
      }
      set({ scene: { status: 'ready', key, scene } })
    } catch (error) {
      if (latestScene !== key) return
      set({ scene: { status: 'error', key, message: error instanceof Error ? error.message : String(error) } })
    }
  },
}))
