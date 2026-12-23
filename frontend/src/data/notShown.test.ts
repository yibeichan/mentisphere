// SPDX-License-Identifier: Apache-2.0
import { describe, expect, it } from 'vitest'
import { surfaceHemisInSight } from '@/components/BrainViewer/viewDirection'
import { idsNotShown } from './notShown'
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
    const problems = idsNotShown(['a:L_1', 'a:R_1', 'b:X'], table, hemis, ['L'])
    expect(problems).toHaveLength(2)
    expect(problems[0]).toContain('a:R_1 is not in sight in this view: pass --hemi right')
    expect(problems[1]).toContain('b:X is not a region')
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
