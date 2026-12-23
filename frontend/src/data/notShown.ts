// SPDX-License-Identifier: Apache-2.0
import type { Hemi, LabelTable } from './surfaceData'

/** One sentence for each requested id that no hemisphere in sight highlights. */
export function idsNotShown(
  ids: readonly string[],
  table: LabelTable,
  labels: Record<Hemi, { labels: Int32Array }>,
  inSight: readonly Hemi[],
): string[] {
  return ids.flatMap((id) => {
    const row = table.byId.get(id)
    if (!row) return [`${id} is not a region of the drawn atlas`]
    const on = (['L', 'R'] as const).filter((hemi) => labels[hemi].labels.includes(row.index))
    if (on.length === 0) return [`${id} has no vertex on the drawn surface`]
    if (on.some((hemi) => inSight.includes(hemi))) return []
    return [`${id} is not in sight in this view: pass --hemi ${on[0] === 'L' ? 'left' : 'right'}`]
  })
}
