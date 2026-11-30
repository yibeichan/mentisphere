// SPDX-License-Identifier: Apache-2.0
import { Color } from 'three'
import { describe, expect, it } from 'vitest'
import {
  applyHighlight,
  chooseAtlas,
  DataError,
  NEUTRAL_COLOR,
  nearestVertex,
  paintLabels,
  parseCatalog,
  parseLabels,
  parseManifest,
  parseTable,
  selectedIndices,
  type Catalog,
} from './surfaceData'

const TABLE_JSON = [
  { index: 1, label: 'L_1', id: 'demo:L_1', name: 'Demo parcel 1 (L)', hemisphere: 'L', color: '#e6194b' },
  { index: 2, label: 'L_2', id: 'demo:L_2', name: 'Demo parcel 2 (L)', hemisphere: 'L', color: '#3cb44b' },
  { index: 9, label: 'R_1', id: 'demo:R_1', name: 'Demo parcel 1 (R)', hemisphere: 'R', color: '#4363d8' },
  { index: 10, label: 'R_2', id: 'demo:R_2', name: 'Demo parcel 2 (R)', hemisphere: 'R', color: '#f58231' },
]
const table = parseTable(TABLE_JSON, 'demo')

function int32le(values: number[]): ArrayBuffer {
  const buffer = new ArrayBuffer(values.length * 4)
  const view = new DataView(buffer)
  values.forEach((value, i) => view.setInt32(i * 4, value, true))
  return buffer
}

function linear(hex: string): [number, number, number] {
  const c = new Color(hex)
  return [c.r, c.g, c.b]
}

function rgbAt(colors: Float32Array, vertex: number): number[] {
  return Array.from(colors.slice(vertex * 3, vertex * 3 + 3))
}

describe('parseLabels', () => {
  it('reads int32 little-endian values, one per vertex', () => {
    expect(Array.from(parseLabels(int32le([0, 1, 2, 1]), 4, 'L', table))).toEqual([0, 1, 2, 1])
  })

  it('refuses a label file one value too short or too long (off by one)', () => {
    expect(() => parseLabels(int32le([1, 2, 1]), 4, 'L', table)).toThrow(/3 values but the L surface has 4 vertices/)
    expect(() => parseLabels(int32le([1, 2, 1, 2, 1]), 4, 'L', table)).toThrow(/5 values but the L surface has 4 vertices/)
  })

  it('refuses a file that is not a whole number of int32 values', () => {
    expect(() => parseLabels(new ArrayBuffer(15), 4, 'L', table)).toThrow(DataError)
  })

  it('refuses big-endian data instead of reading wrong labels', () => {
    const be = new ArrayBuffer(8)
    new DataView(be).setInt32(0, 1, false)
    new DataView(be).setInt32(4, 2, false)
    expect(() => parseLabels(be, 2, 'L', table)).toThrow(/not in the atlas table/)
  })

  it('refuses a right-hemisphere label in the left file and the reverse (wrong hemisphere)', () => {
    expect(() => parseLabels(int32le([1, 9]), 2, 'L', table)).toThrow(/label 9 \(demo:R_1\) belongs to the R hemisphere/)
    expect(() => parseLabels(int32le([9, 1]), 2, 'R', table)).toThrow(/label 1 \(demo:L_1\) belongs to the L hemisphere/)
    expect(Array.from(parseLabels(int32le([9, 10, 0]), 3, 'R', table))).toEqual([9, 10, 0])
  })

  it('refuses a label that is not in the table', () => {
    expect(() => parseLabels(int32le([1, 99]), 2, 'L', table)).toThrow(/label 99 is not in the atlas table/)
  })
})

describe('paintLabels', () => {
  it('colors each vertex by its own label and unlabeled vertices neutral gray', () => {
    const labels = Int32Array.from([0, 1, 2, 1, 10])
    const colors = paintLabels(labels, table)
    expect(rgbAt(colors, 0)).toEqual(linear(NEUTRAL_COLOR).map((v) => Math.fround(v)))
    expect(rgbAt(colors, 1)).toEqual(linear('#e6194b').map((v) => Math.fround(v)))
    expect(rgbAt(colors, 2)).toEqual(linear('#3cb44b').map((v) => Math.fround(v)))
    expect(rgbAt(colors, 3)).toEqual(rgbAt(colors, 1))
    expect(rgbAt(colors, 4)).toEqual(linear('#f58231').map((v) => Math.fround(v)))
    expect(rgbAt(colors, 1)).not.toEqual(rgbAt(colors, 2))
  })

  it('maps a label by its table index, not by its position in the table', () => {
    // Index 9 is the third row of the table: a position-based lookup would color it with row 9 (missing).
    const colors = paintLabels(Int32Array.from([9]), table)
    expect(rgbAt(colors, 0)).toEqual(linear('#4363d8').map((v) => Math.fround(v)))
  })

  it('refuses an output array of the wrong size', () => {
    expect(() => paintLabels(Int32Array.from([1, 2]), table, new Float32Array(5))).toThrow(DataError)
  })
})

