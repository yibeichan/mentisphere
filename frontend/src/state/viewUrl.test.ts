// SPDX-License-Identifier: Apache-2.0
import { describe, expect, it } from 'vitest'
import { idsWithSelection } from '@/store/brainStore'
import { presetToView, viewToPreset } from './viewMapping'
import {
  DEFAULT_VIEW_STATE,
  MAX_IDS,
  decodeViewState,
  encodeViewState,
  overlayPathError,
  type ViewState,
} from './viewUrl'

const full: ViewState = {
  atlas: 'schaefer400-7',
  ids: ['schaefer400-7:LH_Vis_1', 'hcpmmp:L_V1.a', 'dkt:ctx-lh-insula', 'proxy:basal-ganglia'],
  surface: 'veryinflated',
  view: 'medial',
  hemi: 'left',
  overlay: 'results/run-1/zmap.pscalar.nii',
  opacity: 0.35,
}

describe('round trip', () => {
  it('is the identity for a full state', () => {
    const { state, errors } = decodeViewState(encodeViewState(full))
    expect(errors).toEqual([])
    expect(state).toEqual(full)
  })

  it('is the identity for the default state', () => {
    const { state, errors } = decodeViewState(encodeViewState(DEFAULT_VIEW_STATE))
    expect(errors).toEqual([])
    expect(state).toEqual(DEFAULT_VIEW_STATE)
  })

  it('keeps ids with dots, underscores and dashes', () => {
    const ids = ['a:b.c', 'a:b_c', 'a:b-c', 'atlas-1_x:L.V1_a-2']
    const { state, errors } = decodeViewState(encodeViewState({ ids }))
    expect(errors).toEqual([])
    expect(state.ids).toEqual(ids)
  })

  it('accepts a leading question mark and writes the version', () => {
    expect(encodeViewState({})).toBe('v=1')
    expect(decodeViewState('?' + encodeViewState(full)).state).toEqual(full)
  })

  it('round-trips every opacity step', () => {
    for (const opacity of [0, 0.05, 0.5, 0.999, 1]) {
      expect(decodeViewState(encodeViewState({ opacity })).state.opacity).toBe(opacity)
    }
  })
})

describe('overlay paths', () => {
  const bad: Array<[string, string]> = [
    ['absolute', '/etc/passwd'],
    ['home', '~/data/x.nii'],
    ['parent', '../secret.nii'],
    ['nested parent', 'a/../../b.nii'],
    ['backslash', 'a\\b.nii'],
    ['windows drive', 'C:/x.nii'],
    ['file scheme', 'file:///etc/passwd'],
    ['http scheme', 'https://example.org/x.nii'],
    ['data scheme', 'data:text/plain,hi'],
    ['NUL', 'a\0b.nii'],
    ['empty segment', 'a//b.nii'],
    ['leading dash', '-rf/x.nii'],
    ['leading dash in a later segment', 'a/--help/x.nii'],
    ['dot segment', './a.nii'],
    ['empty', ''],
    ['trailing dot in segment', 'a./b.nii'],
    ['dots-only segment', 'a/.../b'],
    ['leading dot', '.hidden/x.nii'],
    ['leading space', ' a/x.nii'],
    ['trailing space', 'a /x.nii'],
    ['colon after first segment', 'a/b:c.nii'],
    ['bidi override', 'a\u202eb.nii'],
    ['C1 control', 'a\u0085b.nii'],
    ['lookalike dots', 'a\u2024\u2024/b'],
    ['fullwidth slash', '..\uff0fx'],
    ['replacement char', '\ufffd.nii'],
    ['device name', 'CON'],
    ['device name lowercase with extension', 'a/nul.txt'],
    ['device name COM1', 'COM1.tsv'],
    ['device name LPT9 with trailing space', 'lpt9 .x'],
    ['device name AUX nested', 'run/AUX.nii'],
  ]

  it.each(bad)('rejects %s', (_name, path) => {
    expect(overlayPathError(path)).not.toBeNull()
    const query = new URLSearchParams({ overlay: path }).toString()
    const { state, errors } = decodeViewState(query)
    expect(state.overlay).toBeNull()
    expect(errors.map((e) => e.param)).toContain('overlay')
  })

  it('rejects a NUL that arrives percent-encoded in the query', () => {
    const { state, errors } = decodeViewState('overlay=a%00b.nii')
    expect(state.overlay).toBeNull()
    expect(errors).toHaveLength(1)
  })

  it('accepts plain relative paths', () => {
    for (const path of ['x.nii', 'a/b/c.dscalar.nii', 'run 1/z_map-2.tsv']) {
      expect(overlayPathError(path)).toBeNull()
      expect(decodeViewState(encodeViewState({ overlay: path })).state.overlay).toBe(path)
    }
  })
})

