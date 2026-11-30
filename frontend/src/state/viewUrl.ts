// SPDX-License-Identifier: Apache-2.0
// URL view state: the URL is the source of truth for the view, so a CLI link
// and a browser session agree. Schema: docs/URL_STATE.md.

export const URL_STATE_VERSION = 1

export const SURFACES = ['midthickness', 'inflated', 'veryinflated'] as const
export const VIEWS = ['lateral', 'medial', 'superior', 'inferior', 'anterior', 'posterior'] as const
export const HEMISPHERES = ['left', 'right', 'both'] as const

export type Surface = (typeof SURFACES)[number]
export type ViewPreset = (typeof VIEWS)[number]
export type HemisphereChoice = (typeof HEMISPHERES)[number]

export interface ViewState {
  atlas: string | null
  ids: string[]
  surface: Surface
  view: ViewPreset
  hemi: HemisphereChoice
  overlay: string | null
  opacity: number
}

export interface UrlError {
  param: string
  message: string
}

export interface DecodedViewState {
  state: ViewState
  errors: UrlError[]
  /** Parameters this version does not know, as their raw query text (`key=value`) in URL order, kept so a rewrite preserves them byte for byte. */
  unknown: string[]
  /** True when `v` is newer than this viewer reads: the URL must not be rewritten. */
  readOnly: boolean
}

export const DEFAULT_VIEW_STATE: ViewState = {
  atlas: null,
  ids: [],
  surface: 'inflated',
  view: 'lateral',
  hemi: 'both',
  overlay: null,
  opacity: 1,
}

const KNOWN_PARAMS = ['v', 'atlas', 'ids', 'surface', 'view', 'hemi', 'overlay', 'opacity']

