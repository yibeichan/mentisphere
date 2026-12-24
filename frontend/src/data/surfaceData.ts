// SPDX-License-Identifier: Apache-2.0
// Pure parsing, validation and coloring of the built data folder files
// (layout: docs/DATA.md). Nothing here touches the network or three.js scene
// objects, so the checks that guard against wrong hemispheres and off-by-one
// labels can be unit tested.
import { Color } from 'three'
import { isValidAtlasKey, isValidRegionId } from '@/state/viewUrl'

export type Hemi = 'L' | 'R'
export const HEMIS: readonly Hemi[] = ['L', 'R']

export const SUPPORTED_LAYOUT_VERSION = 0

/** Error for data that is missing, malformed or inconsistent; the message is shown to the user. */
export class DataError extends Error {
  /** True for a failure that may pass on a second try (network error, server error), not for bad or missing data. */
  readonly retryable: boolean
  constructor(message: string, retryable = false) {
    super(message)
    this.retryable = retryable
    this.name = 'DataError'
  }
}

export interface BuildManifest {
  demo: boolean
  complete: boolean
}

export interface CatalogAtlas {
  key: string
  name: string
  kind: 'surface' | 'volume'
  template: string | null
  space: string
  citation: string | null
  license: string | null
}

export interface CatalogRegion {
  id: string
  atlas: string
  label: string
  index: number
  name: string
  hemisphere: Hemi | null
  /** Mean position of the region in the atlas's space, when the catalog states it. */
  centroid?: Point
}

export type Point = [number, number, number]

export interface Catalog {
  atlases: CatalogAtlas[]
  regions: CatalogRegion[]
}

export interface TableRow {
  index: number
  label: string
  id: string
  name: string
  hemisphere: Hemi | null
  color: string
}

export interface LabelTable {
  rows: TableRow[]
  byIndex: Map<number, TableRow>
  byId: Map<string, TableRow>
}

const PATH_KEY = /^[A-Za-z0-9][A-Za-z0-9._-]*$/
const HEX_COLOR = /^#[0-9a-fA-F]{6}$/

