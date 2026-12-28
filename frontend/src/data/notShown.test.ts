// SPDX-License-Identifier: Apache-2.0
import { describe, expect, it } from 'vitest'
import { surfaceHemisInSight } from '@/components/BrainViewer/viewDirection'
import { idsNotShown, meshIdsNotShown } from './notShown'
import { parseTable } from './surfaceData'

const table = parseTable(
  [
    { index: 1, label: 'L_1', id: 'a:L_1', name: 'one', hemisphere: 'L', color: '#112233' },
    { index: 2, label: 'R_1', id: 'a:R_1', name: 'two', hemisphere: 'R', color: '#112234' },
  ],
  'a',
)
const hemis = { L: { labels: Int32Array.from([0, 1]) }, R: { labels: Int32Array.from([2, 0]) } }

describe('idsNotShown', () => {
  it('is empty when every id is on a drawn hemisphere', () => {
    expect(idsNotShown(['a:L_1', 'a:R_1'], table, hemis, ['L', 'R'])).toEqual([])
  })

  it('names an id on a hidden hemisphere and an id the atlas does not have', () => {
    const problems = idsNotShown(['a:R_1', 'b:X'], table, hemis, ['L'])
    expect(problems).toHaveLength(2)
    expect(problems[0]).toContain('b:X is not a region')
    expect(problems[1]).toContain('a:R_1 is not in sight in this view: pass --hemi right')
  })
})

describe('surfaceHemisInSight', () => {
  it('leaves out the left hemisphere behind the right one in a lateral view of both', () => {
    expect(surfaceHemisInSight('lateral', 'both')).toEqual(['R'])
    expect(idsNotShown(['a:L_1'], table, hemis, surfaceHemisInSight('lateral', 'both'))[0]).toContain('pass --hemi left')
  })

  it('keeps every drawn hemisphere in the other views', () => {
    for (const view of ['superior', 'inferior', 'anterior', 'posterior'] as const) {
      expect(surfaceHemisInSight(view, 'both')).toEqual(['L', 'R'])
    }
    expect(surfaceHemisInSight('medial', 'both')).toEqual(['L'])
    expect(surfaceHemisInSight('lateral', 'left')).toEqual(['L'])
  })
})

describe('idsNotShown with ids on both hemispheres', () => {
  it('suggests one way that shows them all, not one hemisphere after the other', () => {
    for (const inSight of [['R'], ['L']] as const) {
      const problems = idsNotShown(['a:L_1', 'a:R_1'], table, hemis, inSight)
      expect(problems).toHaveLength(1)
      expect(problems[0]).toContain('--view superior')
      expect(problems[0]).not.toMatch(/pass --hemi/)
    }
  })

  it('says nothing when both are in sight', () => {
    expect(idsNotShown(['a:L_1', 'a:R_1'], table, hemis, surfaceHemisInSight('superior', 'both'))).toEqual([])
  })

  it('names a vertexless region', () => {
    const none = { L: { labels: Int32Array.from([0]) }, R: { labels: Int32Array.from([0]) } }
    expect(idsNotShown(['a:L_1'], table, none, ['L'])[0]).toContain('has no vertex on the drawn surface')
  })
})

describe('meshIdsNotShown', () => {
  const meshes = parseTable(
    [
      { index: 1, label: 'a-lh', id: 'v:a-lh', name: 'a (L)', hemisphere: 'L', color: '#112233' },
      { index: 2, label: 'a-rh', id: 'v:a-rh', name: 'a (R)', hemisphere: 'R', color: '#112234' },
      { index: 3, label: 'mid', id: 'v:mid', name: 'mid', hemisphere: null, color: '#112235' },
    ],
    'v',
  )

  it('is empty for regions of a drawn hemisphere and for a region without one', () => {
    expect(meshIdsNotShown(['v:a-lh', 'v:a-rh', 'v:mid'], meshes, ['L', 'R'])).toEqual([])
    expect(meshIdsNotShown(['v:mid'], meshes, ['L'])).toEqual([])
    expect(meshIdsNotShown(['v:mid'], meshes, ['R'])).toEqual([])
  })

  it('names a region of a hemisphere that is not drawn and an id the atlas does not have', () => {
    expect(meshIdsNotShown(['v:a-rh'], meshes, ['L'])[0]).toContain('v:a-rh is not in sight in this view: pass --hemi right')
    expect(meshIdsNotShown(['v:other'], meshes, ['L', 'R'])[0]).toContain('is not a region of the drawn atlas')
  })
})