describe('opacity', () => {
  it('clamps values above 1', () => {
    const { state, errors } = decodeViewState('opacity=7')
    expect(state.opacity).toBe(1)
    expect(errors.map((e) => e.param)).toEqual(['opacity'])
  })

  it.each(['abc', 'NaN', 'Infinity', '', '0.5.5'])('falls back to default for %j', (raw) => {
    const { state, errors } = decodeViewState('opacity=' + encodeURIComponent(raw))
    expect(state.opacity).toBe(DEFAULT_VIEW_STATE.opacity)
    expect(errors.map((e) => e.param)).toEqual(['opacity'])
  })

  it('accepts the bounds', () => {
    expect(decodeViewState('opacity=0').state.opacity).toBe(0)
    expect(decodeViewState('opacity=1').errors).toEqual([])
  })
})

describe('version and unknown parameters', () => {
  it('reports a newer version but still reads the fields it knows', () => {
    const { state, errors } = decodeViewState('v=2&surface=inflated&view=superior')
    expect(errors.map((e) => e.param)).toEqual(['v'])
    expect(state.view).toBe('superior')
  })

  it('reports an invalid version', () => {
    expect(decodeViewState('v=abc').errors.map((e) => e.param)).toEqual(['v'])
    expect(decodeViewState('v=-1').errors.map((e) => e.param)).toEqual(['v'])
  })

  it('accepts a missing version', () => {
    expect(decodeViewState('view=superior').errors).toEqual([])
  })

  it('ignores and reports unknown parameters', () => {
    const { state, errors } = decodeViewState('v=1&color=red&view=posterior&utm_source=x')
    expect(state.view).toBe('posterior')
    expect(errors.map((e) => e.param).sort()).toEqual(['color', 'utm_source'])
  })

  it('uses the first of a repeated parameter and reports it', () => {
    const { state, errors } = decodeViewState('view=superior&view=inferior')
    expect(state.view).toBe('superior')
    expect(errors.map((e) => e.param)).toEqual(['view'])
  })
})

describe('invalid values fall back without throwing', () => {
  it.each([
    ['surface=pial', 'surface'],
    ['view=diagonal', 'view'],
    ['hemi=middle', 'hemi'],
    ['atlas=a%20b', 'atlas'],
    ['atlas=', 'atlas'],
    ['ids=nocolon', 'ids'],
    ['ids=a:b,,a:c', 'ids'],
    ['ids=a:b%2Fc', 'ids'],
    ['ids=a:.hidden', 'ids'],
  ])('%s', (query, param) => {
    const { state, errors } = decodeViewState(query)
    expect(errors.map((e) => e.param)).toContain(param)
    expect(state.surface).toBe(DEFAULT_VIEW_STATE.surface)
    expect(state.view).toBe(DEFAULT_VIEW_STATE.view)
  })

  it('keeps the valid ids next to an invalid one and drops duplicates', () => {
    const { state, errors } = decodeViewState('ids=a:b,bad,a:b,a:c')
    expect(state.ids).toEqual(['a:b', 'a:c'])
    expect(errors).toHaveLength(1)
  })

  it('does not throw on garbage', () => {
    expect(() => decodeViewState('%%%&=&&=x&ids=%E0%A4%A')).not.toThrow()
  })
})