/** A key that is safe to put in a `/data/...` URL path. */
export function isPathKey(value: unknown): value is string {
  return typeof value === 'string' && PATH_KEY.test(value) && !value.includes('..')
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function stringOrNull(value: unknown, what: string): string | null {
  if (value === null || value === undefined) return null
  if (typeof value !== 'string') throw new DataError(`${what} must be text or null`)
  return value
}

function parseHemisphere(value: unknown, what: string): Hemi | null {
  if (value === null || value === undefined) return null
  if (value === 'L' || value === 'R') return value
  throw new DataError(`${what}: hemisphere must be "L", "R" or null`)
}

function parseCentroid(value: unknown, id: string): Point | undefined {
  if (value === null || value === undefined) return undefined
  if (!Array.isArray(value) || value.length !== 3 || !value.every((v) => typeof v === 'number' && Number.isFinite(v))) {
    throw new DataError(`catalog.json: the centroid of ${id} must be three numbers`)
  }
  return value as Point
}

export function parseManifest(raw: unknown): BuildManifest {
  if (!isRecord(raw)) throw new DataError('build-manifest.json is not an object')
  if (raw.layout_version !== SUPPORTED_LAYOUT_VERSION) {
    throw new DataError(
      `build-manifest.json: unsupported layout_version ${JSON.stringify(raw.layout_version)} (this viewer reads ${SUPPORTED_LAYOUT_VERSION})`,
    )
  }
  if (typeof raw.demo !== 'boolean') throw new DataError('build-manifest.json: "demo" must be true or false')
  if (typeof raw.complete !== 'boolean') throw new DataError('build-manifest.json: "complete" must be true or false')
  if (!raw.complete) {
    throw new DataError('the data folder is incomplete (build-manifest.json says complete: false); rebuild it')
  }
  return { demo: raw.demo, complete: raw.complete }
}

export function parseCatalog(raw: unknown): Catalog {
  if (!isRecord(raw)) throw new DataError('catalog.json is not an object')
  if (raw.layout_version !== SUPPORTED_LAYOUT_VERSION) {
    throw new DataError(`catalog.json: unsupported layout_version ${JSON.stringify(raw.layout_version)}`)
  }
  if (!Array.isArray(raw.atlases) || !Array.isArray(raw.regions)) {
    throw new DataError('catalog.json needs "atlases" and "regions" lists')
  }
  const atlases: CatalogAtlas[] = raw.atlases.map((entry, i) => {
    if (!isRecord(entry)) throw new DataError(`catalog.json: atlases[${i}] is not an object`)
    const { key, name, kind, template, space } = entry
    if (!isPathKey(key) || !isValidAtlasKey(key)) throw new DataError(`catalog.json: atlases[${i}] has a key that is not valid in a link (letters, digits, _ and -)`)
    if (typeof name !== 'string') throw new DataError(`catalog.json: atlas ${key} has no name`)
    if (kind !== 'surface' && kind !== 'volume') throw new DataError(`catalog.json: atlas ${key} has an invalid kind`)
    const tpl = stringOrNull(template, `atlas ${key} template`)
    if (kind === 'surface' && !isPathKey(tpl)) {
      throw new DataError(`catalog.json: surface atlas ${key} has an invalid template`)
    }
    return {
      key,
      name,
      kind,
      template: tpl,
      space: typeof space === 'string' ? space : '',
      citation: stringOrNull(entry.citation, `atlas ${key} citation`),
      license: stringOrNull(entry.license, `atlas ${key} license`),
    }
  })
  const regions: CatalogRegion[] = raw.regions.map((entry, i) => {
    if (!isRecord(entry)) throw new DataError(`catalog.json: regions[${i}] is not an object`)
    const { id, atlas, label, name } = entry
    if (typeof id !== 'string' || typeof atlas !== 'string' || typeof label !== 'string' || typeof name !== 'string') {
      throw new DataError(`catalog.json: regions[${i}] needs text id, atlas, label and name`)
    }
    if (id !== `${atlas}:${label}`) throw new DataError(`catalog.json: region id ${id} is not <atlas>:<label>`)
    if (!isValidRegionId(id)) throw new DataError(`catalog.json: region id ${id} is not valid in a link`)
    const index = entry.index
    if (typeof index !== 'number' || !Number.isInteger(index)) throw new DataError(`catalog.json: region ${id} needs an integer index`)
    const hemisphere = parseHemisphere(entry.hemisphere, `region ${id}`)
    return { id, atlas, label, index, name, hemisphere, centroid: parseCentroid(entry.centroid, id) }
  })
  return { atlases, regions }
}

export function surfaceAtlases(catalog: Catalog): CatalogAtlas[] {
  return catalog.atlases.filter((atlas) => atlas.kind === 'surface' && atlas.template !== null)
}

export function parseTable(raw: unknown, atlasKey: string): LabelTable {
  if (!Array.isArray(raw)) throw new DataError(`labels/${atlasKey}/table.json is not a list`)
  const byIndex = new Map<number, TableRow>()
  const byId = new Map<string, TableRow>()
  const rows = raw.map((entry, i): TableRow => {
    const where = `labels/${atlasKey}/table.json row ${i}`
    if (!isRecord(entry)) throw new DataError(`${where} is not an object`)
    const { index, label, id, name, color } = entry
    if (typeof index !== 'number' || !Number.isInteger(index) || index === 0 || Math.abs(index) > 2 ** 31 - 1) {
      throw new DataError(`${where}: index must be a nonzero 32-bit integer (0 means unlabeled)`)
    }
    if (typeof label !== 'string' || typeof name !== 'string') throw new DataError(`${where}: label and name must be text`)
    if (id !== `${atlasKey}:${label}`) throw new DataError(`${where}: id must be "${atlasKey}:${label}"`)
    if (!isValidRegionId(id)) throw new DataError(`${where}: id ${id} is not valid in a link`)
    if (typeof color !== 'string' || !HEX_COLOR.test(color)) throw new DataError(`${where}: color must be #rrggbb`)
    const row: TableRow = { index, label, id, name, hemisphere: parseHemisphere(entry.hemisphere, where), color }
    if (byIndex.has(index)) throw new DataError(`${where}: duplicate index ${index}`)
    if (byId.has(id)) throw new DataError(`${where}: duplicate id ${id}`)
    byIndex.set(index, row)
    byId.set(id, row)
    return row
  })
  return { rows, byIndex, byId }
}

/**
 * Reads one hemisphere's label file (int32 little-endian, one value per vertex, 0 = unlabeled).
 * Refuses a file whose length differs from the surface's vertex count, a label that is not in
 * the table, and a label whose table hemisphere is the other one: any of these would show wrong
 * colors without an error.
 */
export function parseLabels(buffer: ArrayBuffer, nVertices: number, hemi: Hemi, table: LabelTable): Int32Array {
  if (buffer.byteLength % 4 !== 0) {
    throw new DataError(`${hemi} labels: ${buffer.byteLength} bytes is not a whole number of int32 values`)
  }
  const count = buffer.byteLength / 4
  if (count !== nVertices) {
    throw new DataError(`${hemi} labels: ${count} values but the ${hemi} surface has ${nVertices} vertices`)
  }
  const view = new DataView(buffer)
  const labels = new Int32Array(count)
  const seen = new Set<number>()
  for (let i = 0; i < count; i++) {
    const value = view.getInt32(i * 4, true)
    labels[i] = value
    seen.add(value)
  }
  for (const value of seen) {
    if (value === 0) continue
    const row = table.byIndex.get(value)
    if (!row) throw new DataError(`${hemi} labels: label ${value} is not in the atlas table`)
    if (row.hemisphere !== null && row.hemisphere !== hemi) {
      throw new DataError(`${hemi} labels: label ${value} (${row.id}) belongs to the ${row.hemisphere} hemisphere`)
    }
  }
  return labels
}

export const NEUTRAL_COLOR = '#9aa1a9'
const DIM_COLOR = '#d9dde2'
const DIM_MIX = 0.65
/** Line around the selected parcels; darker than every parcel color as displayed (see LIGHTNESS_FLOOR). */
export const OUTLINE_COLOR = '#14171a'

function linearRgb(hex: string): [number, number, number] {
  const color = new Color(hex)
  return [color.r, color.g, color.b]
}

type Rgb = [number, number, number]

/**
 * Parcel colors darker than this OKLab lightness are lightened for display, so dark parcels stay
 * readable (more than half of HCP-MMP 1.0's colors are below it). The range [0, LIGHTNESS_FLOOR)
 * is mapped linearly onto [LIGHTNESS_BASE, LIGHTNESS_FLOOR), which keeps the lightness order of
 * dark parcels but narrows their lightness differences; hue is kept, and chroma is kept where the
 * sRGB gamut allows and reduced otherwise. Colors at or above the floor are not touched.
 * The data folder keeps the atlas's published colors.
 */
export const LIGHTNESS_FLOOR = 0.55
export const LIGHTNESS_BASE = 0.4

export function linearToOklab([r, g, b]: Rgb): Rgb {
  const l = Math.cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b)
  const m = Math.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b)
  const s = Math.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b)
  return [
    0.2104542553 * l + 0.793617785 * m - 0.0040720468 * s,
    1.9779984951 * l - 2.428592205 * m + 0.4505937099 * s,
    0.0259040371 * l + 0.7827717662 * m - 0.808675766 * s,
  ]
}

