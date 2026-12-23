// SPDX-License-Identifier: Apache-2.0
// Whether the scene the URL asks for is really on screen. A headless capture (`menti snap`) reads
// the result from the #menti-scene element (components/Controls/SceneStatus.tsx). Any kind of scene
// reports through components/BrainViewer/FrameReport.tsx.
import { create } from 'zustand'
import type { BrainState } from '@/store/brainStore'

export interface SceneReport {
  /** The view this report is about (viewKey); a report about another view is out of date. */
  key: string
  /** True once frames with the complete scene have been rendered. */
  drawn: boolean
  /** Why the scene cannot be drawn, or what the view asks for and the scene does not show. */
  problems: readonly string[]
}

export const useSceneReport = create<{ report: SceneReport | null }>(() => ({ report: null }))

/** Everything of the view state that decides what is drawn. */
export function viewKey(state: BrainState): string {
  const { atlas, ids, surface, view, viewRequest, hemi, overlay, opacity } = state
  return JSON.stringify([atlas, ids, surface, view, viewRequest, hemi, overlay, opacity])
}

export interface SceneStatus {
  state: 'loading' | 'ready' | 'error'
  problems: readonly string[]
}

/**
 * `failure` stops everything (no data folder, or one that cannot be used). `viewProblems` come from
 * the URL itself and hold for any scene.
 */
export function sceneStatus(
  key: string,
  indexLoading: boolean,
  failure: string | null,
  viewProblems: readonly string[],
  report: SceneReport | null,
): SceneStatus {
  if (failure !== null) return { state: 'error', problems: [failure, ...viewProblems] }
  if (indexLoading || report === null || report.key !== key) return { state: 'loading', problems: [] }
  const problems = [...viewProblems, ...report.problems]
  if (problems.length > 0) return { state: 'error', problems }
  return { state: report.drawn ? 'ready' : 'loading', problems }
}
