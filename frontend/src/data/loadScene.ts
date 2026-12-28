// SPDX-License-Identifier: Apache-2.0
// Fetches the data folder files over the relative `/data/...` contract and builds
// one BufferGeometry per hemisphere with a vertex color attribute.
import { BufferAttribute, BufferGeometry, Mesh, Sphere, type Object3D } from 'three'
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js'
import type { Surface } from '@/state/viewUrl'
import {
  checkHemisphereSide,
  checkMesh,
  checkRegionMesh,
  crossCheckCatalog,
  DataError,
  HEMIS,
  isPathKey,
  borderVertices,
  paintLabels,
  parseCatalog,
  parseLabels,
  parseManifest,
  parseTable,
  shellTemplate,
  type BuildManifest,
  type Catalog,
  type CatalogAtlas,
  type CatalogRegion,
  type Hemi,
  type LabelTable,
  type TableRow,
} from './surfaceData'

export const DATA_ROOT = '/data/'

export interface HemiScene {
  hemi: Hemi
  geometry: BufferGeometry
  labels: Int32Array
  /** Per-vertex colors with border vertices shaded. */
  baseColors: Float32Array
  /** The same colors without border shading, used for selected parcels. */
  plainColors: Float32Array
  colorAttribute: BufferAttribute
  bounds: Sphere
  /** 1 for the vertices on a parcel border, computed once when the surface is built. */
  border: Uint8Array
}

export interface SurfaceScene {
  kind: 'surface'
  atlas: CatalogAtlas
  surface: Surface
  table: LabelTable
  hemis: Record<Hemi, HemiScene>
}

/** One mesh without vertex data of its own: a region of a volume atlas, or one hemisphere of the shell. */
export interface MeshPart {
  geometry: BufferGeometry
  bounds: Sphere
}

export interface RegionMesh extends MeshPart {
  row: TableRow
}

export interface VolumeScene {
  kind: 'volume'
  atlas: CatalogAtlas
  table: LabelTable
  regions: RegionMesh[]
  /** Midthickness surfaces outlining the brain; null when no surface atlas shares the atlas's space. */
  shell: Record<Hemi, MeshPart> | null
}

export type Scene = SurfaceScene | VolumeScene

/** Meshes of a volume atlas that are fetched at the same time. */
export const MESH_CONCURRENCY = 6

/** Raised when /data/ is not served at all (404, network failure, or an HTML fallback page). */
export class DataUnavailable extends Error {
  /** True when the request itself failed (offline, refused), as opposed to a 404 or an HTML page. */
  readonly network: boolean
  constructor(message: string, network = false) {
    super(message)
    this.network = network
    this.name = 'DataUnavailable'
  }
}

async function fetchRaw(path: string): Promise<Response> {
  let response: Response
  try {
    response = await fetch(`${DATA_ROOT}${path}`, { cache: 'no-cache' })
  } catch {
    throw new DataUnavailable(`could not load ${DATA_ROOT}${path} (network error)`, true)
  }
  if (response.status === 404) throw new DataUnavailable(`${DATA_ROOT}${path} was not found`)
  if (!response.ok) throw new DataError(`could not load ${DATA_ROOT}${path} (HTTP ${response.status})`, true)
  return response
}

export async function fetchJson(path: string): Promise<unknown> {
  const response = await fetchRaw(path)
  const text = await response.text()
  // A dev server without a data folder answers unknown paths with its HTML page: that is "nothing served".
  if (text.trimStart().startsWith('<')) throw new DataUnavailable(`${DATA_ROOT}${path} is an HTML page, not data`)
  try {
    return JSON.parse(text)
  } catch {
    throw new DataError(`${DATA_ROOT}${path} is not valid JSON`)
  }
}

async function fetchBytes(path: string): Promise<ArrayBuffer> {
  const response = await fetchRaw(path)
  return response.arrayBuffer()
}

export async function loadIndex(): Promise<{ manifest: BuildManifest; catalog: Catalog }> {
  const [manifestResult, catalogResult] = await Promise.allSettled([fetchJson('build-manifest.json'), fetchJson('catalog.json')])
  if (manifestResult.status === 'rejected' && catalogResult.status === 'rejected') {
    // Only when neither file is served is there no data folder; any other failure is a broken folder.
    const reasons = [manifestResult.reason, catalogResult.reason]
    const broken = reasons.find((reason) => !(reason instanceof DataUnavailable))
    if (broken) throw broken
    throw reasons.find((reason) => reason instanceof DataUnavailable && reason.network) ?? reasons[0]
  }
  if (manifestResult.status === 'rejected') {
    throw manifestResult.reason instanceof DataUnavailable
      ? new DataError(`${manifestResult.reason.message}, but catalog.json is served`)
      : manifestResult.reason
  }
  if (catalogResult.status === 'rejected') {
    throw catalogResult.reason instanceof DataUnavailable
      ? new DataError(`${catalogResult.reason.message}, but build-manifest.json is served`)
      : catalogResult.reason
  }
  const manifest = parseManifest(manifestResult.value)
  const catalog = parseCatalog(catalogResult.value)
  if (!catalog.atlases.some((atlas) => atlas.kind === 'surface')) throw new DataError('catalog.json lists no surface atlas')
  return { manifest, catalog }
}

