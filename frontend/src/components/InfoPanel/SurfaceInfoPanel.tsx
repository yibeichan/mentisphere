// SPDX-License-Identifier: Apache-2.0
import { useState } from 'react'
import { useSurfaceSource } from '@/data/useSurfaceSource'
import { useBrainStore } from '@/store/brainStore'
import { idsOfAtlas } from '@/state/surfaceSelection'

const HEMISPHERE_NAMES = { L: 'Left', R: 'Right' } as const

function SurfaceInfoPanel() {
  const source = useSurfaceSource()
  const ids = useBrainStore((state) => state.ids)
  const [copied, setCopied] = useState<string | null>(null)

  const atlas = source?.atlas
  const shown = atlas ? idsOfAtlas(ids, atlas.key) : []
  const otherCount = ids.length - shown.length
  const id = shown[0] ?? null
  const region = id && source ? (source.catalog.regions.find((candidate) => candidate.id === id) ?? null) : null

  const copy = async (text: string) => {
    try {
      await navigator.clipboard.writeText(text)
      setCopied(text)
    } catch {
      setCopied(null)
    }
  }

  return (
    <aside className="w-96 bg-slate-50 border-l border-slate-200 p-6 overflow-y-auto">
      <div className="mb-5">
        <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">Brain atlas</p>
        <h2 className="text-2xl font-bold text-slate-950">Region Information</h2>
      </div>

      {id && atlas ? (
        region ? (
          <div className="space-y-4">
            <h3 className="text-xl font-semibold text-slate-950">{region.name}</h3>
            <dl className="space-y-2 text-sm">
              <div>
                <dt className="text-xs font-semibold uppercase tracking-wide text-slate-500">Region id</dt>
                <dd className="mt-1 flex items-center gap-2">
                  <code className="rounded bg-white px-2 py-1 text-slate-950 border border-slate-200">{region.id}</code>
                  <button
                    type="button"
                    className="rounded border border-slate-300 bg-white px-2 py-1 text-xs hover:border-slate-500"
                    onClick={() => void copy(region.id)}
                  >
                    {copied === region.id ? 'Copied' : 'Copy'}
                  </button>
                </dd>
              </div>
              <div>
                <dt className="text-xs font-semibold uppercase tracking-wide text-slate-500">Atlas</dt>
                <dd className="mt-1 text-slate-800">{atlas.name}</dd>
              </div>
              <div>
                <dt className="text-xs font-semibold uppercase tracking-wide text-slate-500">Hemisphere</dt>
                <dd className="mt-1 text-slate-800">{region.hemisphere ? HEMISPHERE_NAMES[region.hemisphere] : 'Not specified'}</dd>
              </div>
              <div>
                <dt className="text-xs font-semibold uppercase tracking-wide text-slate-500">Source</dt>
                <dd className="mt-1 text-xs leading-5 text-slate-600">
                  {`License: ${atlas.license ?? 'not stated'}. Citation: ${atlas.citation ?? 'not stated'}.`}
                </dd>
              </div>
            </dl>
          </div>
        ) : (
          <div className="rounded border border-amber-300 bg-amber-50 p-4 text-sm text-amber-950">
            {`The link names ${id}, which is not in this data folder's catalog.`}
          </div>
        )
      ) : (
        <div className="rounded border border-dashed border-slate-300 bg-white p-4">
          <p className="text-sm leading-6 text-slate-600">
            Click a region on the surface or search by name to see its id, atlas and source.
          </p>
        </div>
      )}
      {shown.length > 1 ? <p className="mt-4 text-xs text-slate-500">{`${shown.length} regions highlighted; showing the first.`}</p> : null}
      {otherCount > 0 ? (
        <p className="mt-2 text-xs text-slate-500">{`${otherCount} highlighted id(s) belong to other atlases and are not drawn.`}</p>
      ) : null}
    </aside>
  )
}

export default SurfaceInfoPanel
