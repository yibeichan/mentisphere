// SPDX-License-Identifier: Apache-2.0
import { create } from 'zustand'
import { brainRegions, regionById } from '@/data/regions'
import { decodeViewState, MAX_IDS, type DecodedViewState, type HemisphereChoice, type Surface, type UrlError, type ViewPreset } from '@/state/viewUrl'
import { idsWithAtlasSelection } from '@/state/surfaceSelection'
import { presetToView, proxyIdToUrlId, urlIdToProxyId, viewToPreset } from '@/state/viewMapping'
import type { BrainRegion, BrainViewMode, CameraPreset, CameraPresetId, PanelMode, QuizFeedback } from '@/types/brain'

export const DEFAULT_CAMERA_TARGET: [number, number, number] = [0, -4, -4]

export const cameraPresets: CameraPreset[] = [
  { id: 'free', label: 'Free', position: [0, 0, 145], target: DEFAULT_CAMERA_TARGET },
  { id: 'left', label: 'Left', position: [-145, 0, 10], target: DEFAULT_CAMERA_TARGET },
  { id: 'right', label: 'Right', position: [145, 0, 10], target: DEFAULT_CAMERA_TARGET },
  { id: 'superior', label: 'Top', position: [0, 145, 20], target: DEFAULT_CAMERA_TARGET },
  { id: 'anterior', label: 'Front', position: [0, 38, 145], target: DEFAULT_CAMERA_TARGET },
  { id: 'posterior', label: 'Back', position: [0, -120, 96], target: DEFAULT_CAMERA_TARGET },
]

const quizRegionIds = ['hippocampus', 'amygdala', 'thalamus', 'basal-ganglia', 'insula', 'cerebellum']

export interface BrainState {
  atlas: string | null
  ids: string[]
  surface: Surface
  view: ViewPreset
  hemi: HemisphereChoice
  overlay: string | null
  opacity: number
  urlErrors: UrlError[]
  urlUnknown: string[]
  urlWriteError: string | null
  urlReadOnly: boolean
  regions: BrainRegion[]
  selectedRegionId: string | null
  hoveredRegionId: string | null
  searchQuery: string
  viewMode: BrainViewMode
  cameraPresetId: CameraPresetId
  cameraTarget: [number, number, number]
  panelMode: PanelMode
  quizTargetRegionId: string
  quizAnsweredCount: number
  quizCorrectCount: number
  quizFeedback: QuizFeedback | null
  setSelectedRegionId: (regionId: string | null) => void
  setHoveredRegionId: (regionId: string | null) => void
  setSearchQuery: (query: string) => void
  setViewMode: (viewMode: BrainViewMode) => void
  setCameraPresetId: (cameraPresetId: CameraPresetId) => void
  setPanelMode: (panelMode: PanelMode) => void
  answerQuiz: (selectedRegionId: string) => void
  nextQuizPrompt: () => void
  resetQuiz: () => void
  setAtlas: (atlas: string) => void
  setSurface: (surface: Surface) => void
  setView: (view: ViewPreset) => void
  setHemi: (hemi: HemisphereChoice) => void
  /** Selects one region of the drawn surface atlas (or clears it with null); other atlases' ids stay. */
  selectAtlasRegion: (atlas: string, id: string | null) => void
  applyUrl: (search: string) => void
  dismissUrlErrors: () => void
}

function proxyIdFrom(ids: string[]): string | null {
  return ids.map(urlIdToProxyId).find((id) => id !== null && regionById.has(id)) ?? null
}

/** Store fields that come from the URL query: used at load and on popstate. */
function stateFromUrl(search: string, decoded: DecodedViewState = decodeViewState(search)) {
  const { state } = decoded
  const selectedRegionId = proxyIdFrom(state.ids)
  const region = selectedRegionId ? (regionById.get(selectedRegionId) ?? null) : null
  return {
    atlas: state.atlas,
    ids: state.ids,
    surface: state.surface,
    view: state.view,
    hemi: state.hemi,
    overlay: state.overlay,
    opacity: state.opacity,
    urlErrors: decoded.errors,
    urlUnknown: decoded.unknown,
    urlWriteError: null,
    urlReadOnly: decoded.readOnly,
    selectedRegionId,
    cameraPresetId: viewToPreset(state.view, state.hemi),
    cameraTarget: region ? region.position : DEFAULT_CAMERA_TARGET,
  }
}

const initialUrl = stateFromUrl(typeof window === 'undefined' ? '' : window.location.search)

/**
 * Moves the proxy-region id with the selection and keeps every other id in place:
 * the new id replaces the previously selected one where it stood, or is appended.
 * When the new id is already listed, the previous selection is dropped so a reload
 * selects what the user chose last.
 */
