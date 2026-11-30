// SPDX-License-Identifier: Apache-2.0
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

export function queryOf(state: BrainState): { query: string } | { error: string } {
  try {
    return { query: encodeViewState(storeToViewState(state), state.urlUnknown) }
  } catch (error) {
    return { error: error instanceof Error ? error.message : String(error) }
  }
}

/**
 * Keeps the URL in step with the store without touching it on load: the address
 * bar is rewritten only after a change to the view state, with replaceState so
 * browsing adds no history entries, and unknown parameters are preserved. A URL
 * with a newer `v` is never rewritten. Back/forward re-reads the URL.
 */
export function startUrlSync(): () => void {
  const initial = queryOf(useBrainStore.getState())
  let last = 'query' in initial ? initial.query : null
  let applying = false

  const unsubscribe = useBrainStore.subscribe((state) => {
    if (applying || state.urlReadOnly) return
    const result = queryOf(state)
    if ('error' in result) {
      const message = `the URL is no longer updated: ${result.error}`
      if (state.urlWriteError !== message) useBrainStore.setState({ urlWriteError: message })
      return
    }
    if (state.urlWriteError !== null) useBrainStore.setState({ urlWriteError: null })
    const next = result.query
    if (next === last) return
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
      const result = queryOf(useBrainStore.getState())
      last = 'query' in result ? result.query : null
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
