// SPDX-License-Identifier: Apache-2.0
import { useEffect } from 'react'
import { useDataStore } from '@/data/dataStore'
import { useSurfaceSource } from '@/data/useSurfaceSource'
import { useBrainStore } from '@/store/brainStore'

/** Loads the surface and labels for the atlas and surface the URL selects. Renders nothing. */
function SurfaceController() {
  const source = useSurfaceSource()
  const surface = useBrainStore((state) => state.surface)
  const atlas = source?.atlas
  useEffect(() => {
    if (atlas) void useDataStore.getState().loadScene(atlas, surface)
  }, [atlas, surface])
  return null
}

export default SurfaceController
