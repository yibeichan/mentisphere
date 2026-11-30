// SPDX-License-Identifier: Apache-2.0
import { create } from 'zustand'
import { idsWithAtlasSelection } from '@/state/surfaceSelection'
import { decodeViewState, type HemisphereChoice, type Surface, type UrlError, type ViewPreset } from '@/state/viewUrl'

export interface BrainState {
  atlas: string | null
  ids: string[]
  surface: Surface
  view: ViewPreset
  hemi: HemisphereChoice
  overlay: string | null
  opacity: number
  urlErrors: UrlError[]
  urlUnknown: string[]
  urlWriteError: string | null
  urlReadOnly: boolean
  setAtlas: (atlas: string) => void
  setSurface: (surface: Surface) => void
  setView: (view: ViewPreset) => void
  setHemi: (hemi: HemisphereChoice) => void
  /** Selects one region of the drawn surface atlas (or clears it with null); other atlases' ids stay. */
  selectAtlasRegion: (atlas: string, id: string | null) => void
  applyUrl: (search: string) => void
  dismissUrlErrors: () => void
}

/** Store fields that come from the URL query: used at load and on popstate. */
function stateFromUrl(search: string) {
  const decoded = decodeViewState(search)
  const { state } = decoded
  return {
    atlas: state.atlas,
    ids: state.ids,
    surface: state.surface,
    view: state.view,
    hemi: state.hemi,
    overlay: state.overlay,
    opacity: state.opacity,
    urlErrors: decoded.errors,
    urlUnknown: decoded.unknown,
    urlWriteError: null,
    urlReadOnly: decoded.readOnly,
  }
}

const initialUrl = stateFromUrl(typeof window === 'undefined' ? '' : window.location.search)

export const useBrainStore = create<BrainState>((set) => ({
  ...initialUrl,
  setAtlas: (atlas) => set({ atlas }),
  setSurface: (surface) => set({ surface }),
  setView: (view) => set({ view }),
  setHemi: (hemi) => set({ hemi }),
  selectAtlasRegion: (atlas, id) => set((state) => ({ ids: idsWithAtlasSelection(state.ids, atlas, id) })),
  applyUrl: (search) => set(stateFromUrl(search)),
  dismissUrlErrors: () => set({ urlErrors: [], urlWriteError: null }),
}))
