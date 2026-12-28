// SPDX-License-Identifier: Apache-2.0
import { useEffect, useMemo } from 'react'
import { DoubleSide, type BufferAttribute } from 'three'
import type { ThreeEvent } from '@react-three/fiber'
import { applyHighlight, nearestVertex, outlineVertices, selectedIndices, type Hemi } from '@/data/surfaceData'
import { visibleHemis } from './viewDirection'
import { disposeScene, type HemiScene, type SurfaceScene } from '@/data/loadScene'
import { useBrainStore } from '@/store/brainStore'

/** Pointer travel in pixels above which a press and release is a drag; the canvas uses the same limit for background clicks. */
const CLICK_TRAVEL = 2

interface HemiMeshProps {
  data: HemiScene
  selected: ReadonlySet<number>
  onPick: (hemi: Hemi, vertex: number) => void
}

function HemiMesh({ data, selected, onPick }: HemiMeshProps) {
  // Colors are rewritten in place in the geometry's own array; no geometry is rebuilt.
  useEffect(() => {
    const outline = outlineVertices(data.labels, (data.geometry.index as BufferAttribute).array, selected)
    applyHighlight(data.baseColors, data.labels, selected, data.colorAttribute.array as Float32Array, data.plainColors, outline)
    data.colorAttribute.needsUpdate = true
  }, [data, selected])

  const handleClick = (event: ThreeEvent<MouseEvent>) => {
    event.stopPropagation()
    if (event.delta > CLICK_TRAVEL || !event.face) return
    const positions = data.geometry.getAttribute('position')
    // The mesh has no transform, so the world hit point is in vertex coordinates.
    const vertex = nearestVertex(event.face.a, event.face.b, event.face.c, event.point, positions)
    onPick(data.hemi, vertex)
  }

  return (
    <mesh geometry={data.geometry} name={`surface-${data.hemi}`} onClick={handleClick}>
      <meshStandardMaterial vertexColors side={DoubleSide} roughness={0.85} metalness={0} />
    </mesh>
  )
}

/** Both hemispheres of the loaded atlas; the URL's `hemi` decides which are drawn. */
function SurfaceBrain({ scene }: { scene: SurfaceScene }) {
  const ids = useBrainStore((state) => state.ids)
  const hemi = useBrainStore((state) => state.hemi)
  const view = useBrainStore((state) => state.view)
  const selectAtlasRegion = useBrainStore((state) => state.selectAtlasRegion)
  const selected = useMemo(() => selectedIndices(ids, scene.table), [ids, scene.table])
  // Freed once the meshes are gone: a frame drawn before that would upload the geometries again.
  useEffect(() => () => disposeScene(scene), [scene])

  const onPick = (pickedHemi: Hemi, vertex: number) => {
    const label = scene.hemis[pickedHemi].labels[vertex]
    const row = scene.table.byIndex.get(label)
    selectAtlasRegion(scene.atlas.key, row ? row.id : null)
  }

  return (
    <group name={`atlas-${scene.atlas.key}`}>
      {visibleHemis(view, hemi).map((h) => (
        <HemiMesh key={h} data={scene.hemis[h]} selected={selected} onPick={onPick} />
      ))}
    </group>
  )
}

export default SurfaceBrain