export function oklabToLinear([L, a, b]: Rgb): Rgb {
  const l = (L + 0.3963377774 * a + 0.2158037573 * b) ** 3
  const m = (L - 0.1055613458 * a - 0.0638541728 * b) ** 3
  const s = (L - 0.0894841775 * a - 1.291485548 * b) ** 3
  return [
    4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
    -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
    -0.0041960863 * l - 0.7034186147 * m + 1.707614701 * s,
  ]
}

const inGamut = (rgb: Rgb) => rgb.every((v) => v >= -1e-6 && v <= 1 + 1e-6)

/**
 * The display color (linear RGB) of `rgb`. Below `floor` its lightness L becomes
 * base + L * (floor - base) / floor, same hue, chroma kept or, when that would leave the sRGB
 * gamut, reduced to the largest that fits. A color at or above the floor is returned unchanged.
 */
export function liftToFloor(rgb: Rgb, floor: number = LIGHTNESS_FLOOR, base: number = LIGHTNESS_BASE): Rgb {
  const [L, a, b] = linearToOklab(rgb)
  if (L >= floor) return rgb
  const target = base + (L * (floor - base)) / floor
  let lo = 0
  let hi = 1
  if (inGamut(oklabToLinear([target, a, b]))) lo = 1
  else {
    for (let i = 0; i < 30; i++) {
      const mid = (lo + hi) / 2
      if (inGamut(oklabToLinear([target, a * mid, b * mid]))) lo = mid
      else hi = mid
    }
  }
  return oklabToLinear([target, a * lo, b * lo]).map((v) => Math.min(1, Math.max(0, v))) as Rgb
}

