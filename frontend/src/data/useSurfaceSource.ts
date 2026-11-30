// SPDX-License-Identifier: Apache-2.0
import { useMemo } from 'react'
import { useBrainStore } from '@/store/brainStore'
import { useDataStore } from './dataStore'
import { chooseAtlas, type BuildManifest, type Catalog, type CatalogAtlas } from './surfaceData'

export interface SurfaceSource {
  manifest: BuildManifest
  catalog: Catalog
  atlas: CatalogAtlas
  /** Set when the URL asked for an atlas this folder cannot draw. */
  atlasNote: string | null
}

/** The data folder's contents plus the atlas the URL selects; null until the index has loaded. */
export function useSurfaceSource(): SurfaceSource | null {
  const index = useDataStore((state) => state.index)
  const requested = useBrainStore((state) => state.atlas)
  return useMemo(() => {
    if (index.status !== 'ready') return null
    const { atlas, note } = chooseAtlas(index.catalog, requested)
    return { manifest: index.manifest, catalog: index.catalog, atlas, atlasNote: note }
  }, [index, requested])
}
