// SPDX-License-Identifier: Apache-2.0
import { useEffect, useRef } from 'react'
import { OrbitControls } from '@react-three/drei'
import { useThree } from '@react-three/fiber'
import type { OrbitControls as OrbitControlsImpl } from 'three-stdlib'
import { Box3, PerspectiveCamera, Sphere, Vector3 } from 'three'
import type { HemisphereChoice, ViewPreset } from '@/state/viewUrl'
import { viewDirection } from './viewDirection'

interface SurfaceCameraProps {
  bounds: Sphere[]
  view: ViewPreset
  viewRequest: number
  hemi: HemisphereChoice
  /** Room around the framed bounds, as a multiple of the tightest fit. */
  margin?: number
}

const FRAME_MARGIN = 1.15

/** Ends the easing that follows a drag; otherwise it would go on turning a camera that was just placed. */
function stopMotion(controls: OrbitControlsImpl) {
  const damping = controls.enableDamping
  controls.enableDamping = false
  controls.update() // without damping, an update uses up all remaining motion
  controls.enableDamping = damping
}

/**
 * Frames the shown hemispheres when a view or hemisphere is chosen or the surface has other bounds.
 * Otherwise the camera is the user's: an atlas switch on the same surface leaves it alone.
 */
function SurfaceCamera({ bounds, view, viewRequest, hemi, margin = FRAME_MARGIN }: SurfaceCameraProps) {
  const controlsRef = useRef<OrbitControlsImpl>(null)
  const camera = useThree((state) => state.camera)
  const framed = useRef('')

  useEffect(() => {
    // Nothing is drawn while a surface loads.
    if (bounds.length === 0) return
    const framing = JSON.stringify([view, viewRequest, hemi, margin, bounds.map(({ center, radius }) => [...center.toArray(), radius])])
    if (framed.current === framing) return
    framed.current = framing
    const controls = controlsRef.current
    if (controls) stopMotion(controls)

    const box = new Box3()
    for (const sphere of bounds) {
      box.expandByPoint(sphere.center.clone().subScalar(sphere.radius))
      box.expandByPoint(sphere.center.clone().addScalar(sphere.radius))
    }
    const frame = box.getBoundingSphere(new Sphere())
    const fov = ((camera as PerspectiveCamera).fov * Math.PI) / 180
    const distance = (frame.radius / Math.sin(fov / 2)) * margin
    const direction = new Vector3(...viewDirection(view, hemi)).normalize()
    camera.position.copy(frame.center).addScaledVector(direction, distance)
    camera.near = Math.max(0.1, distance / 100)
    camera.far = distance * 10
    camera.updateProjectionMatrix()
    if (controls) {
      controls.target.copy(frame.center)
      controls.update()
    } else {
      camera.lookAt(frame.center)
    }
  }, [bounds, view, viewRequest, hemi, margin, camera])

  return <OrbitControls ref={controlsRef} enablePan enableZoom enableRotate />
}

export default SurfaceCamera
