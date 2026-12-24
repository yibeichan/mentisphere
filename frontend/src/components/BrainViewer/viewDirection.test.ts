// SPDX-License-Identifier: Apache-2.0
import { describe, expect, it } from 'vitest'
import { isRegionVisible, viewDirection, visibleHemis } from './viewDirection'

describe('viewDirection', () => {
  it('looks at a single hemisphere from its outer side for lateral and from the inner side for medial', () => {
    expect(viewDirection('lateral', 'left')).toEqual([-1, 0, 0])
    expect(viewDirection('lateral', 'right')).toEqual([1, 0, 0])
    expect(viewDirection('medial', 'left')).toEqual([1, 0, 0])
    expect(viewDirection('medial', 'right')).toEqual([-1, 0, 0])
  })

  it('uses the axes of RAS space for the other views and never looks exactly along z', () => {
    expect(viewDirection('anterior', 'both')).toEqual([0, 1, 0])
    expect(viewDirection('posterior', 'both')).toEqual([0, -1, 0])
    const top = viewDirection('superior', 'both')
    const bottom = viewDirection('inferior', 'both')
    expect(top[2]).toBe(1)
    expect(bottom[2]).toBe(-1)
    expect(top[1]).not.toBe(0)
    expect(bottom[1]).not.toBe(0)
  })
})

describe('visibleHemis', () => {
  it('draws what hemi says, except medial with both hemispheres hides the near (right) one', () => {
    expect(visibleHemis('lateral', 'both')).toEqual(['L', 'R'])
    expect(visibleHemis('superior', 'both')).toEqual(['L', 'R'])
    expect(visibleHemis('medial', 'both')).toEqual(['L'])
    expect(visibleHemis('medial', 'left')).toEqual(['L'])
    expect(visibleHemis('medial', 'right')).toEqual(['R'])
    expect(visibleHemis('lateral', 'left')).toEqual(['L'])
  })

  it('keeps the camera on the side opposite the drawn hemisphere in a medial view', () => {
    for (const hemi of ['left', 'right', 'both'] as const) {
      const [x] = viewDirection('medial', hemi)
      const [drawn] = visibleHemis('medial', hemi)
      expect(Math.sign(x)).toBe(drawn === 'L' ? 1 : -1)
    }
  })
})

describe('isRegionVisible', () => {
  it('follows the drawn hemispheres, and always draws a region without one', () => {
    expect(isRegionVisible('L', 'lateral', 'left')).toBe(true)
    expect(isRegionVisible('R', 'lateral', 'left')).toBe(false)
    expect(isRegionVisible('R', 'lateral', 'both')).toBe(true)
    expect(isRegionVisible('R', 'medial', 'both')).toBe(false)
    for (const hemi of ['left', 'right', 'both'] as const) expect(isRegionVisible(null, 'medial', hemi)).toBe(true)
  })
})
