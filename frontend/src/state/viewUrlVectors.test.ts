// SPDX-License-Identifier: Apache-2.0
// State-to-URL vectors shared with the Python encoder (menti/tests/test_viewurl.py).
import { describe, expect, it } from 'vitest'
import vectors from '../../../docs/url-state-vectors.json'
import { DEFAULT_VIEW_STATE, decodeViewState, encodeViewState, type ViewState } from './viewUrl'

interface EncodeCase {
  name: string
  state: Partial<ViewState>
  query: string
}
interface RejectCase {
  name: string
  state: Partial<ViewState>
}

const encodeCases = vectors.encode as EncodeCase[]
const rejectCases = vectors.reject as RejectCase[]

describe('shared URL vectors', () => {
  it('has cases', () => {
    expect(encodeCases.length).toBeGreaterThanOrEqual(15)
    expect(rejectCases.length).toBeGreaterThanOrEqual(30)
  })

  it.each(encodeCases)('encodes $name', ({ state, query }) => {
    expect(encodeViewState(state)).toBe(query)
  })

  it.each(encodeCases)('decodes $name back to the full state', ({ state, query }) => {
    const decoded = decodeViewState(query)
    expect(decoded.errors).toEqual([])
    const expected: ViewState = { ...DEFAULT_VIEW_STATE, ...state }
    // Opacity is stored to 3 decimals in the link.
    expected.opacity = Number(expected.opacity.toFixed(3))
    expect(decoded.state).toEqual(expected)
  })

  it.each(rejectCases)('refuses $name', ({ state }) => {
    expect(() => encodeViewState(state)).toThrow()
  })
})
