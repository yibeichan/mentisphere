// SPDX-License-Identifier: Apache-2.0
import { useMemo, useRef } from 'react'
import { useFrame } from '@react-three/fiber'
import type { DirectionalLight } from 'three'
import { sceneKey, useDataStore } from '@/data/dataStore'
import { idsNotShown, meshIdsNotShown } from '@/data/notShown'
import { useSurfaceSource } from '@/data/useSurfaceSource'
import { useBrainStore } from '@/store/brainStore'
import SurfaceBrain from './SurfaceBrain'
import FrameReport from './FrameReport'
import SurfaceCamera from './SurfaceCamera'
import VolumeBrain, { VOLUME_FRAME_MARGIN } from './VolumeBrain'
import { isRegionVisible, surfaceHemisInSight, visibleHemis } from './viewDirection'

/** The loaded atlas, on its surface or as region meshes, with a camera framed on what is being shown. */
function SurfaceStage() {
  const source = useSurfaceSource()
  const surface = useBrainStore((state) => state.surface)
  const view = useBrainStore((state) => state.view)
  const viewRequest = useBrainStore((state) => state.viewRequest)
  const hemi = useBrainStore((state) => state.hemi)
  const ids = useBrainStore((state) => state.ids)
  const sceneState = useDataStore((state) => state.scene)
  const scene =
    source && sceneState.status === 'ready' && sceneState.key === sceneKey(source.atlas, surface) ? sceneState.scene : null

  const bounds = useMemo(() => {
    if (!scene) return []
    // A volume atlas is framed on its meshes, not on the much larger shell around them.
    if (scene.kind === 'volume') return scene.regions.filter((r) => isRegionVisible(r.row.hemisphere, view, hemi)).map((r) => r.bounds)
    return visibleHemis(view, hemi).map((h) => scene.hemis[h].bounds)
  }, [scene, view, hemi])

  const notShown = useMemo(() => {
    if (!scene) return []
    // The requested regions of a volume atlas are selected, and a selected region shows through what covers it.
    return scene.kind === 'volume'
      ? meshIdsNotShown(ids, scene.table, visibleHemis(view, hemi))
      : idsNotShown(ids, scene.table, scene.hemis, surfaceHemisInSight(view, hemi))
  }, [scene, ids, view, hemi])
  const problems = source?.atlasNote ? [source.atlasNote] : []
  if (source && sceneState.status === 'error' && sceneState.key === sceneKey(source.atlas, surface)) problems.push(sceneState.message)
  problems.push(...notShown)

  // A light that follows the camera keeps every view lit, whichever side it looks from.
  const headlight = useRef<DirectionalLight>(null)
  useFrame(({ camera }) => headlight.current?.position.copy(camera.position))

  return (
    <>
      <directionalLight ref={headlight} intensity={0.9} />
      {scene?.kind === 'surface' ? <SurfaceBrain scene={scene} /> : null}
      {scene?.kind === 'volume' ? <VolumeBrain scene={scene} /> : null}
      <SurfaceCamera
        bounds={bounds}
        view={view}
        viewRequest={viewRequest}
        hemi={hemi}
        margin={scene?.kind === 'volume' && scene.shell ? VOLUME_FRAME_MARGIN : undefined}
      />
      <FrameReport complete={scene !== null} problems={problems} />
    </>
  )
}

export default SurfaceStage
