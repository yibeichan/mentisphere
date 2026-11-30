// SPDX-License-Identifier: Apache-2.0
import { describe, expect, it } from 'vitest'
import { viewDirection } from './viewDirection'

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