describe('applyHighlight', () => {
  const labels = Int32Array.from([1, 2, 0])
  const base = paintLabels(labels, table)

  it('copies the base colors when nothing is selected', () => {
    const out = new Float32Array(9)
    applyHighlight(base, labels, new Set(), out)
    expect(Array.from(out)).toEqual(Array.from(base))
  })

  it('keeps the selected label at full color and fades the others, in place', () => {
    const out = new Float32Array(9)
    applyHighlight(base, labels, new Set([2]), out)
    expect(rgbAt(out, 1)).toEqual(rgbAt(base, 1))
    expect(rgbAt(out, 0)).not.toEqual(rgbAt(base, 0))
    expect(rgbAt(out, 2)).not.toEqual(rgbAt(base, 2))
    // The base array is never modified.
    expect(rgbAt(base, 0)).toEqual(linear('#e6194b').map((v) => Math.fround(v)))
  })
})

describe('selectedIndices', () => {
  it('turns region ids into label indices and ignores ids of other atlases or unknown ids', () => {
    expect(Array.from(selectedIndices(['demo:R_2', 'other:R_1', 'demo:nope', 'demo:L_1'], table)).sort()).toEqual([1, 10])
  })
})

describe('nearestVertex', () => {
  it('returns the triangle corner closest to the hit point', () => {
    const positions = [0, 0, 0, 10, 0, 0, 0, 10, 0, 50, 50, 50]
    expect(nearestVertex(0, 1, 2, { x: 9, y: 1, z: 0 }, positions)).toBe(1)
    expect(nearestVertex(0, 1, 2, { x: 1, y: 8, z: 0 }, positions)).toBe(2)
    expect(nearestVertex(3, 1, 0, { x: 1, y: 1, z: 1 }, positions)).toBe(0)
  })
})

describe('parseTable', () => {
  it('refuses an id that is not <atlas>:<label>, a bad color, index 0 and duplicate indices', () => {
    const row = TABLE_JSON[0]
    expect(() => parseTable([{ ...row, id: 'x:L_1' }], 'demo')).toThrow(/id must be/)
    expect(() => parseTable([{ ...row, color: 'red' }], 'demo')).toThrow(/#rrggbb/)
    expect(() => parseTable([{ ...row, index: 0 }], 'demo')).toThrow(/nonzero/)
    expect(() => parseTable([row, { ...TABLE_JSON[1], index: 1 }], 'demo')).toThrow(/duplicate index/)
  })
})

describe('parseManifest and parseCatalog', () => {
  it('reads demo and refuses an incomplete or newer-layout folder', () => {
    expect(parseManifest({ layout_version: 0, demo: true, complete: true })).toEqual({ demo: true, complete: true })
    expect(() => parseManifest({ layout_version: 0, demo: true, complete: false })).toThrow(/incomplete/)
    expect(() => parseManifest({ layout_version: 1, demo: true, complete: true })).toThrow(/layout_version/)
  })

  it('refuses an atlas key that is not safe in a URL path', () => {
    const bad = { layout_version: 0, atlases: [{ key: '../x', name: 'x', kind: 'surface', template: 't' }], regions: [] }
    expect(() => parseCatalog(bad)).toThrow(/invalid key/)
    const badTemplate = { layout_version: 0, atlases: [{ key: 'a', name: 'x', kind: 'surface', template: '../t' }], regions: [] }
    expect(() => parseCatalog(badTemplate)).toThrow(/invalid template/)
  })
})

describe('chooseAtlas', () => {
  const catalog: Catalog = {
    atlases: [
      { key: 'vol', name: 'Vol', kind: 'volume', template: null, space: 's', citation: null, license: null },
      { key: 'a', name: 'A', kind: 'surface', template: 't', space: 's', citation: null, license: null },
      { key: 'b', name: 'B', kind: 'surface', template: 't', space: 's', citation: null, license: null },
    ],
    regions: [],
  }
  it('uses the requested surface atlas, else the first with a note', () => {
    expect(chooseAtlas(catalog, 'b')).toMatchObject({ atlas: { key: 'b' }, note: null })
    expect(chooseAtlas(catalog, null)).toMatchObject({ atlas: { key: 'a' }, note: null })
    expect(chooseAtlas(catalog, 'zzz').note).toMatch(/zzz is not in this data folder/)
    expect(chooseAtlas(catalog, 'vol').note).toMatch(/volume atlas/)
  })
})
