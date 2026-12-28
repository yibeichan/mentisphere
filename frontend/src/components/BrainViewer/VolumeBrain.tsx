// SPDX-License-Identifier: Apache-2.0
import { useEffect, useMemo } from 'react'
import { Color, DoubleSide, FrontSide, GreaterDepth } from 'three'
import type { ThreeEvent } from '@react-three/fiber'
import { NEUTRAL_COLOR, regionColor, selectedIndices } from '@/data/surfaceData'
import { disposeScene, type RegionMesh, type VolumeScene } from '@/data/loadScene'
import { useBrainStore } from '@/store/brainStore'
import { isRegionVisible, visibleHemis } from './viewDirection'

/** Room around the framed meshes when there is a shell, so that most of the brain outline stays in view. */
export const VOLUME_FRAME_MARGIN = 1.5

const SHELL_OPACITY = 0.22
const HIDDEN_PART_OPACITY = 0.6

/** Pointer travel in pixels above which a press and release is a drag, as for surfaces. */
const CLICK_TRAVEL = 2

interface RegionProps {
  region: RegionMesh
  selected: boolean
  faded: boolean
  onPick: (id: string) => void
}

function Region({ region, selected, faded, onPick }: RegionProps) {
  const color = useMemo(() => new Color().setRGB(...regionColor(region.row.color, faded)), [region.row.color, faded])

  const handleClick = (event: ThreeEvent<MouseEvent>) => {
    event.stopPropagation()
    if (event.delta > CLICK_TRAVEL) return
    onPick(region.row.id)
  }

  return (
    <>
      <mesh geometry={region.geometry} name={`region-${region.row.id}`} onClick={handleClick}>
        <meshStandardMaterial color={color} side={DoubleSide} roughness={0.85} metalness={0} />
      </mesh>
      {/* The part of a selected region that other meshes cover, drawn faintly through them.
          In the transparent pass, so after all meshes, and before the shell writes depth. */}
      {selected ? (
        <mesh geometry={region.geometry} renderOrder={1}>
          <meshBasicMaterial
            color={color}
            side={FrontSide}
            transparent
            opacity={HIDDEN_PART_OPACITY}
            depthFunc={GreaterDepth}
            depthWrite={false}
          />
        </mesh>
      ) : null}
    </>
  )
}

/**
 * A volume atlas: one opaque mesh per region inside a translucent shell. The shell is drawn in two
 * passes after the meshes, first its depth alone and then its color, so only its nearest layer is
 * blended: a folded surface does not pile up into an opaque one and needs no sorting. It has no
 * click handler, so clicks reach the meshes behind it. With one layer blended, three.js need not
 * draw back and front faces separately (forceSinglePass), which makes a frame faster.
 */
function VolumeBrain({ scene }: { scene: VolumeScene }) {
  const ids = useBrainStore((state) => state.ids)
  const hemi = useBrainStore((state) => state.hemi)
  const view = useBrainStore((state) => state.view)
  const selectAtlasRegion = useBrainStore((state) => state.selectAtlasRegion)
  const selected = useMemo(() => selectedIndices(ids, scene.table), [ids, scene.table])
  // Freed once the meshes are gone: a frame drawn before that would upload the geometries again.
  useEffect(() => () => disposeScene(scene), [scene])
  const onPick = (id: string) => selectAtlasRegion(scene.atlas.key, id)

  return (
    <group name={`atlas-${scene.atlas.key}`}>
      {scene.regions
        .filter((region) => isRegionVisible(region.row.hemisphere, view, hemi))
        .map((region) => {
          const isSelected = selected.has(region.row.index)
          return (
            <Region
              key={region.row.id}
              region={region}
              selected={isSelected}
              faded={selected.size > 0 && !isSelected}
              onPick={onPick}
            />
          )
        })}
      {scene.shell
        ? visibleHemis(view, hemi).map((h) => (
            <group key={h} name={`shell-${h}`}>
              <mesh geometry={scene.shell![h].geometry} renderOrder={2}>
                <meshBasicMaterial transparent colorWrite={false} side={DoubleSide} forceSinglePass />
              </mesh>
              <mesh geometry={scene.shell![h].geometry} renderOrder={3}>
                <meshStandardMaterial
                  color={NEUTRAL_COLOR}
                  transparent
                  opacity={SHELL_OPACITY}
                  forceSinglePass
                  depthWrite={false}
                  side={DoubleSide}
                  roughness={0.85}
                  metalness={0}
                />
              </mesh>
            </group>
          ))
        : null}
    </group>
  )
}

export default VolumeBrain
