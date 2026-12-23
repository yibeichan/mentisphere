// SPDX-License-Identifier: Apache-2.0
import type { Hemi, LabelTable } from './surfaceData'

/** One sentence for each requested id that no drawn hemisphere highlights. */
export function idsNotShown(
  ids: readonly string[],
  table: LabelTable,
  labels: Record<Hemi, { labels: Int32Array }>,
  drawn: readonly Hemi[],
): string[] {
  return ids.flatMap((id) => {
    const row = table.byId.get(id)
    if (!row) return [`${id} is not a region of the drawn atlas`]
    if (drawn.some((hemi) => labels[hemi].labels.includes(row.index))) return []
    return [`${id} is not on a drawn hemisphere (choose the hemisphere or view that shows it)`]
  })
}
