// SPDX-License-Identifier: Apache-2.0
import { useDataStore } from '@/data/dataStore'
import { sceneStatus, useSceneReport, viewKey } from '@/state/sceneReport'
import { queryOf } from '@/state/urlSync'
import { useBrainStore } from '@/store/brainStore'

/** A hidden element that tells a program reading the page whether the view of the URL is drawn. */
function SceneStatus() {
  const brain = useBrainStore()
  const index = useDataStore((state) => state.index)
  const report = useSceneReport((state) => state.report)

  const failure = index.status === 'error' ? index.message : index.status === 'unavailable' ? `no data: ${index.reason}` : null
  const viewProblems = brain.urlErrors.map((error) => `${error.param}: ${error.message}`)
  if (brain.overlay !== null) viewProblems.push('overlay: the viewer does not draw overlays yet')
  const { state, problems, size, frame } = sceneStatus(viewKey(brain), index.status === 'loading', failure, viewProblems, report)
  const query = queryOf(brain)

  return (
    <div
      hidden
      id="menti-scene"
      data-state={state}
      data-problems={JSON.stringify(problems)}
      data-query={'query' in query ? query.query : ''}
      data-size={size ? JSON.stringify(size) : undefined}
      data-frame={frame}
    />
  )
}

export default SceneStatus
