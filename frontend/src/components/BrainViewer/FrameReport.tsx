// SPDX-License-Identifier: Apache-2.0
import { useEffect, useRef, useState } from 'react'
import { useFrame, useThree } from '@react-three/fiber'
import { Vector2 } from 'three'
import { fillsContainer, useSceneReport, viewKey, type CanvasSize } from '@/state/sceneReport'
import { useBrainStore } from '@/store/brainStore'

interface FrameReportProps {
  /** True when everything the view asks for is mounted in the scene. */
  complete: boolean
  problems: readonly string[]
}

/**
 * Says when the scene is on screen. Put it after the scene's meshes and camera: its effect then runs
 * after theirs, so the next frame renders the finished scene and the one after confirms that it did.
 *
 * The canvas learns of a new container size some time after the layout changes (a banner appearing,
 * say). The scene counts as drawn only while the size it was drawn at is the container's size.
 */
function FrameReport({ complete, problems }: FrameReportProps) {
  const key = useBrainStore(viewKey)
  const size = useThree((state) => state.size)
  const gl = useThree((state) => state.gl)
  const frames = useRef(0)
  const rendering = useRef<CanvasSize>([0, 0])
  const [lost, setLost] = useState(false)
  const text = JSON.stringify(lost ? [...problems, 'the WebGL context was lost'] : problems)

  // Also after the scene was reported drawn: the canvas goes blank when the context is lost.
  useEffect(() => {
    const onLost = () => setLost(true)
    gl.domElement.addEventListener('webglcontextlost', onLost)
    return () => gl.domElement.removeEventListener('webglcontextlost', onLost)
  }, [gl])

  useEffect(() => {
    frames.current = 0
    useSceneReport.setState({ report: { key, drawn: false, problems: JSON.parse(text) as string[] } })
  }, [key, size, complete, text])

  useEffect(() => () => useSceneReport.setState({ report: null }), [])

  useFrame(() => {
    const { report } = useSceneReport.getState()
    const container = gl.domElement.parentElement
    if (!complete || !report || report.key !== key || !container) return
    const box = container.getBoundingClientRect()
    if (report.drawn) {
      if (report.size && !fillsContainer(report.size, box)) {
        frames.current = 0
        useSceneReport.setState({ report: { ...report, drawn: false, size: undefined, frame: undefined } })
      }
      return
    }
    const { x, y } = gl.getSize(new Vector2())
    if (!fillsContainer([x, y], box)) {
      frames.current = 0
      return
    }
    // This frame's render comes next; the following frame confirms it was made at this size.
    if (frames.current === 0 || !fillsContainer(rendering.current, box)) {
      rendering.current = [x, y]
      frames.current = 1
      return
    }
    // gl.info still describes the previous frame here.
    const empty = gl.info.render.triangles === 0
    useSceneReport.setState({
      report: empty ? { ...report, problems: [...report.problems, 'nothing was drawn'] } : { ...report, drawn: true, size: rendering.current, frame: gl.info.render.frame },
    })
  })

  return null
}

export default FrameReport
