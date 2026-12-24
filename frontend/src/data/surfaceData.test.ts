// SPDX-License-Identifier: Apache-2.0
import { BufferAttribute, Color, InterleavedBuffer, InterleavedBufferAttribute } from 'three'
import { describe, expect, it } from 'vitest'
import {
  applyHighlight,
  BORDER_SHADE,
  borderVertices,
  checkHemisphereSide,
  chooseAtlas,
  crossCheckCatalog,
  DataError,
  drawableAtlases,
  shellTemplate,
  regionColor,
  NEUTRAL_COLOR,
  nearestVertex,
  paintLabels,
  liftToFloor,
  linearToOklab,
  oklabToLinear,
  OUTLINE_COLOR,
  outlineVertices,
  LIGHTNESS_FLOOR,
  LIGHTNESS_BASE,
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

describe('lightness floor', () => {
  const oklch = (rgb: [number, number, number]) => {
    const [L, a, b] = linearToOklab(rgb)
    return { L, C: Math.hypot(a, b), h: Math.atan2(b, a) }
  }

  const mapped = (L: number) => LIGHTNESS_BASE + (L * (LIGHTNESS_FLOOR - LIGHTNESS_BASE)) / LIGHTNESS_FLOOR

  it('maps a dark color by the compression formula and keeps its hue', () => {
    const dark = linear('#1a0a3a')
    const before = oklch(dark)
    expect(before.L).toBeLessThan(0.25)
    const lifted = liftToFloor(dark)
    const after = oklch(lifted)
    expect(after.L).toBeCloseTo(mapped(before.L), 4)
    expect(after.L).toBeGreaterThan(before.L)
    expect(after.L).toBeLessThan(LIGHTNESS_FLOOR)
    expect(after.h).toBeCloseTo(before.h, 3)
    expect(after.C).toBeGreaterThan(0)
    for (const v of lifted) {
      expect(v).toBeGreaterThanOrEqual(0)
      expect(v).toBeLessThanOrEqual(1)
    }
  })

  it('uses a floor of 0.55 and a base of 0.40', () => {
    expect(oklch(liftToFloor([0, 0, 0])).L).toBeCloseTo(0.4, 4)
    const nearFloor = oklch(liftToFloor(oklabToLinear([0.549, 0, 0]))).L
    expect(nearFloor).toBeCloseTo(0.4 + (0.549 * 0.15) / 0.55, 4)
    expect(nearFloor).toBeLessThan(0.55)
  })

  it('reduces chroma only when a saturated dark color would leave the sRGB gamut', () => {
    const blue = linear('#0000ff')
    const before = oklch(blue)
    const after = oklch(liftToFloor(blue))
    expect(after.L).toBeCloseTo(mapped(before.L), 4)
    expect(after.h).toBeCloseTo(before.h, 3)
    expect(after.C).toBeGreaterThan(0.2)
    expect(after.C).toBeLessThan(before.C - 0.01)
    const dull = linear('#1a0a3a')
    expect(oklch(liftToFloor(dull)).C).toBeCloseTo(oklch(dull).C, 4)
  })

  it('keeps the lightness order of two dark colors and does not make them equal', () => {
    const darker = liftToFloor(linear('#0a0a14'))
    const lighter = liftToFloor(linear('#33283f'))
    expect(oklch(darker).L).toBeLessThan(oklch(lighter).L)
    expect(oklch(lighter).L - oklch(darker).L).toBeGreaterThan(0.02)
  })

  it('returns a color at or above the floor unchanged', () => {
    const light = linear('#e6194b')
    expect(oklch(light).L).toBeGreaterThan(LIGHTNESS_FLOOR)
    expect(liftToFloor(light)).toBe(light)
  })

  it('maps black to a neutral gray at the base lightness', () => {
    const [r, g, b] = liftToFloor([0, 0, 0])
    expect(r).toBeCloseTo(g, 5)
    expect(g).toBeCloseTo(b, 5)
    expect(oklch([r, g, b]).L).toBeCloseTo(LIGHTNESS_BASE, 4)
  })

  it('paints a dark table color lifted, a light one as is, and label 0 neutral', () => {
    const dark = parseTable(
      [
        { index: 1, label: 'D', id: 'x:D', name: 'D', hemisphere: null, color: '#1a0a3a' },
        { index: 2, label: 'B', id: 'x:B', name: 'B', hemisphere: null, color: '#f0e68c' },
      ],
      'x',
    )
    const colors = paintLabels(Int32Array.from([0, 1, 2]), dark)
    expect(rgbAt(colors, 0)).toEqual(linear(NEUTRAL_COLOR).map((v) => Math.fround(v)))
    expect(rgbAt(colors, 1)).toEqual(liftToFloor(linear('#1a0a3a')).map((v) => Math.fround(v)))
    expect(oklch(rgbAt(colors, 1) as [number, number, number]).L).toBeGreaterThan(oklch(linear('#1a0a3a')).L)
    expect(rgbAt(colors, 2)).toEqual(linear('#f0e68c').map((v) => Math.fround(v)))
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
    expect(rgbAt(colors, 0)).toEqual(liftToFloor(linear('#4363d8')).map((v) => Math.fround(v)))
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
    const positions = new BufferAttribute(new Float32Array([0, 0, 0, 10, 0, 0, 0, 10, 0, 50, 50, 50]), 3)
    expect(nearestVertex(0, 1, 2, { x: 9, y: 1, z: 0 }, positions)).toBe(1)
    expect(nearestVertex(0, 1, 2, { x: 1, y: 8, z: 0 }, positions)).toBe(2)
    expect(nearestVertex(3, 1, 0, { x: 1, y: 1, z: 1 }, positions)).toBe(0)
  })

  it('reads interleaved positions (position and normal in one buffer) at the right vertex', () => {
    // Stride 6: x y z nx ny nz per vertex. Reading the raw array as packed xyz would take normals as positions.
    const data = new Float32Array([0, 0, 0, 0, 0, 1, 10, 0, 0, 0, 0, 1, 0, 10, 0, 0, 0, 1, 50, 50, 50, 0, 0, 1])
    const interleaved = new InterleavedBufferAttribute(new InterleavedBuffer(data, 6), 3, 0)
    expect(nearestVertex(2, 1, 3, { x: 50, y: 50, z: 50 }, interleaved)).toBe(3)
    expect(nearestVertex(0, 1, 2, { x: 9, y: 1, z: 0 }, interleaved)).toBe(1)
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
    expect(() => parseCatalog(bad)).toThrow(/key that is not valid/)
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
  it('uses the requested surface or volume atlas, else the first surface atlas with a note', () => {
    expect(chooseAtlas(catalog, 'b')).toMatchObject({ atlas: { key: 'b' }, note: null })
    expect(chooseAtlas(catalog, null)).toMatchObject({ atlas: { key: 'a' }, note: null })
    expect(chooseAtlas(catalog, 'zzz').note).toMatch(/zzz is not in this data folder/)
    expect(chooseAtlas(catalog, 'vol')).toMatchObject({ atlas: { key: 'vol' }, note: null })
  })

  it('lists surface and volume atlases, and takes the shell from a surface atlas in the same space', () => {
    expect(drawableAtlases(catalog).map((a) => a.key)).toEqual(['vol', 'a', 'b'])
    const volume = catalog.atlases[0]
    expect(shellTemplate(catalog, volume)).toBe('t')
    expect(shellTemplate(catalog, { ...volume, space: 'other' })).toBeNull()
    const unstated = { atlases: catalog.atlases.map((a) => ({ ...a, space: '' })), regions: [] }
    expect(shellTemplate(unstated, unstated.atlases[0])).toBeNull()
  })
})

describe('keys must be valid in a link', () => {
  it('refuses an atlas key with a dot, and region ids the URL grammar would drop', () => {
    const atlas = (key: string) => ({ key, name: 'x', kind: 'surface', template: 't' })
    expect(() => parseCatalog({ layout_version: 0, atlases: [atlas('a.b')], regions: [] })).toThrow(/not valid in a link/)
    const region = (label: string) => ({ id: `a:${label}`, atlas: 'a', label, index: 1, name: 'n', hemisphere: null })
    for (const label of ['has space', '_lead', 'a,b', 'a:b']) {
      expect(() => parseCatalog({ layout_version: 0, atlases: [atlas('a')], regions: [region(label)] }), label).toThrow(/not valid in a link/)
    }
    const row = { ...TABLE_JSON[0], label: 'has space', id: 'demo:has space' }
    expect(() => parseTable([row], 'demo')).toThrow(/not valid in a link/)
  })
})

describe('crossCheckCatalog', () => {
  const regions: Catalog['regions'] = TABLE_JSON.map((row) => ({ id: row.id, atlas: 'demo', label: row.label, index: row.index, name: row.name, hemisphere: row.hemisphere as 'L' | 'R' }))
  const catalog = (list: Catalog['regions']): Catalog => ({ atlases: [], regions: list })

  it('accepts a catalog that matches the table, ignoring other atlases', () => {
    const other = { id: 'x:a', atlas: 'x', label: 'a', index: 5, name: 'other', hemisphere: null }
    expect(() => crossCheckCatalog(catalog([...regions, other]), 'demo', table)).not.toThrow()
  })

  it('refuses a different name, hemisphere or index', () => {
    expect(() => crossCheckCatalog(catalog([{ ...regions[0], name: 'WRONG' }, ...regions.slice(1)]), 'demo', table)).toThrow(/disagree about demo:L_1/)
    expect(() => crossCheckCatalog(catalog([{ ...regions[0], hemisphere: 'R' }, ...regions.slice(1)]), 'demo', table)).toThrow(/disagree/)
    expect(() => crossCheckCatalog(catalog([{ ...regions[0], index: 77 }, ...regions.slice(1)]), 'demo', table)).toThrow(/disagree/)
  })

  it('refuses a region on one side only', () => {
    expect(() => crossCheckCatalog(catalog(regions.slice(1)), 'demo', table)).toThrow(/table.json has demo:L_1, which is not in catalog.json/)
    expect(() => crossCheckCatalog(catalog([...regions, { ...regions[0], id: 'demo:L_9', label: 'L_9' }]), 'demo', table)).toThrow(/catalog.json lists demo:L_9/)
  })
})

describe('checkHemisphereSide', () => {
  it('accepts left at negative x and right at positive x, and refuses the reverse', () => {
    expect(() => checkHemisphereSide('L', -30, 'f')).not.toThrow()
    expect(() => checkHemisphereSide('R', 30, 'f')).not.toThrow()
    expect(() => checkHemisphereSide('L', 30, 'f')).toThrow(/wrong side/)
    expect(() => checkHemisphereSide('R', -30, 'f')).toThrow(/wrong side/)
    expect(() => checkHemisphereSide('R', 0, 'f')).toThrow(/wrong side/)
  })
})

describe('borderVertices', () => {
  // A 2 x 3 grid of vertices, top row 0 1 2 and bottom row 3 4 5, cut into four triangles.
  const grid = [0, 3, 1, 1, 3, 4, 1, 4, 2, 2, 4, 5]
  const marked = (border: Uint8Array) => Array.from(border.keys()).filter((i) => border[i] === 1)

  it('marks only the larger-label side of an edge between two parcels', () => {
    // Parcel 1 on the left (vertices 0, 1, 3, 4), parcel 2 on the right (2, 5).
    const border = borderVertices(Int32Array.from([1, 1, 2, 1, 1, 2]), grid)
    expect(marked(border)).toEqual([2, 5])
  })

  it('is one-sided whichever way the labels are numbered', () => {
    // Same cut with the numbers swapped: now the left parcel has the larger label and gets the mark.
    const border = borderVertices(Int32Array.from([2, 2, 1, 2, 2, 1]), grid)
    expect(marked(border)).toEqual([1, 4])
  })

  it('marks nothing on a surface with one label', () => {
    expect(marked(borderVertices(Int32Array.from([2, 2, 2, 2, 2, 2]), grid))).toEqual([])
  })

  it('marks the labeled side of an edge to unlabeled vertices, never the unlabeled side', () => {
    const border = borderVertices(Int32Array.from([0, 0, 1, 0, 0, 1]), grid)
    expect(marked(border)).toEqual([2, 5])
  })

  it('leaves the inside of an unlabeled region unmarked', () => {
    expect(marked(borderVertices(Int32Array.from([0, 0, 0, 0, 0, 0]), grid))).toEqual([])
  })

  it('marks a vertex when only one of its triangles has a smaller neighboring label', () => {
    // Only vertex 2 differs, with the larger label: it is the only mark.
    const border = borderVertices(Int32Array.from([1, 1, 2, 1, 1, 1]), grid)
    expect(marked(border)).toEqual([2])
  })

  it('ignores a trailing partial triangle and handles an empty index list', () => {
    expect(marked(borderVertices(Int32Array.from([1, 2]), []))).toEqual([])
    expect(marked(borderVertices(Int32Array.from([1, 2, 3]), [0, 1]))).toEqual([])
  })

  it('is fast on a full-size hemisphere (32,492 vertices, 64,980 triangles)', () => {
    const n = 32492
    const labels = new Int32Array(n)
    for (let i = 0; i < n; i++) labels[i] = 1 + Math.floor(i / 160)
    const triangles = new Uint32Array(64980 * 3)
    for (let t = 0; t < 64980; t++) {
      const a = t % (n - 2)
      triangles.set([a, a + 1, a + 2], t * 3)
    }
    const start = performance.now()
    const border = borderVertices(labels, triangles)
    expect(performance.now() - start).toBeLessThan(200)
    expect(border.length).toBe(n)
    expect(border.some((v) => v === 1)).toBe(true)
  })
})

describe('border shading', () => {
  const labels = Int32Array.from([1, 1, 2, 0])
  const border = Uint8Array.from([0, 1, 1, 0])

  it('darkens only the flagged vertices, by BORDER_SHADE of their parcel color', () => {
    const plain = paintLabels(labels, table)
    const shaded = paintLabels(labels, table, undefined, border)
    expect(rgbAt(shaded, 0)).toEqual(rgbAt(plain, 0))
    expect(rgbAt(shaded, 3)).toEqual(rgbAt(plain, 3))
    rgbAt(plain, 1).forEach((v, k) => expect(rgbAt(shaded, 1)[k]).toBeCloseTo(v * BORDER_SHADE, 6))
    expect(rgbAt(shaded, 1)[0]).toBeLessThan(rgbAt(plain, 1)[0])
  })

  it('refuses a border array of the wrong size', () => {
    expect(() => paintLabels(labels, table, undefined, new Uint8Array(3))).toThrow(DataError)
  })

  it('draws a selected parcel from the unshaded colors and fades the others', () => {
    const plain = paintLabels(labels, table)
    const base = paintLabels(labels, table, undefined, border)
    const out = new Float32Array(base.length)
    applyHighlight(base, labels, new Set([1]), out, plain)
    // Vertex 1 is a border vertex of the selected parcel: it shows the parcel color, not the border shade.
    expect(rgbAt(out, 1)).toEqual(rgbAt(plain, 1))
    expect(rgbAt(out, 1)).not.toEqual(rgbAt(base, 1))
    expect(rgbAt(out, 0)).toEqual(rgbAt(plain, 0))
    // Unselected vertices fade, so the selection stays distinct from them.
    expect(rgbAt(out, 2)).not.toEqual(rgbAt(base, 2))
    expect(rgbAt(out, 2)).not.toEqual(rgbAt(out, 1))
    expect(rgbAt(out, 3)).not.toEqual(rgbAt(out, 1))
  })

  it('keeps the border shade of unselected parcels under the fade', () => {
    const plain = paintLabels(labels, table)
    const base = paintLabels(labels, table, undefined, border)
    const fadedPlain = new Float32Array(base.length)
    const faded = new Float32Array(base.length)
    applyHighlight(plain, labels, new Set([1]), fadedPlain, plain)
    applyHighlight(base, labels, new Set([1]), faded, plain)
    // Vertex 2 (label 2, border) is darker than the same vertex faded without a border.
    expect(faded[6]).toBeLessThan(fadedPlain[6])
  })
})

describe('regionColor', () => {
  it('gives the display color, and a paler one when another region is selected', () => {
    const full = regionColor('#e6194b', false)
    const faded = regionColor('#e6194b', true)
    expect(full[0]).toBeGreaterThan(0.7)
    expect(full[1]).toBeLessThan(0.05)
    expect(faded[1]).toBeGreaterThan(full[1] + 0.3)
  })
})

describe('catalog centroids', () => {
  const catalog = (centroid: unknown) => ({
    layout_version: 0,
    atlases: [],
    regions: [{ id: 'a:x', atlas: 'a', label: 'x', index: 1, name: 'n', hemisphere: null, centroid }],
  })
  it('reads a centroid, allows none and refuses a malformed one', () => {
    expect(parseCatalog(catalog([1, -2, 3.5])).regions[0].centroid).toEqual([1, -2, 3.5])
    expect(parseCatalog(catalog(null)).regions[0].centroid).toBeUndefined()
    for (const bad of [[1, 2], [1, 2, '3'], 'x']) expect(() => parseCatalog(catalog(bad))).toThrow(/centroid of a:x/)
  })
})

describe('outlineVertices', () => {
  // A strip of vertices 0-5, labels 1 1 2 9 0 0, with triangles over each three in a row.
  const labels = Int32Array.from([1, 1, 2, 9, 0, 0])
  const triangles = [0, 1, 2, 1, 2, 3, 2, 3, 4, 3, 4, 5]

  it('marks the vertices around the selected parcel, unlabeled ones too, and none inside it', () => {
    expect(Array.from(outlineVertices(labels, triangles, new Set([9])))).toEqual([0, 1, 1, 0, 1, 1])
    expect(Array.from(outlineVertices(labels, triangles, new Set([1])))).toEqual([0, 0, 1, 1, 0, 0])
  })

  it('draws one outline around selected neighbors', () => {
    expect(Array.from(outlineVertices(labels, triangles, new Set([1, 2])))).toEqual([0, 0, 0, 1, 1, 0])
  })

  it('marks nothing without a selection or when the parcel is not in this hemisphere', () => {
    expect(Array.from(outlineVertices(labels, triangles, new Set()))).toEqual([0, 0, 0, 0, 0, 0])
    expect(Array.from(outlineVertices(labels, triangles, new Set([10])))).toEqual([0, 0, 0, 0, 0, 0])
  })

  it('is drawn in the outline color and leaves the selected parcel and the rest as they were', () => {
    const base = paintLabels(labels, table)
    const without = new Float32Array(base.length)
    const out = new Float32Array(base.length)
    const selected = new Set([1])
    applyHighlight(base, labels, selected, without)
    applyHighlight(base, labels, selected, out, base, outlineVertices(labels, triangles, selected))
    const line = linear(OUTLINE_COLOR).map((v) => Math.fround(v))
    for (const i of [2, 3]) expect(rgbAt(out, i)).toEqual(line)
    for (const i of [0, 1, 4, 5]) expect(rgbAt(out, i)).toEqual(rgbAt(without, i))
  })

  it('refuses an outline of the wrong length', () => {
    const base = paintLabels(labels, table)
    expect(() => applyHighlight(base, labels, new Set([1]), new Float32Array(base.length), base, new Uint8Array(3))).toThrow(DataError)
  })
})
