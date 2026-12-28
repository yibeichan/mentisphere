// SPDX-License-Identifier: Apache-2.0
import type { HemisphereChoice, ViewPreset } from '@/state/viewUrl'

/**
 * Unit vector from the target toward the camera, in RAS space (x right, y anterior,
 * z superior). Lateral with both hemispheres looks from the right. Medial looks from the
 * right at the left hemisphere's inner wall, or from the left at the right one's when only
 * the right hemisphere is shown. Superior and inferior tilt a hair so the z-up camera never
 * looks exactly along its up vector.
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

/**
 * The hemispheres that are drawn. `hemi` picks them, except that a medial view with both
 * shows only the hemisphere far from the camera (the left one, camera on the right) so the
 * inner wall is not hidden behind the other hemisphere. The URL's `hemi` is left as set.
 */
export function visibleHemis(view: ViewPreset, hemi: HemisphereChoice): Array<'L' | 'R'> {
  if (hemi === 'left') return ['L']
  if (hemi === 'right') return ['R']
  return view === 'medial' ? ['L'] : ['L', 'R']
}

/**
 * Whether a region mesh of a volume atlas is drawn: a left or right region follows the drawn
 * hemispheres, and a region without a hemisphere is drawn with every choice.
 */
export function isRegionVisible(region: 'L' | 'R' | null, view: ViewPreset, hemi: HemisphereChoice): boolean {
  return region === null || visibleHemis(view, hemi).includes(region)
}

/**
 * The drawn hemispheres of a surface that the camera can see. A lateral view with both looks from the
 * right, so the right hemisphere covers the left one.
 */
export function surfaceHemisInSight(view: ViewPreset, hemi: HemisphereChoice): Array<'L' | 'R'> {
  return view === 'lateral' && hemi === 'both' ? ['R'] : visibleHemis(view, hemi)
}
