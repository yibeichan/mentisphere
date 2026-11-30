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
const MAX_IDS = 500
const MAX_OVERLAY_LENGTH = 1024

/** Returns an error message, or null when the path is a safe relative path. */
export function overlayPathError(path: string): string | null {
  if (path.length === 0) return 'empty path'
  if (path.length > MAX_OVERLAY_LENGTH) return 'path too long'
  if (path.includes('\0')) return 'NUL byte'
  if (path.includes('\\')) return 'backslash'
  if (/^[A-Za-z][A-Za-z0-9+.-]*:/.test(path)) return 'URL scheme or drive letter'
  if (path.startsWith('/') || path.startsWith('~')) return 'absolute path'
  if (Array.from(path).some((ch) => ch.charCodeAt(0) < 0x20 || ch.charCodeAt(0) === 0x7f)) return 'control character'
  if (path.includes('%')) return 'percent escape'
  const segments = path.split('/')
  if (segments.some((s) => s === '..')) return 'parent directory segment'
  if (segments.some((s) => s === '' || s === '.')) return 'empty or dot segment'
  return null
}

function oneOf<T extends string>(values: readonly T[], raw: string): T | null {
  return (values as readonly string[]).includes(raw) ? (raw as T) : null
}

export function encodeViewState(state: Partial<ViewState>): string {
  const full: ViewState = { ...DEFAULT_VIEW_STATE, ...state }
  const params = new URLSearchParams()
  params.set('v', String(URL_STATE_VERSION))
  if (full.atlas) params.set('atlas', full.atlas)
  if (full.ids.length > 0) params.set('ids', full.ids.join(','))
  if (full.surface !== DEFAULT_VIEW_STATE.surface) params.set('surface', full.surface)
  if (full.view !== DEFAULT_VIEW_STATE.view) params.set('view', full.view)
  if (full.hemi !== DEFAULT_VIEW_STATE.hemi) params.set('hemi', full.hemi)
  if (full.overlay) params.set('overlay', full.overlay)
  if (full.opacity !== DEFAULT_VIEW_STATE.opacity) params.set('opacity', String(full.opacity))
  // Keep commas and colons readable; they are not ambiguous in a query value.
  return params.toString().replace(/%2C/gi, ',').replace(/%3A/gi, ':').replace(/%2F/gi, '/')
}

export function decodeViewState(search: string): { state: ViewState; errors: UrlError[] } {
  const errors: UrlError[] = []
  const state: ViewState = { ...DEFAULT_VIEW_STATE, ids: [] }
  const params = new URLSearchParams(search)
  const fail = (param: string, message: string) => errors.push({ param, message })

  for (const key of new Set(params.keys())) {
    if (!KNOWN_PARAMS.includes(key)) fail(key, 'unknown parameter ignored')
  }
  for (const key of KNOWN_PARAMS) {
    if (params.getAll(key).length > 1) fail(key, 'repeated parameter; first value used')
  }

  if (params.has('v')) {
    const raw = params.get('v') as string
    if (!/^\d+$/.test(raw)) fail('v', `invalid version "${raw}"`)
    else if (Number(raw) !== URL_STATE_VERSION) {
      fail('v', `unsupported version ${raw}; this viewer reads version ${URL_STATE_VERSION}`)
    }
  }

  const atlas = params.get('atlas')
  if (atlas !== null) {
    if (ATLAS_KEY.test(atlas)) state.atlas = atlas
    else fail('atlas', `invalid atlas key "${atlas}"`)
  }

  const idsRaw = params.get('ids')
  if (idsRaw !== null && idsRaw !== '') {
    const seen = new Set<string>()
    let tooMany = false
    for (const id of idsRaw.split(',')) {
      if (!REGION_ID.test(id)) {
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
    if (/^(\d+\.?\d*|\.\d+)$/.test(opacity)) {
      const n = Number(opacity)
      if (n > 1) {
        state.opacity = 1
        fail('opacity', `opacity ${opacity} above 1; clamped to 1`)
      } else state.opacity = n
    } else fail('opacity', `invalid opacity "${opacity}"`)
  }

  return { state, errors }
}
