// SPDX-License-Identifier: Apache-2.0
import { drawableAtlases, shellTemplate } from '@/data/surfaceData'
import { useAvailableSurfaces } from '@/data/useAvailableSurfaces'
import { useSurfaceSource } from '@/data/useSurfaceSource'
import { useBrainStore } from '@/store/brainStore'
import type { HemisphereChoice, Surface, ViewPreset } from '@/state/viewUrl'

const views: Array<{ id: ViewPreset; label: string }> = [
  { id: 'lateral', label: 'Lateral' },
  { id: 'medial', label: 'Medial' },
  { id: 'superior', label: 'Top' },
  { id: 'inferior', label: 'Bottom' },
  { id: 'anterior', label: 'Front' },
  { id: 'posterior', label: 'Back' },
]

const hemis: Array<{ id: HemisphereChoice; label: string; title: string }> = [
  { id: 'left', label: 'LH', title: 'Left hemisphere' },
  { id: 'right', label: 'RH', title: 'Right hemisphere' },
  { id: 'both', label: 'Both', title: 'Both hemispheres' },
]

const surfaces: Array<{ id: Surface; label: string }> = [
  { id: 'midthickness', label: 'Midthickness' },
  { id: 'inflated', label: 'Inflated' },
  { id: 'veryinflated', label: 'Very inflated' },
]

const group = 'rounded border border-slate-300 bg-white p-1 shadow-sm'
const button = (active: boolean, activeClass: string) =>
  `rounded px-3 py-2 text-sm font-medium transition ${active ? activeClass : 'text-slate-600 hover:bg-slate-100'}`

function SurfaceControls() {
  const source = useSurfaceSource()
  const available = useAvailableSurfaces(
    // A volume atlas shows the same buttons, disabled, as the surface atlases of its shell.
    source?.atlas.template ?? (source ? shellTemplate(source.catalog, source.atlas) : null) ?? '',
  )
  const view = useBrainStore((state) => state.view)
  const hemi = useBrainStore((state) => state.hemi)
  const surface = useBrainStore((state) => state.surface)
  const setAtlas = useBrainStore((state) => state.setAtlas)
  const setView = useBrainStore((state) => state.setView)
  const setHemi = useBrainStore((state) => state.setHemi)
  const setSurface = useBrainStore((state) => state.setSurface)

  if (!source) return null
  // A volume atlas is drawn inside the midthickness surface whatever the URL's surface is.
  const volume = source.atlas.kind === 'volume'

  return (
    <div className="absolute bottom-4 left-4 right-4 z-10 flex flex-wrap items-end justify-between gap-3 pointer-events-none">
      <div className="flex flex-wrap gap-3 pointer-events-auto">
        <label className={`${group} flex items-center gap-2 px-3 py-1 text-sm text-slate-600`}>
          Atlas
          <select
            aria-label="Atlas"
            className="rounded border border-slate-300 bg-white px-2 py-1 text-sm text-slate-950"
            value={source.atlas.key}
            onChange={(event) => setAtlas(event.target.value)}
          >
            {drawableAtlases(source.catalog).map((atlas) => (
              <option key={atlas.key} value={atlas.key}>
                {atlas.name}
              </option>
            ))}
          </select>
        </label>
        <div
          className={`${group} ${volume ? 'flex items-center' : ''}`}
          role="group"
          aria-label="Surface"
          aria-describedby={volume ? 'surface-not-used' : undefined}
        >
          {surfaces.filter((item) => available.has(item.id)).map((item) => (
            <button
              key={item.id}
              type="button"
              disabled={volume}
              aria-pressed={!volume && surface === item.id}
              className={`${button(!volume && surface === item.id, 'bg-slate-950 text-white')} disabled:opacity-60`}
              onClick={() => setSurface(item.id)}
            >
              {item.label}
            </button>
          ))}
          {volume ? (
            <span id="surface-not-used" className="px-2 text-xs text-slate-600">
              not used for volume atlases
            </span>
          ) : null}
        </div>
        <div className={group} role="group" aria-label="Hemisphere">
          {hemis.map((item) => (
            <button
              key={item.id}
              type="button"
              title={item.title}
              aria-pressed={hemi === item.id}
              className={button(hemi === item.id, 'bg-slate-950 text-white')}
              onClick={() => setHemi(item.id)}
            >
              {item.label}
            </button>
          ))}
        </div>
      </div>
      <div className={`flex flex-wrap justify-end gap-1 pointer-events-auto ${group}`} role="group" aria-label="View">
        {views.map((item) => (
          <button
            key={item.id}
            type="button"
            aria-pressed={view === item.id}
            className={button(view === item.id, 'bg-sky-700 text-white')}
            onClick={() => setView(item.id)}
          >
            {item.label}
          </button>
        ))}
      </div>
    </div>
  )
}

export default SurfaceControls
