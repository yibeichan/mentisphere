// SPDX-License-Identifier: Apache-2.0
import { useEffect, useRef } from 'react'
import { useFrame, useThree } from '@react-three/fiber'
import { useSceneReport, viewKey } from '@/state/sceneReport'
import { useBrainStore } from '@/store/brainStore'

interface FrameReportProps {
  /** True when everything the view asks for is mounted in the scene. */
  complete: boolean
  problems: readonly string[]
}

/**
 * Says when the scene is on screen. Put it after the scene's meshes and camera: its effect then runs
 * after theirs, so the next frame renders the finished scene and the one after confirms that it did.
 */
function FrameReport({ complete, problems }: FrameReportProps) {
  const key = useBrainStore(viewKey)
  const size = useThree((state) => state.size)
  const gl = useThree((state) => state.gl)
  const frames = useRef(0)
  const text = JSON.stringify(problems)

  useEffect(() => {
    frames.current = 0
    useSceneReport.setState({ report: { key, drawn: false, problems: JSON.parse(text) as string[] } })
  }, [key, size, complete, text])

  useEffect(() => () => useSceneReport.setState({ report: null }), [])

  useFrame(() => {
    const { report } = useSceneReport.getState()
    if (!complete || !report || report.key !== key || report.drawn) return
    if (++frames.current < 2) return
    // gl.info still describes the previous frame here.
    const failed = gl.getContext().isContextLost() ? 'the WebGL context was lost' : gl.info.render.triangles === 0 ? 'nothing was drawn' : null
    useSceneReport.setState({ report: failed ? { ...report, problems: [...report.problems, failed] } : { ...report, drawn: true } })
  })

  return null
}

export default FrameReport
