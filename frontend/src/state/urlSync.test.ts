// SPDX-License-Identifier: Apache-2.0
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { useBrainStore } from '@/store/brainStore'
import { MAX_IDS } from './viewUrl'
import { startUrlSync } from './urlSync'

describe('startUrlSync', () => {
  const replaceState = vi.fn()
  let stop: () => void

  beforeEach(() => {
    replaceState.mockClear()
    vi.stubGlobal('window', {
      location: { pathname: '/', search: '', hash: '' },
      history: { state: null, replaceState },
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
    })
    useBrainStore.setState({ ids: [], view: 'lateral', urlWriteError: null, urlReadOnly: false, urlUnknown: [] })
    stop = startUrlSync()
  })

  afterEach(() => {
    stop()
    vi.unstubAllGlobals()
  })

  it('writes nothing on start and writes a changed view', () => {
    expect(replaceState).not.toHaveBeenCalled()
    useBrainStore.setState({ view: 'superior' })
    expect(replaceState).toHaveBeenCalledWith(null, '', '/?v=1&view=superior')
  })

  it('reports in the store when the state cannot be encoded, and recovers', () => {
    const tooMany = Array.from({ length: MAX_IDS + 1 }, (_, i) => `a:x${i}`)
    useBrainStore.setState({ ids: tooMany })
    expect(replaceState).not.toHaveBeenCalled()
    expect(useBrainStore.getState().urlWriteError).toMatch(/no longer updated.*more than 500 ids/)

    useBrainStore.setState({ ids: ['a:x'] })
    expect(useBrainStore.getState().urlWriteError).toBeNull()
    expect(replaceState).toHaveBeenCalledTimes(1)
  })

  it('never writes while the URL is read-only', () => {
    useBrainStore.setState({ urlReadOnly: true, view: 'superior' })
    expect(replaceState).not.toHaveBeenCalled()
  })
})
