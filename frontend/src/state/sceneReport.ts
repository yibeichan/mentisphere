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
  /** The canvas size in CSS pixels that the scene was drawn at; set together with `drawn`. */
  size?: CanvasSize
  /** The renderer's frame count when the scene was marked drawn: another value is another drawing. */
  frame?: number
}

export type CanvasSize = readonly [width: number, height: number]

/** Whether a canvas drawn at `size` still fills a container that measures `box` now. */
export function fillsContainer(size: CanvasSize, box: { width: number; height: number }): boolean {
  return Math.abs(box.width - size[0]) < 1 && Math.abs(box.height - size[1]) < 1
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
  size?: CanvasSize
  frame?: number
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
  return report.drawn ? { state: 'ready', problems, size: report.size, frame: report.frame } : { state: 'loading', problems }
}