describe('proxy viewer mapping', () => {
  it('maps every preset the proxy viewer offers back to itself', () => {
    for (const preset of ['free', 'left', 'right', 'superior', 'anterior', 'posterior'] as const) {
      const { view, hemi } = presetToView(preset)
      expect(viewToPreset(view, hemi)).toBe(preset)
    }
  })

  it('falls back to free for views the proxy viewer cannot show', () => {
    expect(viewToPreset('medial', 'left')).toBe('free')
    expect(viewToPreset('inferior', 'both')).toBe('free')
  })
})

describe('raw percent-encoded overlay queries', () => {
  it.each(['overlay=%2e%2e/x.nii', 'overlay=..%2fx', 'overlay=%252e%252e/x', 'overlay=a%2e%2e/x', 'overlay=%FF.nii'])(
    'rejects %s',
    (query) => {
      const { state, errors } = decodeViewState(query)
      expect(state.overlay).toBeNull()
      expect(errors.map((e) => e.param)).toEqual(['overlay'])
    },
  )

  it('does not reject device-name prefixes that are ordinary names', () => {
    for (const path of ['CONSOLE.tsv', 'a/null.txt', 'COM10.nii', 'com.nii']) {
      expect(overlayPathError(path)).toBeNull()
    }
  })
})

describe('opacity number syntax', () => {
  it.each([
    ['1e-05', 0.00001],
    ['1E-5', 0.00001],
    ['5e-1', 0.5],
    ['.5', 0.5],
    ['1.', 1],
    ['0.0', 0],
    ['-0', 0],
  ])('accepts %s', (raw, expected) => {
    const { state, errors } = decodeViewState(`opacity=${raw}`)
    expect(errors).toEqual([])
    expect(state.opacity).toBe(expected)
  })

  it('clamps out-of-range values to [0, 1] and reports them', () => {
    expect(decodeViewState('opacity=-0.5')).toMatchObject({ state: { opacity: 0 }, errors: [{ param: 'opacity' }] })
    expect(decodeViewState('opacity=1.5e0')).toMatchObject({ state: { opacity: 1 }, errors: [{ param: 'opacity' }] })
    expect(decodeViewState('opacity=2e3')).toMatchObject({ state: { opacity: 1 }, errors: [{ param: 'opacity' }] })
  })

  it.each(['NaN', 'Infinity', '-Infinity', '0x1', '', '1e400', 'e5', '1e', '0.5.5', '1,5'])('rejects %j', (raw) => {
    const { state, errors } = decodeViewState('opacity=' + encodeURIComponent(raw))
    expect(state.opacity).toBe(DEFAULT_VIEW_STATE.opacity)
    expect(errors.map((e) => e.param)).toEqual(['opacity'])
  })

  it('encodes fixed-point with at most 3 decimals', () => {
    expect(encodeViewState({ opacity: 1e-7 })).toBe('v=1&opacity=0')
    expect(encodeViewState({ opacity: 0.00049 })).toBe('v=1&opacity=0')
    expect(encodeViewState({ opacity: 0.1234 })).toBe('v=1&opacity=0.123')
    expect(encodeViewState({ opacity: 0.5 })).toBe('v=1&opacity=0.5')
    expect(encodeViewState({ opacity: 0.9996 })).toBe('v=1')
  })

  it('output of the encoder always decodes without error', () => {
    for (const opacity of [0, 1e-7, 0.001, 0.3333333, 0.99949, 1]) {
      const { errors } = decodeViewState(encodeViewState({ opacity }))
      expect(errors).toEqual([])
    }
  })
})