function firstMesh(root: Object3D): Mesh | null {
  let found: Mesh | null = null
  root.traverse((object) => {
    if (found === null && (object as Mesh).isMesh) found = object as Mesh
  })
  return found
}

function geometryOf(gltf: { scene: Object3D }, where: string): BufferGeometry {
  const mesh = firstMesh(gltf.scene)
  if (!mesh) throw new DataError(`${where} has no mesh`)
  const geometry = mesh.geometry
  const position = geometry.getAttribute('position')
  if (!position || position.itemSize !== 3) throw new DataError(`${where} has no 3D vertex positions`)
  if (!geometry.index) throw new DataError(`${where} has no triangle indices`)
  // Surfaces are drawn as stored: node transforms are not applied, so a GLB with one would be wrong.
  if (!geometry.getAttribute('normal')) geometry.computeVertexNormals()
  return geometry
}

function parseGlb(buffer: ArrayBuffer, where: string): Promise<BufferGeometry> {
  return new Promise((resolve, reject) => {
    const unreadable = () => reject(new DataError(`${where} is not a readable GLB file`))
    try {
      new GLTFLoader().parse(
        buffer,
        '',
        (gltf) => {
          try {
            resolve(geometryOf(gltf, where))
          } catch (error) {
            reject(error)
          }
        },
        unreadable,
      )
    } catch {
      // parse throws synchronously on bytes that are neither a GLB nor glTF JSON.
      unreadable()
    }
  })
}

/** Turns a 404 of a file the catalog promises into a data error with a plain message. */
function missing(message: string): (error: unknown) => never {
  return (error) => {
    if (error instanceof DataUnavailable) throw error.network ? new DataError(error.message, true) : new DataError(message)
    throw error
  }
}

async function loadHemi(atlas: CatalogAtlas, surface: Surface, hemi: Hemi, table: LabelTable): Promise<HemiScene> {
  const template = atlas.template as string
  const glbPath = `surfaces/${template}/${hemi}.${surface}.glb`
  const labelsPath = `labels/${atlas.key}/${template}/${hemi}.labels.bin`
  const [glb, labelBytes] = await Promise.all([
    fetchBytes(glbPath).catch(missing(`the ${surface} surface of template ${template} (${hemi}) is not in the data folder`)),
    fetchBytes(labelsPath).catch(missing(`the ${hemi} labels of atlas ${atlas.key} are not in the data folder`)),
  ])
  const geometry = await parseGlb(glb, glbPath)
  const positions = geometry.getAttribute('position')
  const nVertices = positions.count
  if (surface === 'midthickness') {
    let sum = 0
    for (let i = 0; i < nVertices; i++) sum += positions.getX(i)
    checkHemisphereSide(hemi, sum / Math.max(1, nVertices), glbPath)
  }
  const labels = parseLabels(labelBytes, nVertices, hemi, table)
  const border = borderVertices(labels, (geometry.index as BufferAttribute).array)
  const baseColors = paintLabels(labels, table, undefined, border)
  const plainColors = paintLabels(labels, table)
  const colorAttribute = new BufferAttribute(new Float32Array(baseColors), 3)
  geometry.setAttribute('color', colorAttribute)
  geometry.computeBoundingSphere()
  return { hemi, geometry, labels, baseColors, plainColors, colorAttribute, bounds: geometry.boundingSphere as Sphere, border }
}

/** The label table of an atlas, checked against the catalog. */
async function loadTable(atlas: CatalogAtlas, catalog: Catalog): Promise<LabelTable> {
  const table = parseTable(
    await fetchJson(`labels/${atlas.key}/table.json`).catch(missing(`labels/${atlas.key}/table.json is not in the data folder`)),
    atlas.key,
  )
  crossCheckCatalog(catalog, atlas.key, table)
  return table
}

export async function loadScene(atlas: CatalogAtlas, surface: Surface, catalog: Catalog): Promise<SurfaceScene> {
  if (atlas.kind !== 'surface' || atlas.template === null) throw new DataError(`atlas ${atlas.key} is not a surface atlas`)
  const table = await loadTable(atlas, catalog)
  const hemis = await Promise.all(HEMIS.map((hemi) => loadHemi(atlas, surface, hemi, table)))
  return { kind: 'surface', atlas, surface, table, hemis: { L: hemis[0], R: hemis[1] } }
}

/**
 * Runs `task` on every item, at most `limit` at a time. After a failure, or once `signal` is
 * aborted, no further item is started; an aborted run fails instead of returning a partial result.
 */
