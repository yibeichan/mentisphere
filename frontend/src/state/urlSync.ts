import { useBrainStore, type BrainState } from '@/store/brainStore'
import { encodeViewState, type ViewState } from './viewUrl'

export function storeToViewState(state: BrainState): ViewState {
  return {
    atlas: state.atlas,
    ids: state.ids,
    surface: state.surface,
    view: state.view,
    hemi: state.hemi,
    overlay: state.overlay,
    opacity: state.opacity,
  }
}

/** Writes the view state into the URL on every change, without adding history entries. */
export function startUrlSync(): () => void {
  const write = (state: BrainState) => {
    const next = `?${encodeViewState(storeToViewState(state))}`
    if (next !== window.location.search) {
      window.history.replaceState(window.history.state, '', `${window.location.pathname}${next}${window.location.hash}`)
    }
  }
  write(useBrainStore.getState())
  return useBrainStore.subscribe(write)
}
