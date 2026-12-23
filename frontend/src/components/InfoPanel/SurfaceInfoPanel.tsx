// SPDX-License-Identifier: Apache-2.0
import { useState } from 'react'
import { sceneKey, useDataStore } from '@/data/dataStore'
import { useSurfaceSource } from '@/data/useSurfaceSource'
import { useBrainStore } from '@/store/brainStore'
import { idsOfAtlas } from '@/state/surfaceSelection'
import { visibleHemis } from '@/components/BrainViewer/viewDirection'

const HEMISPHERE_NAMES = { L: 'Left', R: 'Right' } as const

function SurfaceInfoPanel() {
  const source = useSurfaceSource()
  const ids = useBrainStore((state) => state.ids)
  const view = useBrainStore((state) => state.view)
  const hemi = useBrainStore((state) => state.hemi)
  const surface = useBrainStore((state) => state.surface)
  const sceneState = useDataStore((state) => state.scene)
  const [copied, setCopied] = useState<'ok' | 'failed' | null>(null)

  const atlas = source?.atlas
  const shown = atlas ? idsOfAtlas(ids, atlas.key) : []
  const otherCount = ids.length - shown.length
  const id = shown[0] ?? null
  // Name and hemisphere come from the label table the colors came from; the catalog was checked against it on load.
  const table = atlas && sceneState.status === 'ready' && sceneState.key === sceneKey(atlas, surface) ? sceneState.scene.table : null
  const region = id && table ? (table.byId.get(id) ?? null) : null
  const hidden = region?.hemisphere && !visibleHemis(view, hemi).includes(region.hemisphere) ? region.hemisphere : null

  const copy = async (text: string) => {
    try {
      await navigator.clipboard.writeText(text)
      setCopied('ok')
    } catch {
      setCopied('failed')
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
                    {copied === 'ok' ? 'Copied' : 'Copy'}
                  </button>
                </dd>
                {copied === 'failed' ? (
                  <p role="status" className="mt-1 text-xs text-amber-800">
                    Copying failed (the browser blocked clipboard access); select the id and copy it by hand.
                  </p>
                ) : null}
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
            {hidden ? (
              <p role="status" aria-label="Hidden hemisphere" className="rounded border border-amber-300 bg-amber-50 p-2 text-xs text-amber-950">
                {hemi === 'both'
                  ? `This region is on the ${HEMISPHERE_NAMES[hidden].toLowerCase()} hemisphere, which is hidden in the medial view so the other hemisphere's inner wall is visible. Choose ${hidden === 'L' ? 'LH' : 'RH'} or another view to see it.`
                  : `This region is on the ${HEMISPHERE_NAMES[hidden].toLowerCase()} hemisphere, which is not drawn. Choose ${hidden === 'L' ? 'LH' : 'RH'} or Both to see it.`}
              </p>
            ) : null}
          </div>
        ) : table ? (
          <div className="rounded border border-amber-300 bg-amber-50 p-4 text-sm text-amber-950">
            {`${id} is not a region of this atlas.`}
          </div>
        ) : sceneState.status === 'error' ? (
          <p className="text-sm text-slate-600">{`${id} cannot be shown until the atlas has loaded.`}</p>
        ) : (
          <p className="text-sm text-slate-600">Loading region...</p>
        )
      ) : (
        <div className="rounded border border-dashed border-slate-300 bg-white p-4">
          <p className="text-sm leading-6 text-slate-600">
            Click a region {atlas?.kind === 'volume' ? 'mesh' : 'on the surface'} or search by name to see its id, atlas and source.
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
