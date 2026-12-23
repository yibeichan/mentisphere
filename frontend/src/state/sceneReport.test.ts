// SPDX-License-Identifier: Apache-2.0
import { describe, expect, it } from 'vitest'
import { fillsContainer, sceneStatus, type SceneReport } from './sceneReport'

const drawn: SceneReport = { key: 'a', drawn: true, problems: [] }

describe('sceneStatus', () => {
  it('is ready only when the requested view has been drawn', () => {
    expect(sceneStatus('a', false, null, [], drawn).state).toBe('ready')
    expect(sceneStatus('a', false, null, [], { ...drawn, drawn: false }).state).toBe('loading')
    expect(sceneStatus('a', false, null, [], null).state).toBe('loading')
    expect(sceneStatus('a', true, null, [], drawn).state).toBe('loading')
  })

  it('is loading again while a newer view has not been drawn', () => {
    expect(sceneStatus('b', false, null, [], drawn).state).toBe('loading')
  })

  it('reports a data failure, a URL problem and a scene problem as errors', () => {
    expect(sceneStatus('a', false, 'no data', [], null)).toEqual({ state: 'error', problems: ['no data'] })
    expect(sceneStatus('a', false, null, ['view: unknown'], drawn)).toEqual({ state: 'error', problems: ['view: unknown'] })
    expect(sceneStatus('a', false, null, [], { ...drawn, problems: ['not shown'] })).toEqual({ state: 'error', problems: ['not shown'] })
  })
})

describe('fillsContainer', () => {
  it('is false once the container has another size than the canvas was drawn at', () => {
    expect(fillsContainer([800, 600], { width: 800.4, height: 600 })).toBe(true)
    expect(fillsContainer([800, 600], { width: 800, height: 636 })).toBe(false)
    expect(fillsContainer([800, 600], { width: 799, height: 600 })).toBe(false)
  })
})
