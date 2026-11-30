// SPDX-License-Identifier: Apache-2.0
import type { HemisphereChoice, ViewPreset } from '@/state/viewUrl'

/**
 * Unit vector from the target toward the camera, in RAS space (x right, y anterior,
 * z superior). Lateral with both hemispheres looks from the right. Medial looks at the
 * left hemisphere's inner wall unless the right hemisphere alone is shown. Superior and
 * inferior tilt a hair so the z-up camera never looks exactly along its up vector.
 */
export function viewDirection(view: ViewPreset, hemi: HemisphereChoice): [number, number, number] {
  switch (view) {
    case 'lateral':
      return hemi === 'left' ? [-1, 0, 0] : [1, 0, 0]
    case 'medial':
      return hemi === 'right' ? [-1, 0, 0] : [1, 0, 0]
    case 'superior':
      return [0, -0.001, 1]
    case 'inferior':
      return [0, -0.001, -1]
    case 'anterior':
      return [0, 1, 0]
    case 'posterior':
      return [0, -1, 0]
  }
}
