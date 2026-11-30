import { describe, expect, it } from 'vitest'
import { presetToView, viewToPreset } from './viewMapping'
import {
  DEFAULT_VIEW_STATE,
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
    ['percent-encoded dots', '%2e%2e/x.nii'],
    ['empty segment', 'a//b.nii'],
    ['dot segment', './a.nii'],
    ['empty', ''],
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

  it.each(['-0.5', 'abc', 'NaN', 'Infinity', '1e3', '', '0.5.5'])('falls back to default for %j', (raw) => {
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
