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

function queryOf(state: BrainState): string | null {
  try {
    return encodeViewState(storeToViewState(state), state.urlUnknown)
  } catch (error) {
    console.warn('view state not written to the URL', error)
    return null
  }
}

/**
 * Keeps the URL in step with the store without touching it on load: the address
 * bar is rewritten only after a change to the view state, with replaceState so
 * browsing adds no history entries, and unknown parameters are preserved. A URL
 * with a newer `v` is never rewritten. Back/forward re-reads the URL.
 */
export function startUrlSync(): () => void {
  let last = queryOf(useBrainStore.getState())
  let applying = false

  const unsubscribe = useBrainStore.subscribe((state) => {
    if (applying || state.urlReadOnly) return
    const next = queryOf(state)
    if (next === null || next === last) return
    last = next
    window.history.replaceState(
      window.history.state,
      '',
      `${window.location.pathname}?${next}${window.location.hash}`,
    )
  })

  const onPopState = () => {
    applying = true
    try {
      useBrainStore.getState().applyUrl(window.location.search)
      last = queryOf(useBrainStore.getState())
    } finally {
      applying = false
    }
  }
  window.addEventListener('popstate', onPopState)

  return () => {
    unsubscribe()
    window.removeEventListener('popstate', onPopState)
  }
}
