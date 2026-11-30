// SPDX-License-Identifier: Apache-2.0
import { useState } from 'react'
import { useSurfaceSource } from '@/data/useSurfaceSource'
import { useBrainStore } from '@/store/brainStore'

const MAX_RESULTS = 8

/** Name search over the regions of the drawn atlas, from the catalog. */
function RegionSearch() {
  const source = useSurfaceSource()
  const selectAtlasRegion = useBrainStore((state) => state.selectAtlasRegion)
  const [query, setQuery] = useState('')
  if (!source) return null

  const needle = query.trim().toLowerCase()
  const results =
    needle.length < 1
      ? []
      : source.catalog.regions
          .filter(
            (region) =>
              region.atlas === source.atlas.key &&
              (region.name.toLowerCase().includes(needle) || region.id.toLowerCase().includes(needle)),
          )
          .slice(0, MAX_RESULTS)

  return (
    <div className="absolute top-4 left-4 z-10 w-[28rem] max-w-[calc(100vw-2rem)]">
      <input
        type="text"
        value={query}
        onChange={(event) => setQuery(event.target.value)}
        placeholder="Search regions of this atlas..."
        className="w-full rounded border border-slate-300 bg-white px-4 py-3 text-sm shadow-sm outline-none transition focus:border-sky-500 focus:ring-2 focus:ring-sky-200"
      />
      {results.length > 0 ? (
        <div className="mt-2 max-h-80 overflow-y-auto rounded border border-slate-200 bg-white shadow-lg">
          {results.map((region) => (
            <button
              key={region.id}
              type="button"
              className="block w-full px-4 py-2 text-left hover:bg-slate-100"
              onClick={() => {
                selectAtlasRegion(source.atlas.key, region.id)
                setQuery('')
              }}
            >
              <span className="block text-sm font-semibold text-slate-950">{region.name}</span>
              <span className="block text-xs text-slate-600">{region.id}</span>
            </button>
          ))}
        </div>
      ) : null}
      {needle.length > 0 && results.length === 0 ? (
        <div className="mt-2 rounded border border-slate-200 bg-white px-4 py-3 text-sm text-slate-600 shadow-lg">
          No matching regions in this atlas.
        </div>
      ) : null}
    </div>
  )
}

export default RegionSearch
