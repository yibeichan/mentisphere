// SPDX-License-Identifier: Apache-2.0
import { useEffect, useState } from 'react'
import type { Surface } from '@/state/viewUrl'
import { surfaceAvailable } from './loadScene'

/** The surfaces every data folder provides; the others are offered only when the folder has their files. */
const ALWAYS: readonly Surface[] = ['midthickness', 'inflated']
const OPTIONAL: readonly Surface[] = ['veryinflated']

/** Surfaces to offer as buttons for a template: the standard two, plus each optional one the folder serves. */
export function useAvailableSurfaces(template: string): ReadonlySet<Surface> {
  const [found, setFound] = useState<{ template: string; surfaces: readonly Surface[] }>({ template, surfaces: [] })
  useEffect(() => {
    if (template === '') return
    let cancelled = false
    void Promise.all(OPTIONAL.map(async (surface) => ((await surfaceAvailable(template, surface)) ? surface : null))).then((results) => {
      if (!cancelled) setFound({ template, surfaces: results.filter((s): s is Surface => s !== null) })
    })
    return () => {
      cancelled = true
    }
  }, [template])
  return new Set([...ALWAYS, ...(found.template === template ? found.surfaces : [])])
}
