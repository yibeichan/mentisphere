// SPDX-License-Identifier: Apache-2.0
import { sceneKey, useDataStore } from '@/data/dataStore'
import { useSurfaceSource } from '@/data/useSurfaceSource'
import { useBrainStore } from '@/store/brainStore'

const box = 'px-4 py-2 text-sm'

/** Banners about the data folder: demo data, no data, an atlas the folder lacks, or a refused load. */
function DataBanner() {
  const index = useDataStore((state) => state.index)
  const scene = useDataStore((state) => state.scene)
  const surface = useBrainStore((state) => state.surface)
  const source = useSurfaceSource()

  const current = source ? sceneKey(source.atlas, surface) : null
  const sceneFailure = scene.status === 'error' && scene.key === current ? scene : null
  const sceneError = sceneFailure ? sceneFailure.message : null
  const noShell =
    scene.status === 'ready' && scene.key === current && scene.scene.kind === 'volume' && scene.scene.shell === null
  const loading = source !== null && (scene.status === 'loading' || scene.status === 'idle')

  return (
    <div className="z-20">
      {index.status === 'error' ? (
        <div role="alert" className={`${box} border-b border-red-300 bg-red-50 text-red-950`}>
          {`Not drawn: the data folder is served but cannot be used: ${index.message}. Fix or rebuild the folder (see docs/DATA.md).`}
        </div>
      ) : null}
      {source?.manifest.demo ? (
        <div role="status" aria-label="Demo data" className={`${box} border-b border-violet-300 bg-violet-50 text-violet-950`}>
          This is synthetic demo data: generated shapes with made-up parcel names, not real anatomy. To view real brain
          anatomy, build a data folder from licensed sources (see docs/DATA.md) and start the app with MENTI_DATA set to it.
        </div>
      ) : null}
      {source?.atlasNote ? (
        <div role="status" aria-label="Atlas notice" className={`${box} border-b border-amber-300 bg-amber-50 text-amber-950`}>
          {source.atlasNote}
        </div>
      ) : null}
      {noShell ? (
        <div role="status" aria-label="No brain outline" className={`${box} border-b border-amber-300 bg-amber-50 text-amber-950`}>
          No cortical surface in this data folder is in the space of this atlas, so the meshes are drawn without an outline
          of the brain.
        </div>
      ) : null}
      {sceneError ? (
        <div role="alert" className={`${box} border-b border-red-300 bg-red-50 text-red-950`}>
          {`Not drawn: ${sceneError}.`}
          {sceneFailure?.retryable && source ? (
            <button
              type="button"
              className="ml-3 rounded border border-red-400 bg-white px-2 py-0.5 text-xs hover:bg-red-100"
              onClick={() => void useDataStore.getState().retryScene(source.atlas, surface)}
            >
              Retry
            </button>
          ) : null}
        </div>
      ) : null}
      {loading ? (
        <div role="status" aria-label="Loading" className={`${box} border-b border-slate-200 bg-white text-slate-600`}>
          {source.atlas.kind === 'volume' ? 'Loading meshes...' : 'Loading surface...'}
        </div>
      ) : null}
    </div>
  )
}

export default DataBanner
