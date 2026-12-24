// SPDX-License-Identifier: Apache-2.0
import { describe, expect, it } from 'vitest'
import { matchesSearch } from './regionSearch'

describe('matchesSearch', () => {
  const region = { id: 'schaefer100-7:LH_Cont_PFCl_1', name: 'control, lateral prefrontal cortex 1 (L)' }

  it('finds a region by its full words, its label, and its label typed with spaces', () => {
    for (const query of ['lateral prefrontal', 'Cont_PFCl_1', 'cont pfcl 1', ' LH Cont ']) {
      expect(matchesSearch(region, query)).toBe(true)
    }
  })

  it('does not match other text or an empty query', () => {
    for (const query of ['visual', 'PFCl 2', '', '  ']) expect(matchesSearch(region, query)).toBe(false)
  })
})
