// SPDX-License-Identifier: Apache-2.0
// Fetches the data folder files over the relative `/data/...` contract and builds
// one BufferGeometry per hemisphere with a vertex color attribute.
import { BufferAttribute, BufferGeometry, Mesh, Sphere, type Object3D } from 'three'
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js'
import type { Surface } from '@/state/viewUrl'
import {
  DataError,
  HEMIS,
  paintLabels,
  parseCatalog,
  parseLabels,
  parseManifest,
  parseTable,
  type BuildManifest,
  type Catalog,
  type CatalogAtlas,
  type Hemi,
  type LabelTable,
} from './surfaceData'

export const DATA_ROOT = '/data/'

export interface HemiScene {
  hemi: Hemi
  geometry: BufferGeometry
  labels: Int32Array
  baseColors: Float32Array
  colorAttribute: BufferAttribute
  bounds: Sphere
}

export interface SurfaceScene {
  atlas: CatalogAtlas
  surface: Surface
  table: LabelTable
  hemis: Record<Hemi, HemiScene>
}

/** Raised when /data/ is not served at all (404, network failure, or an HTML fallback page). */
export class DataUnavailable extends Error {
  constructor(message: string) {
    super(message)
    this.name = 'DataUnavailable'
  }
}

async function fetchRaw(path: string): Promise<Response> {
  let response: Response
  try {
    response = await fetch(`${DATA_ROOT}${path}`, { cache: 'no-cache' })
  } catch {
    throw new DataUnavailable(`could not reach ${DATA_ROOT}${path}`)
  }
  if (response.status === 404) throw new DataUnavailable(`${DATA_ROOT}${path} was not found`)
  if (!response.ok) throw new DataError(`${DATA_ROOT}${path} returned HTTP ${response.status}`)
  return response
}

export async function fetchJson(path: string): Promise<unknown> {
  const response = await fetchRaw(path)
  const text = await response.text()
  try {
    return JSON.parse(text)
  } catch {
    // A dev server without a data folder answers unknown paths with its HTML page.
    throw new DataUnavailable(`${DATA_ROOT}${path} is not JSON`)
  }
}

async function fetchBytes(path: string): Promise<ArrayBuffer> {
  const response = await fetchRaw(path)
  return response.arrayBuffer()
}

export async function loadIndex(): Promise<{ manifest: BuildManifest; catalog: Catalog }> {
  const [manifestRaw, catalogRaw] = await Promise.all([fetchJson('build-manifest.json'), fetchJson('catalog.json')])
  return { manifest: parseManifest(manifestRaw), catalog: parseCatalog(catalogRaw) }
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

async function loadHemi(atlas: CatalogAtlas, surface: Surface, hemi: Hemi, table: LabelTable): Promise<HemiScene> {
  const template = atlas.template as string
  const glbPath = `surfaces/${template}/${hemi}.${surface}.glb`
  const [glb, labelBytes] = await Promise.all([
    fetchBytes(glbPath),
    fetchBytes(`labels/${atlas.key}/${template}/${hemi}.labels.bin`),
  ])
  const geometry = await parseGlb(glb, glbPath)
  const nVertices = geometry.getAttribute('position').count
  const labels = parseLabels(labelBytes, nVertices, hemi, table)
  const baseColors = paintLabels(labels, table)
  const colorAttribute = new BufferAttribute(new Float32Array(baseColors), 3)
  geometry.setAttribute('color', colorAttribute)
  geometry.computeBoundingSphere()
  return { hemi, geometry, labels, baseColors, colorAttribute, bounds: geometry.boundingSphere as Sphere }
}

export async function loadScene(atlas: CatalogAtlas, surface: Surface): Promise<SurfaceScene> {
  if (atlas.kind !== 'surface' || atlas.template === null) throw new DataError(`atlas ${atlas.key} is not a surface atlas`)
  const table = parseTable(await fetchJson(`labels/${atlas.key}/table.json`), atlas.key)
  let hemis: HemiScene[]
  try {
    hemis = await Promise.all(HEMIS.map((hemi) => loadHemi(atlas, surface, hemi, table)))
  } catch (error) {
    // A missing surface or label file for a listed atlas is a broken folder, not "no data".
    if (error instanceof DataUnavailable) throw new DataError(`${error.message} (listed in the catalog)`)
    throw error
  }
  return { atlas, surface, table, hemis: { L: hemis[0], R: hemis[1] } }
}

export function disposeScene(scene: SurfaceScene): void {
  for (const hemi of HEMIS) scene.hemis[hemi].geometry.dispose()
}
