// SPDX-License-Identifier: Apache-2.0
import type { Hemi, LabelTable } from './surfaceData'

/**
 * Why requested ids are not highlighted in sight: one sentence for each, except that ids on both
 * hemispheres get one sentence with a way to see them all (never "the other --hemi" in turn).
 */
export function idsNotShown(
  ids: readonly string[],
  table: LabelTable,
  labels: Record<Hemi, { labels: Int32Array }>,
  inSight: readonly Hemi[],
): string[] {
  const problems: string[] = []
  const hidden: Array<{ id: string; on: Hemi }> = []
  const needed = new Set<Hemi>()
  for (const id of ids) {
    const row = table.byId.get(id)
    if (!row) {
      problems.push(`${id} is not a region of the drawn atlas`)
      continue
    }
    const on = (['L', 'R'] as const).filter((hemi) => labels[hemi].labels.includes(row.index))
    if (on.length === 0) {
      problems.push(`${id} has no vertex on the drawn surface`)
      continue
    }
    if (on.length === 1) needed.add(on[0])
    if (!on.some((hemi) => inSight.includes(hemi))) hidden.push({ id, on: on[0] })
  }
  if (hidden.length > 0 && needed.size === 2) {
    const names = hidden.map(({ id }) => id).join(', ')
    problems.push(`${names}: not in sight in this view, and the ids are on both hemispheres: use --view superior with --hemi both, or take one snapshot per hemisphere`)
  } else {
    problems.push(...hidden.map(({ id, on }) => `${id} is not in sight in this view: pass --hemi ${on === 'L' ? 'left' : 'right'}`))
  }
  return problems
}