async function mapLimited<T, R>(items: readonly T[], limit: number, task: (item: T) => Promise<R>, signal?: AbortSignal): Promise<R[]> {
  const results = new Array<R>(items.length)
  let next = 0
  let failed = false
  const worker = async () => {
    while (!failed && next < items.length) {
      if (signal?.aborted) throw new DataError('the load was abandoned')
      const i = next++
      try {
        results[i] = await task(items[i])
      } catch (error) {
        failed = true
        throw error
      }
    }
  }
  await Promise.all(Array.from({ length: Math.min(limit, items.length) }, worker))
  return results
}

function meshPart(geometry: BufferGeometry): MeshPart {
  geometry.computeBoundingSphere()
  return { geometry, bounds: geometry.boundingSphere as Sphere }
}

async function loadRegionMesh(atlas: CatalogAtlas, row: TableRow, regions: readonly CatalogRegion[]): Promise<RegionMesh> {
  if (!isPathKey(row.label)) throw new DataError(`the label of ${row.id} cannot be used as a file name`)
  const path = `subcortex/${atlas.key}/${row.label}.glb`
  const bytes = await fetchBytes(path).catch(missing(`the mesh of region ${row.id} is not in the data folder`))
  const geometry = await parseGlb(bytes, path)
  const mean = checkMesh(geometry.getAttribute('position'), (geometry.index as BufferAttribute).array, path)
  // loadTable has checked that the catalog lists exactly the regions of the table.
  checkRegionMesh(regions.find((region) => region.id === row.id) as CatalogRegion, mean, regions, path)
  return { row, ...meshPart(geometry) }
}

async function loadShellHemi(template: string, hemi: Hemi): Promise<MeshPart> {
  const path = `surfaces/${template}/${hemi}.midthickness.glb`
  const bytes = await fetchBytes(path).catch(missing(`the midthickness surface of template ${template} (${hemi}) is not in the data folder`))
  const geometry = await parseGlb(bytes, path)
  const mean = checkMesh(geometry.getAttribute('position'), (geometry.index as BufferAttribute).array, path)
  checkHemisphereSide(hemi, mean[0], path)
  return meshPart(geometry)
}

/**
 * One mesh per region of a volume atlas, and the shell of a surface template in the same space.
 * Aborting `signal` stops the mesh requests that have not started yet and fails the load.
 */
export async function loadVolumeScene(atlas: CatalogAtlas, catalog: Catalog, signal?: AbortSignal): Promise<VolumeScene> {
  if (atlas.kind !== 'volume') throw new DataError(`atlas ${atlas.key} is not a volume atlas`)
  const table = await loadTable(atlas, catalog)
  if (table.rows.length === 0) throw new DataError(`atlas ${atlas.key} has no regions`)
  const template = shellTemplate(catalog, atlas)
  const listed = catalog.regions.filter((region) => region.atlas === atlas.key)
  const [regions, shell] = await Promise.all([
    mapLimited(table.rows, MESH_CONCURRENCY, (row) => loadRegionMesh(atlas, row, listed), signal),
    template === null
      ? null
      : Promise.all(HEMIS.map((hemi) => loadShellHemi(template, hemi))).then(([L, R]) => ({ L, R })),
  ])
  return { kind: 'volume', atlas, table, regions, shell }
}

export function disposeScene(scene: Scene): void {
  if (scene.kind === 'surface') {
    for (const hemi of HEMIS) scene.hemis[hemi].geometry.dispose()
    return
  }
  for (const region of scene.regions) region.geometry.dispose()
  if (scene.shell) for (const hemi of HEMIS) scene.shell[hemi].geometry.dispose()
}

const probes = new Map<string, Promise<boolean>>()

/**
 * Whether the data folder serves both hemispheres' meshes of a surface for a template. The catalog
 * does not list surfaces, so this asks for the two files with HEAD requests (a dev server that
 * answers an unknown path with its HTML page counts as not serving it). The answer is kept per
 * template and surface only when every answer is definitive (served, 404 or 410, or an HTML page); a
 * network failure or another status, such as a 5xx from a proxy (HTML error page or not), counts as unavailable for now and
 * is not kept, so a later call asks again.
 */
export function surfaceAvailable(template: string, surface: Surface): Promise<boolean> {
  const key = `${template}|${surface}`
  const known = probes.get(key)
  if (known) return known
  const probe = Promise.all(
    HEMIS.map(async (hemi) => {
      const response = await fetch(`${DATA_ROOT}surfaces/${template}/${hemi}.${surface}.glb`, { method: 'HEAD', cache: 'no-cache' })
      // A served answer counts only if it is not an HTML page (an SPA fallback). Statuses other than
      // 404 and 410, such as a 5xx error page or a 401, 403 or 405, are asked again next time.
      if (response.ok) return !(response.headers.get('content-type') ?? '').includes('text/html')
      if (response.status === 404 || response.status === 410) return false
      throw new Error(`HTTP ${response.status}`)
    }),
  ).then(
    (found) => found.every(Boolean),
    () => {
      probes.delete(key)
      return false
    },
  )
  probes.set(key, probe)
  return probe
}

/** Forgets the kept answers of surfaceAvailable. Only tests call it: after a data folder is rebuilt the page must be reloaded. */
export function resetSurfaceProbes(): void {
  probes.clear()
}
