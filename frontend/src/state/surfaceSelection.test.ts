// SPDX-License-Identifier: Apache-2.0
import { beforeEach, describe, expect, it } from 'vitest'
import { selectedIndices, parseTable } from '@/data/surfaceData'
import { useBrainStore } from '@/store/brainStore'
import { queryOf } from './urlSync'
import { idsOfAtlas, idsWithAtlasSelection } from './surfaceSelection'
import { MAX_IDS } from './viewUrl'

const table = parseTable(
  [
    { index: 1, label: 'L_1', id: 'demo:L_1', name: 'a', hemisphere: 'L', color: '#e6194b' },
    { index: 9, label: 'R_1', id: 'demo:R_1', name: 'b', hemisphere: 'R', color: '#4363d8' },
  ],
  'demo',
)

describe('idsWithAtlasSelection', () => {
  it('replaces the ids of the atlas and keeps the others', () => {
    expect(idsWithAtlasSelection(['demo:L_1', 'proxy:amygdala'], 'demo', 'demo:R_1')).toEqual(['proxy:amygdala', 'demo:R_1'])
  })

  it('clears only the ids of the atlas', () => {
    expect(idsWithAtlasSelection(['demo:L_1', 'proxy:amygdala', 'demo:R_1'], 'demo', null)).toEqual(['proxy:amygdala'])
  })

  it('does not treat a longer atlas key with the same prefix as the atlas', () => {
    expect(idsWithAtlasSelection(['demo-sub:blob_1'], 'demo', 'demo:L_1')).toEqual(['demo-sub:blob_1', 'demo:L_1'])
    expect(idsOfAtlas(['demo-sub:blob_1', 'demo:L_1'], 'demo')).toEqual(['demo:L_1'])
  })

  it('keeps the new id inside the cap', () => {
    const many = Array.from({ length: MAX_IDS }, (_, i) => `other:r${i}`)
    const next = idsWithAtlasSelection(many, 'demo', 'demo:L_1')
    expect(next).toHaveLength(MAX_IDS)
    expect(next[next.length - 1]).toBe('demo:L_1')
  })
})

describe('URL-driven selection', () => {
  beforeEach(() => useBrainStore.getState().applyUrl(''))

  it('a URL selects the label indices that are highlighted, in the right hemisphere', () => {
    useBrainStore.getState().applyUrl('?v=1&atlas=demo&ids=demo:R_1&hemi=right&surface=midthickness&view=medial')
    const state = useBrainStore.getState()
    expect(state).toMatchObject({ atlas: 'demo', hemi: 'right', surface: 'midthickness', view: 'medial' })
    expect(Array.from(selectedIndices(state.ids, table))).toEqual([9])
  })

  it('a click writes the region, atlas, surface, hemi and view back to the URL', () => {
    const store = useBrainStore.getState()
    store.setAtlas('demo')
    store.setSurface('midthickness')
    store.setHemi('left')
    store.setView('medial')
    store.selectAtlasRegion('demo', 'demo:L_1')
    const result = queryOf(useBrainStore.getState())
    if (!('query' in result)) throw new Error(result.error)
    const params = Object.fromEntries(new URLSearchParams(result.query))
    expect(params).toEqual({ v: '1', atlas: 'demo', ids: 'demo:L_1', surface: 'midthickness', view: 'medial', hemi: 'left' })
  })
})
