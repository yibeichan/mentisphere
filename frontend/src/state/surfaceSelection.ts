// SPDX-License-Identifier: Apache-2.0
import { MAX_IDS } from './viewUrl'

/** Ids in the list that belong to the atlas whose surface is drawn. */
export function idsOfAtlas(ids: readonly string[], atlas: string): string[] {
  const prefix = `${atlas}:`
  return ids.filter((id) => id.startsWith(prefix))
}

/**
 * Selecting a region on the surface replaces every id of that atlas and leaves the ids of
 * other atlases alone; `null` clears the atlas's ids. At the id cap the last foreign id is
 * dropped so the selection still reaches the URL.
 */
export function idsWithAtlasSelection(ids: readonly string[], atlas: string, next: string | null): string[] {
  const prefix = `${atlas}:`
  const kept = ids.filter((id) => !id.startsWith(prefix))
  if (next === null) return kept
  if (kept.length >= MAX_IDS) kept.pop()
  return [...kept, next]
}