export function idsWithSelection(ids: string[], previous: string | null, next: string | null): string[] {
  const prevUrl = previous ? proxyIdToUrlId(previous) : null
  const nextUrl = next ? proxyIdToUrlId(next) : null
  if (prevUrl === nextUrl) return ids
  if (nextUrl === null) return ids.filter((id) => id !== prevUrl)
  if (ids.includes(nextUrl)) return ids.filter((id) => id !== prevUrl)
  if (prevUrl !== null && ids.includes(prevUrl)) return ids.map((id) => (id === prevUrl ? nextUrl : id))
  // At the id cap a new selection replaces the last id, so the URL keeps updating.
  if (ids.length >= MAX_IDS) return [...ids.slice(0, -1), nextUrl]
  return [...ids, nextUrl]
}

export const useBrainStore = create<BrainState>((set) => ({
  ...initialUrl,
  regions: brainRegions,
  hoveredRegionId: null,
  searchQuery: '',
  viewMode: 'both',
  panelMode: 'learn',
  quizTargetRegionId: quizRegionIds[0],
  quizAnsweredCount: 0,
  quizCorrectCount: 0,
  quizFeedback: null,
  setSelectedRegionId: (selectedRegionId) =>
    set((state) => {
      const selectedRegion = getRegion(selectedRegionId)

      return {
        selectedRegionId,
        ids: idsWithSelection(state.ids, state.selectedRegionId, selectedRegionId),
        cameraTarget: selectedRegion ? selectedRegion.position : DEFAULT_CAMERA_TARGET,
      }
    }),
  setHoveredRegionId: (hoveredRegionId) => set({ hoveredRegionId }),
  setSearchQuery: (searchQuery) => set({ searchQuery }),
  setViewMode: (viewMode) => set({ viewMode }),
  setCameraPresetId: (cameraPresetId) =>
    // Free leaves the URL view alone: it means "no preset", and medial/inferior have no proxy preset.
    set(cameraPresetId === 'free' ? { cameraPresetId } : { cameraPresetId, ...presetToView(cameraPresetId) }),
  setPanelMode: (panelMode) =>
    // Quiz targets span every category, so force the full view to keep them clickable
    // regardless of the surface/deep filter the user last picked.
    set(panelMode === 'quiz' ? { panelMode, viewMode: 'both' } : { panelMode }),
  answerQuiz: (selectedRegionId) =>
    set((state) => {
      if (state.quizFeedback) {
        return {}
      }

      const isCorrect = selectedRegionId === state.quizTargetRegionId
      const selectedRegion = getRegion(selectedRegionId)

      return {
        selectedRegionId,
        ids: idsWithSelection(state.ids, state.selectedRegionId, selectedRegionId),
        cameraTarget: selectedRegion ? selectedRegion.position : state.cameraTarget,
        quizAnsweredCount: state.quizAnsweredCount + 1,
        quizCorrectCount: state.quizCorrectCount + (isCorrect ? 1 : 0),
        quizFeedback: {
          selectedRegionId,
          targetRegionId: state.quizTargetRegionId,
          isCorrect,
        },
      }
    }),
  nextQuizPrompt: () =>
    set((state) => {
      const currentIndex = quizRegionIds.indexOf(state.quizTargetRegionId)
      const nextIndex = (currentIndex + 1) % quizRegionIds.length

      return {
        quizTargetRegionId: quizRegionIds[nextIndex],
        quizFeedback: null,
        selectedRegionId: null,
        ids: idsWithSelection(state.ids, state.selectedRegionId, null),
        cameraTarget: DEFAULT_CAMERA_TARGET,
      }
    }),
  resetQuiz: () =>
    set((state) => ({
      ids: idsWithSelection(state.ids, state.selectedRegionId, null),
      quizTargetRegionId: quizRegionIds[0],
      quizAnsweredCount: 0,
      quizCorrectCount: 0,
      quizFeedback: null,
      selectedRegionId: null,
      cameraTarget: DEFAULT_CAMERA_TARGET,
    })),
  setAtlas: (atlas) => set({ atlas }),
  setSurface: (surface) => set({ surface }),
  setView: (view) => set((state) => ({ view, cameraPresetId: viewToPreset(view, state.hemi) })),
  setHemi: (hemi) => set((state) => ({ hemi, cameraPresetId: viewToPreset(state.view, hemi) })),
  selectAtlasRegion: (atlas, id) => set((state) => ({ ids: idsWithAtlasSelection(state.ids, atlas, id) })),
  applyUrl: (search) => set(stateFromUrl(search)),
  dismissUrlErrors: () => set({ urlErrors: [], urlWriteError: null }),
}))

export function getRegion(regionId: string | null): BrainRegion | null {
  if (!regionId) {
    return null
  }

  return regionById.get(regionId) ?? null
}

export function searchRegions(query: string): BrainRegion[] {
  const normalizedQuery = query.trim().toLowerCase()

  if (normalizedQuery.length < 2) {
    return []
  }

  return brainRegions.filter((region) => {
    const searchableText = [
      region.name,
      region.category,
      region.hemisphere,
      region.summary,
      ...region.functions,
      ...region.searchTerms,
    ]
      .join(' ')
      .toLowerCase()

    return searchableText.includes(normalizedQuery)
  })
}
