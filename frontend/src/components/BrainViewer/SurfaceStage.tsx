// SPDX-License-Identifier: Apache-2.0
import { useMemo, useRef } from 'react'
import { useFrame } from '@react-three/fiber'
import type { DirectionalLight } from 'three'
import { sceneKey, useDataStore } from '@/data/dataStore'
import { idsNotShown } from '@/data/notShown'
import { useSurfaceSource } from '@/data/useSurfaceSource'
import { useBrainStore } from '@/store/brainStore'
import SurfaceBrain from './SurfaceBrain'
import FrameReport from './FrameReport'
import SurfaceCamera from './SurfaceCamera'
import { surfaceHemisInSight, visibleHemis } from './viewDirection'

/** The loaded atlas on its surface, with a camera framed on the hemispheres being shown. */
function SurfaceStage() {
  const source = useSurfaceSource()
  const surface = useBrainStore((state) => state.surface)
  const view = useBrainStore((state) => state.view)
  const viewRequest = useBrainStore((state) => state.viewRequest)
  const hemi = useBrainStore((state) => state.hemi)
  const ids = useBrainStore((state) => state.ids)
  const sceneState = useDataStore((state) => state.scene)
  const scene =
    source && sceneState.status === 'ready' && sceneState.key === sceneKey(source.atlas.key, surface) ? sceneState.scene : null

  const bounds = useMemo(() => {
    if (!scene) return []
    return visibleHemis(view, hemi).map((h) => scene.hemis[h].bounds)
  }, [scene, view, hemi])

  const notShown = useMemo(
    () => (scene ? idsNotShown(ids, scene.table, scene.hemis, surfaceHemisInSight(view, hemi)) : []),
    [scene, ids, view, hemi],
  )
  const problems = source?.atlasNote ? [source.atlasNote] : []
  if (source && sceneState.status === 'error' && sceneState.key === sceneKey(source.atlas.key, surface)) problems.push(sceneState.message)
  problems.push(...notShown)

  // A light that follows the camera keeps every view lit, whichever side it looks from.
  const headlight = useRef<DirectionalLight>(null)
  useFrame(({ camera }) => headlight.current?.position.copy(camera.position))

  return (
    <>
      <directionalLight ref={headlight} intensity={0.9} />
      {scene ? <SurfaceBrain scene={scene} /> : null}
      <SurfaceCamera bounds={bounds} view={view} viewRequest={viewRequest} hemi={hemi} />
      <FrameReport complete={scene !== null} problems={problems} />
    </>
  )
}

export default SurfaceStage