/** Display color (linear RGB) of a table color: lightened when darker than the floor. */
function displayRgb(hex: string): Rgb {
  return liftToFloor(linearRgb(hex))
}

/** Meshes fade further than parcels: a selected region may be small, muted in color and partly covered. */
const MESH_DIM_MIX = 0.85

/** Display color (linear RGB) of a region mesh: its table color as on a surface, faded when another region is selected. */
export function regionColor(hex: string, faded: boolean): Rgb {
  const rgb = displayRgb(hex)
  if (!faded) return rgb
  const dim = linearRgb(DIM_COLOR)
  return rgb.map((v, i) => v * (1 - MESH_DIM_MIX) + dim[i] * MESH_DIM_MIX) as Rgb
}

/** Share of its parcel color a border vertex keeps (linear RGB), so parcel outlines read as darker lines. */
export const BORDER_SHADE = 0.55

/**
 * Marks the vertices on a parcel border, one side of each edge so the line stays thin. A labeled
 * vertex is marked (1) when a triangle containing it has a vertex with another label and that label
 * is 0 (unlabeled) or smaller than its own: between two parcels only the vertex with the larger label
 * index is marked. An unlabeled vertex is never marked, so the medial wall gets no band of its own,
 * while the labeled side of a parcel-to-unlabeled edge is. `triangles` holds three vertex indices
 * per triangle. Runs once per hemisphere when the surface is built.
 */
export function borderVertices(labels: Int32Array, triangles: ArrayLike<number>): Uint8Array {
  const border = new Uint8Array(labels.length)
  const marks = (l: number, m: number, n: number) => l !== 0 && (m !== l && (m === 0 || m < l) || n !== l && (n === 0 || n < l))
  for (let t = 0; t + 2 < triangles.length; t += 3) {
    const a = triangles[t]
    const b = triangles[t + 1]
    const c = triangles[t + 2]
    const la = labels[a]
    const lb = labels[b]
    const lc = labels[c]
    if (la === lb && lb === lc) continue
    if (marks(la, lb, lc)) border[a] = 1
    if (marks(lb, la, lc)) border[b] = 1
    if (marks(lc, la, lb)) border[c] = 1
  }
  return border
}

/**
 * Per-vertex colors from labels: the table color of each vertex's label (lightened when darker than
 * LIGHTNESS_FLOOR), neutral gray for 0.
 * Vertices flagged in `border` (see borderVertices) are shaded darker.
 */
export function paintLabels(
  labels: Int32Array,
  table: LabelTable,
  out: Float32Array = new Float32Array(labels.length * 3),
  border?: Uint8Array,
): Float32Array {
  if (out.length !== labels.length * 3) throw new DataError('color array does not match the vertex count')
  if (border && border.length !== labels.length) throw new DataError('border array does not match the vertex count')
  const neutral = linearRgb(NEUTRAL_COLOR)
  const lut = new Map<number, [number, number, number]>()
  for (const row of table.rows) lut.set(row.index, displayRgb(row.color))
  for (let i = 0; i < labels.length; i++) {
    const rgb = lut.get(labels[i]) ?? neutral
    const shade = border && border[i] ? BORDER_SHADE : 1
    out[i * 3] = rgb[0] * shade
    out[i * 3 + 1] = rgb[1] * shade
    out[i * 3 + 2] = rgb[2] * shade
  }
  return out
}

/**
 * Marks (1) the vertices just outside the selected parcels: not selected themselves, but in a
 * triangle with a selected vertex. The line takes nothing from a selected parcel, so a small one
 * keeps its color. Selected neighbors share one outline. `triangles` is as in borderVertices.
 */
