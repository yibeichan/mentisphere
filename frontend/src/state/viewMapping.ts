// SPDX-License-Identifier: Apache-2.0
import type { CameraPresetId } from '@/types/brain'
import type { HemisphereChoice, ViewPreset } from './viewUrl'

/** Region ids of the 12 proxy regions are written as `proxy:<id>` in the URL. */
export const PROXY_ATLAS = 'proxy'

export function proxyIdToUrlId(regionId: string): string {
  return `${PROXY_ATLAS}:${regionId}`
}

export function urlIdToProxyId(urlId: string): string | null {
  const prefix = `${PROXY_ATLAS}:`
  return urlId.startsWith(prefix) ? urlId.slice(prefix.length) : null
}

/** Maps the existing viewer presets onto the URL's view and hemisphere fields. */
export function presetToView(preset: CameraPresetId): { view: ViewPreset; hemi: HemisphereChoice } {
  switch (preset) {
    case 'left':
      return { view: 'lateral', hemi: 'left' }
    case 'right':
      return { view: 'lateral', hemi: 'right' }
    case 'superior':
      return { view: 'superior', hemi: 'both' }
    case 'anterior':
      return { view: 'anterior', hemi: 'both' }
    case 'posterior':
      return { view: 'posterior', hemi: 'both' }
    default:
      return { view: 'lateral', hemi: 'both' }
  }
}

/** Reverse mapping; combinations the proxy viewer cannot show fall back to 'free'. */
export function viewToPreset(view: ViewPreset, hemi: HemisphereChoice): CameraPresetId {
  if (view === 'lateral' && hemi === 'left') return 'left'
  if (view === 'lateral' && hemi === 'right') return 'right'
  if (hemi === 'both' && (view === 'superior' || view === 'anterior' || view === 'posterior')) return view
  return 'free'
}