const ATLAS_KEY = /^[A-Za-z0-9][A-Za-z0-9_-]*$/
const REGION_ID = /^[A-Za-z0-9][A-Za-z0-9_-]*:[A-Za-z0-9][A-Za-z0-9._-]*$/
const OVERLAY_SEGMENT = /^[A-Za-z0-9._ -]+$/
const DECIMAL = /^[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?$/
const WINDOWS_DEVICE = /^(con|prn|aux|nul|com[1-9]|lpt[1-9])$/i
export const MAX_IDS = 500
export const MAX_OVERLAY_LENGTH = 1024

export function isValidAtlasKey(atlas: string): boolean {
  return ATLAS_KEY.test(atlas)
}

export function isValidRegionId(id: string): boolean {
  return REGION_ID.test(id)
}

/**
 * Returns an error message, or null when the path passes the client-side check.
 * The check is advisory: the resolver must validate again and stay inside its roots.
 */
export function overlayPathError(path: string): string | null {
  if (path.length === 0) return 'empty path'
  if (path.length > MAX_OVERLAY_LENGTH) return 'path too long'
  if (path.includes('\0')) return 'NUL byte'
  if (path.includes('\\')) return 'backslash'
  if (/^[A-Za-z][A-Za-z0-9+.-]*:/.test(path)) return 'URL scheme or drive letter'
  if (path.startsWith('/') || path.startsWith('~')) return 'absolute path'
  if (path.includes('%')) return 'percent escape'
  for (const segment of path.split('/')) {
    if (segment === '') return 'empty segment'
    if (/^\.+$/.test(segment)) return 'dot segment'
    if (!OVERLAY_SEGMENT.test(segment)) return `character outside A-Z a-z 0-9 . _ - and space in "${segment}"`
    if (/^[. ]|[. ]$/.test(segment)) return 'segment starts or ends with a dot or space'
    if (segment.startsWith('-')) return 'segment starts with a dash'
    if (WINDOWS_DEVICE.test(segment.split('.')[0].replace(/ +$/, ''))) return 'Windows device name'
  }
  return null
}

/** True when a raw `key=value` piece names a parameter this version reads. */
function isKnownRawParam(piece: string): boolean {
  const rawKey = piece.split('=')[0].replace(/\+/g, ' ')
  let key = rawKey
  try {
    key = decodeURIComponent(rawKey)
  } catch {
    // An undecodable key is not a known name.
  }
  return KNOWN_PARAMS.includes(key)
}

function oneOf<T extends string>(values: readonly T[], raw: string): T | null {
  return (values as readonly string[]).includes(raw) ? (raw as T) : null
}

/** Fixed-point text with at most 3 decimals and no trailing zeros. */
function formatOpacity(opacity: number): string {
  return opacity.toFixed(3).replace(/\.?0+$/, '') || '0'
}

/**
 * Builds the query string. Throws on a value the decoder would reject, so a bad
 * link is never produced. `preserve` appends unknown parameters from a decoded URL.
 */
export function encodeViewState(
  state: Partial<ViewState>,
  preserve: readonly string[] = [],
): string {
  const full: ViewState = { ...DEFAULT_VIEW_STATE, ...state }
  const params = new URLSearchParams()
  params.set('v', String(URL_STATE_VERSION))
  if (full.atlas !== null) {
    if (!isValidAtlasKey(full.atlas)) throw new Error(`invalid atlas key "${full.atlas}"`)
    params.set('atlas', full.atlas)
  }
  for (const id of full.ids) {
    if (!isValidRegionId(id)) throw new Error(`invalid region id "${id}"`)
  }
  if (full.ids.length > MAX_IDS) throw new Error(`more than ${MAX_IDS} ids`)
  if (full.ids.length > 0) params.set('ids', full.ids.join(','))
  if (!(SURFACES as readonly string[]).includes(full.surface)) throw new Error(`unknown surface "${full.surface}"`)
  if (!(VIEWS as readonly string[]).includes(full.view)) throw new Error(`unknown view "${full.view}"`)
  if (!(HEMISPHERES as readonly string[]).includes(full.hemi)) throw new Error(`unknown hemisphere "${full.hemi}"`)
  if (full.surface !== DEFAULT_VIEW_STATE.surface) params.set('surface', full.surface)
  if (full.view !== DEFAULT_VIEW_STATE.view) params.set('view', full.view)
  if (full.hemi !== DEFAULT_VIEW_STATE.hemi) params.set('hemi', full.hemi)
  if (full.overlay !== null) {
    const problem = overlayPathError(full.overlay)
    if (problem) throw new Error(`invalid overlay path: ${problem}`)
    params.set('overlay', full.overlay)
  }
  if (!Number.isFinite(full.opacity) || full.opacity < 0 || full.opacity > 1) {
    throw new Error(`invalid opacity ${String(full.opacity)}`)
  }
  const opacity = formatOpacity(full.opacity)
  if (Number(opacity) !== DEFAULT_VIEW_STATE.opacity) params.set('opacity', opacity)
  // Keep commas, colons and slashes readable; they are not ambiguous in a query value.
  const known = params.toString().replace(/%2C/gi, ',').replace(/%3A/gi, ':').replace(/%2F/gi, '/')
  return [known, ...preserve.filter((piece) => !isKnownRawParam(piece))].join('&')
}

export function decodeViewState(search: string): DecodedViewState {
  const errors: UrlError[] = []
  const state: ViewState = { ...DEFAULT_VIEW_STATE, ids: [] }
  const params = new URLSearchParams(search)
  const fail = (param: string, message: string) => errors.push({ param, message })
  let readOnly = false

  const unknown = search
    .replace(/^\?/, '')
    .split('&')
    .filter((piece) => piece !== '' && !isKnownRawParam(piece))
  const reported = new Set<string>()
  for (const key of params.keys()) {
    if (!KNOWN_PARAMS.includes(key)) {
      if (!reported.has(key)) {
        reported.add(key)
        fail(key, 'unknown parameter ignored')
      }
    }
  }
  for (const key of KNOWN_PARAMS) {
    if (params.getAll(key).length > 1) fail(key, 'repeated parameter; first value used')
  }

  if (params.has('v')) {
    const raw = params.get('v') as string
    if (!/^\d+$/.test(raw)) fail('v', `invalid version "${raw}"`)
    else if (Number(raw) > URL_STATE_VERSION) {
      readOnly = true
      fail('v', `newer URL version ${raw}; this viewer reads version ${URL_STATE_VERSION}`)
    } else if (Number(raw) !== URL_STATE_VERSION) fail('v', `unsupported version ${raw}`)
  }

  const atlas = params.get('atlas')
  if (atlas !== null) {
    if (isValidAtlasKey(atlas)) state.atlas = atlas
    else fail('atlas', `invalid atlas key "${atlas}"`)
  }

  const idsRaw = params.get('ids')
  if (idsRaw !== null && idsRaw !== '') {
    const seen = new Set<string>()
    let tooMany = false
    for (const id of idsRaw.split(',')) {
      if (id.startsWith('proxy:')) {
        // Links made while the viewer had 12 placeholder regions: nothing draws them any more.
        fail('ids', `"${id}" names a removed placeholder region and is ignored`)
      } else if (!isValidRegionId(id)) {
        fail('ids', `invalid region id "${id}"`)
      } else if (state.ids.length >= MAX_IDS) {
        tooMany = true
      } else if (!seen.has(id)) {
        seen.add(id)
        state.ids.push(id)
      }
    }
    if (tooMany) fail('ids', `more than ${MAX_IDS} ids; extra ids dropped`)
  }

  const surface = params.get('surface')
  if (surface !== null) {
    const ok = oneOf(SURFACES, surface)
    if (ok) state.surface = ok
    else fail('surface', `unknown surface "${surface}"`)
  }

  const view = params.get('view')
  if (view !== null) {
    const ok = oneOf(VIEWS, view)
    if (ok) state.view = ok
    else fail('view', `unknown view "${view}"`)
  }

  const hemi = params.get('hemi')
  if (hemi !== null) {
    const ok = oneOf(HEMISPHERES, hemi)
    if (ok) state.hemi = ok
    else fail('hemi', `unknown hemisphere "${hemi}"`)
  }

  const overlay = params.get('overlay')
  if (overlay !== null) {
    const problem = overlayPathError(overlay)
    if (problem) fail('overlay', `rejected overlay path: ${problem}`)
    else state.overlay = overlay
  }

  const opacity = params.get('opacity')
  if (opacity !== null) {
    const n = DECIMAL.test(opacity) ? Number(opacity) : NaN
    if (!Number.isFinite(n)) fail('opacity', `invalid opacity "${opacity.slice(0, 40)}"`)
    else if (n > 1) {
      state.opacity = 1
      fail('opacity', 'opacity above 1; clamped to 1')
    } else if (n < 0) {
      state.opacity = 0
      fail('opacity', 'opacity below 0; clamped to 0')
    } else state.opacity = n + 0
  }

  return { state, errors, unknown, readOnly }
}