export function outlineVertices(labels: Int32Array, triangles: ArrayLike<number>, selected: ReadonlySet<number>): Uint8Array {
  const outline = new Uint8Array(labels.length)
  if (selected.size === 0) return outline
  const inside = new Uint8Array(labels.length)
  for (let i = 0; i < labels.length; i++) if (selected.has(labels[i])) inside[i] = 1
  for (let t = 0; t + 2 < triangles.length; t += 3) {
    const a = triangles[t]
    const b = triangles[t + 1]
    const c = triangles[t + 2]
    const n = inside[a] + inside[b] + inside[c]
    if (n === 0 || n === 3) continue
    if (!inside[a]) outline[a] = 1
    if (!inside[b]) outline[b] = 1
    if (!inside[c]) outline[c] = 1
  }
  return outline
}

/**
 * Writes `out` from `base`, keeping the selected labels at full color and fading the rest. Selected
 * vertices take their color from `plain` (the parcel colors without border shading, default `base`),
 * so a selected parcel is drawn without a border; unselected vertices keep their border shade.
 * Vertices flagged in `outline` (see outlineVertices) take OUTLINE_COLOR.
 * With no selection the base colors are copied unchanged. Runs in place on a typed array.
 */
export function applyHighlight(
  base: Float32Array,
  labels: Int32Array,
  selected: ReadonlySet<number>,
  out: Float32Array,
  plain: Float32Array = base,
  outline?: Uint8Array,
): void {
  if (outline && outline.length !== labels.length) throw new DataError('outline array does not match the vertex count')
  if (selected.size === 0) {
    out.set(base)
    return
  }
  const dim = linearRgb(DIM_COLOR)
  const keep = 1 - DIM_MIX
  const line = linearRgb(OUTLINE_COLOR)
  for (let i = 0; i < labels.length; i++) {
    const j = i * 3
    if (selected.has(labels[i])) {
      out[j] = plain[j]
      out[j + 1] = plain[j + 1]
      out[j + 2] = plain[j + 2]
    } else if (outline && outline[i]) {
      out[j] = line[0]
      out[j + 1] = line[1]
      out[j + 2] = line[2]
    } else {
      out[j] = base[j] * keep + dim[0] * DIM_MIX
      out[j + 1] = base[j + 1] * keep + dim[1] * DIM_MIX
      out[j + 2] = base[j + 2] * keep + dim[2] * DIM_MIX
    }
  }
}

/** Label indices of the listed region ids that belong to this atlas's table. */
export function selectedIndices(ids: readonly string[], table: LabelTable): Set<number> {
  const out = new Set<number>()
  for (const id of ids) {
    const row = table.byId.get(id)
    if (row) out.add(row.index)
  }
  return out
}

/** Anything with per-vertex coordinate accessors: a BufferAttribute or an InterleavedBufferAttribute. */
export interface PositionAccessor {
  getX: (index: number) => number
  getY: (index: number) => number
  getZ: (index: number) => number
}

/**
 * The vertex of triangle (a, b, c) closest to `point`. Coordinates are read through the
 * accessors, which handle interleaved and normalized storage; reading a raw array would not.
 */
export function nearestVertex(
  a: number,
  b: number,
  c: number,
  point: { x: number; y: number; z: number },
  positions: PositionAccessor,
): number {
  let best = a
  let bestDistance = Infinity
  for (const v of [a, b, c]) {
    const dx = positions.getX(v) - point.x
    const dy = positions.getY(v) - point.y
    const dz = positions.getZ(v) - point.z
    const distance = dx * dx + dy * dy + dz * dz
    if (distance < bestDistance) {
      best = v
      bestDistance = distance
    }
  }
  return best
}

/** Checks that a mesh has finite vertices and whole triangles that refer to them, and returns the mean vertex. */
export function checkMesh(positions: PositionAccessor & { count: number }, triangles: ArrayLike<number>, where: string): Point {
  if (positions.count === 0 || triangles.length === 0) throw new DataError(`${where} is an empty mesh`)
  const sum: Point = [0, 0, 0]
  for (let i = 0; i < positions.count; i++) {
    const x = positions.getX(i)
    const y = positions.getY(i)
    const z = positions.getZ(i)
    if (!Number.isFinite(x + y + z)) throw new DataError(`${where} has a vertex that is not a finite number`)
    sum[0] += x
    sum[1] += y
    sum[2] += z
  }
  if (triangles.length % 3 !== 0) throw new DataError(`${where} has an incomplete triangle`)
  for (let i = 0; i < triangles.length; i++) {
    if (!(triangles[i] < positions.count)) throw new DataError(`${where} has a triangle pointing outside its vertices`)
  }
  return [sum[0] / positions.count, sum[1] / positions.count, sum[2] / positions.count]
}

