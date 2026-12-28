// SPDX-License-Identifier: Apache-2.0
import type { CatalogRegion } from './surfaceData'

const plain = (text: string) => text.toLowerCase().replace(/_/g, ' ')

/** Whether a region's name or id contains the query; case is ignored and `_` equals a space. */
export function matchesSearch(region: Pick<CatalogRegion, 'id' | 'name'>, query: string): boolean {
  const needle = plain(query.trim())
  return needle.length > 0 && (plain(region.name).includes(needle) || plain(region.id).includes(needle))
}