describe('encoder validation', () => {
  it.each([
    [{ ids: ['a:b,c'] }],
    [{ ids: ['nocolon'] }],
    [{ ids: ['_x:y'] }],
    [{ ids: ['a:.hidden'] }],
    [{ atlas: 'a b' }],
    [{ overlay: 'a%b' }],
    [{ overlay: '../x' }],
    [{ overlay: '/abs' }],
    [{ opacity: NaN }],
    [{ opacity: Infinity }],
    [{ opacity: 2 }],
    [{ opacity: -0.1 }],
    [{ surface: 'pial' as never }],
    [{ view: 'up' as never }],
    [{ hemi: 'mid' as never }],
  ])('throws for %j', (state) => {
    expect(() => encodeViewState(state)).toThrow()
  })
})

describe('unknown parameters and read-only versions', () => {
  it('returns unknown parameters in order and keeps them on encode', () => {
    const decoded = decodeViewState('v=1&foo=1&view=posterior&bar=a%20b&foo=2')
    expect(decoded.unknown).toEqual(['foo=1', 'bar=a%20b', 'foo=2'])
    const again = decodeViewState(encodeViewState(decoded.state, decoded.unknown))
    expect(again.state).toEqual(decoded.state)
    expect(again.unknown).toEqual(decoded.unknown)
  })

  it('does not preserve a known parameter name passed as unknown', () => {
    expect(encodeViewState({}, ['view=superior', '%76iew=posterior'])).toBe('v=1')
  })

  it('marks only a newer version as read-only', () => {
    expect(decodeViewState('v=2').readOnly).toBe(true)
    expect(decodeViewState('v=99&view=superior').readOnly).toBe(true)
    expect(decodeViewState('v=1').readOnly).toBe(false)
    expect(decodeViewState('v=0').readOnly).toBe(false)
    expect(decodeViewState('v=abc').readOnly).toBe(false)
    expect(decodeViewState('').readOnly).toBe(false)
  })
})

describe('idsWithSelection', () => {
  it('drops the previous selection when the new id is already listed', () => {
    expect(idsWithSelection(['proxy:amygdala', 'hcpmmp:L_V1', 'proxy:thalamus'], 'amygdala', 'thalamus')).toEqual([
      'hcpmmp:L_V1',
      'proxy:thalamus',
    ])
  })

  it('replaces the last id instead of appending at the id cap', () => {
    const ids = Array.from({ length: MAX_IDS }, (_, i) => `a:x${i}`)
    const next = idsWithSelection(ids, null, 'hippocampus')
    expect(next).toHaveLength(MAX_IDS)
    expect(next[MAX_IDS - 1]).toBe('proxy:hippocampus')
    expect(next.slice(0, MAX_IDS - 1)).toEqual(ids.slice(0, MAX_IDS - 1))
    expect(() => encodeViewState({ ids: next })).not.toThrow()
  })

  it('appends when nothing was selected, keeping other ids and their order', () => {
    expect(idsWithSelection(['a:x', 'b:y'], null, 'hippocampus')).toEqual(['a:x', 'b:y', 'proxy:hippocampus'])
  })

  it('replaces the previous selection in place', () => {
    expect(idsWithSelection(['proxy:amygdala', 'a:x'], 'amygdala', 'hippocampus')).toEqual([
      'proxy:hippocampus',
      'a:x',
    ])
  })

  it('removes only the previous selection on deselect', () => {
    expect(idsWithSelection(['a:x', 'proxy:amygdala', 'proxy:insula'], 'amygdala', null)).toEqual(['a:x', 'proxy:insula'])
  })
})

describe('raw preservation of unknown parameters', () => {
  it('keeps the original text, not a re-encoding of the decoded value', () => {
    const decoded = decodeViewState('foo=%FF&b+c=x%2By&view=posterior&%76iew=x')
    expect(decoded.unknown).toEqual(['foo=%FF', 'b+c=x%2By'])
    expect(encodeViewState(decoded.state, decoded.unknown)).toBe('v=1&view=posterior&foo=%FF&b+c=x%2By')
  })

  it('does not treat an escaped known name as unknown', () => {
    expect(decodeViewState('%76iew=superior').unknown).toEqual([])
  })
})