/**
 * Checks one region mesh of a volume atlas, given its mean vertex. A left or right region must
 * have its mean x on that side; a region without a hemisphere may lie anywhere. The mean must not
 * be closer to another region's catalog centroid than to the region's own, which catches mesh files
 * swapped within one hemisphere; the check is skipped where the catalog states no centroid.
 */
export function checkRegionMesh(region: CatalogRegion, mean: Point, regions: readonly CatalogRegion[], where: string): void {
  const { hemisphere: hemi, centroid } = region
  if (hemi !== null && (hemi === 'L' ? !(mean[0] < 0) : !(mean[0] > 0))) {
    throw new DataError(`${where}: the ${hemi} region ${region.id} has mean x ${mean[0].toFixed(1)}, on the wrong side; the mesh files may be swapped`)
  }
  if (!centroid) return
  const distance = (point: Point) => Math.hypot(mean[0] - point[0], mean[1] - point[1], mean[2] - point[2])
  const own = distance(centroid)
  const nearer = regions.find((other) => other.id !== region.id && other.centroid && distance(other.centroid) < own)
  if (nearer) {
    throw new DataError(`${where}: the mesh of region ${region.id} lies where the catalog puts ${nearer.id}; the mesh files may be swapped`)
  }
}

/**
 * Midthickness surfaces keep the left hemisphere at negative x and the right at positive x,
 * so a mean x on the wrong side means the mesh files are swapped. Inflated surfaces are not
 * checked: their placement is not fixed by convention.
 */
export function checkHemisphereSide(hemi: Hemi, meanX: number, where: string): void {
  if (hemi === 'L' ? !(meanX < 0) : !(meanX > 0)) {
    throw new DataError(`${where}: the ${hemi} midthickness surface has mean x ${meanX.toFixed(1)}, on the wrong side; the mesh files may be swapped`)
  }
}

/**
 * The catalog and the label table describe the same regions; the panel shows the table's, so a
 * disagreement (different id set, index, name or hemisphere) is refused instead of shown.
 */
export function crossCheckCatalog(catalog: Catalog, atlasKey: string, table: LabelTable): void {
  const regions = catalog.regions.filter((region) => region.atlas === atlasKey)
  const seen = new Set<string>()
  for (const region of regions) {
    const row = table.byId.get(region.id)
    if (!row) throw new DataError(`catalog.json lists ${region.id}, which is not in labels/${atlasKey}/table.json`)
    if (row.label !== region.label || row.index !== region.index || row.name !== region.name || row.hemisphere !== region.hemisphere) {
      throw new DataError(`catalog.json and labels/${atlasKey}/table.json disagree about ${region.id} (label, index, name or hemisphere)`)
    }
    seen.add(region.id)
  }
  for (const row of table.rows) {
    if (!seen.has(row.id)) throw new DataError(`labels/${atlasKey}/table.json has ${row.id}, which is not in catalog.json`)
  }
}

/** The atlases the viewer can draw, in catalog order: every surface atlas and volume atlas. */
export function drawableAtlases(catalog: Catalog): CatalogAtlas[] {
  return catalog.atlases.filter((atlas) => atlas.kind === 'volume' || atlas.template !== null)
}

/**
 * The template whose midthickness surface outlines the brain around a volume atlas: that of the
 * first surface atlas in the same coordinate space, or null when no surface atlas shares it.
 */
export function shellTemplate(catalog: Catalog, volume: CatalogAtlas): string | null {
  if (volume.space === '') return null
  return surfaceAtlases(catalog).find((atlas) => atlas.space === volume.space)?.template ?? null
}

/** The atlas to draw: the requested one when the catalog lists it, else the first surface atlas. */
export function chooseAtlas(catalog: Catalog, requested: string | null): { atlas: CatalogAtlas; note: string | null } {
  const surfaces = surfaceAtlases(catalog)
  const first = surfaces[0]
  if (requested === null) return { atlas: first, note: null }
  const match = drawableAtlases(catalog).find((atlas) => atlas.key === requested)
  if (match) return { atlas: match, note: null }
  return { atlas: first, note: `Atlas from the link: ${requested} is not in this data folder; showing ${first.key}.` }
}
