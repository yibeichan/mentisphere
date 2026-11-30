// SPDX-License-Identifier: Apache-2.0
import { useEffect } from 'react'
import { Canvas } from '@react-three/fiber'
import BrainViewer from './components/BrainViewer/BrainViewer'
import SceneCamera from './components/BrainViewer/SceneCamera'
import SurfaceStage from './components/BrainViewer/SurfaceStage'
import AtlasControls from './components/Controls/AtlasControls'
import DataBanner from './components/Controls/DataBanner'
import SurfaceControls from './components/Controls/SurfaceControls'
import SurfaceController from './components/Controls/SurfaceController'
import InfoPanel from './components/InfoPanel/InfoPanel'
import SurfaceInfoPanel from './components/InfoPanel/SurfaceInfoPanel'
import QuizPanel from './components/QuizPanel/QuizPanel'
import RegionSearch from './components/SearchBar/RegionSearch'
import SearchBar from './components/SearchBar/SearchBar'
import UrlNotice from './components/Controls/UrlNotice'
import { useDataStore } from './data/dataStore'
import { useSurfaceSource } from './data/useSurfaceSource'
import { useBrainStore } from './store/brainStore'

type Mode = 'loading' | 'surface' | 'proxy' | 'error'

function App() {
  const panelMode = useBrainStore((state) => state.panelMode)
  const selectAtlasRegion = useBrainStore((state) => state.selectAtlasRegion)
  const indexStatus = useDataStore((state) => state.index.status)
  const source = useSurfaceSource()

  useEffect(() => {
    void useDataStore.getState().loadIndex()
  }, [])

  const mode: Mode = indexStatus === 'loading' ? 'loading' : indexStatus === 'ready' ? 'surface' : indexStatus === 'error' ? 'error' : 'proxy'

  return (
    <div className="w-full h-screen flex bg-slate-100 text-slate-950">
      <main className="flex-1 flex flex-col min-w-0">
        <DataBanner />
        <div className="flex-1 relative min-h-0">
          {mode === 'proxy' ? <SearchBar /> : null}
          {mode === 'proxy' ? <AtlasControls /> : null}
          {mode === 'surface' ? <RegionSearch /> : null}
          {mode === 'surface' ? <SurfaceControls /> : null}
          {mode === 'surface' ? <SurfaceController /> : null}
          <UrlNotice />
          {/* A new canvas per mode: the surface scene is z-up (RAS) and the proxy scene is y-up. */}
          <Canvas
            key={mode}
            camera={mode === 'surface' ? { position: [0, 0, 300], up: [0, 0, 1], fov: 45 } : { position: [0, 0, 145], fov: 45 }}
            onPointerMissed={() => {
              if (mode === 'surface' && source) selectAtlasRegion(source.atlas.key, null)
            }}
          >
            <color attach="background" args={['#eef2f7']} />
            <ambientLight intensity={0.65} />
            <directionalLight position={[40, 50, 60]} intensity={1.1} />
            <directionalLight position={[-30, -20, 40]} intensity={0.35} />
            {mode === 'proxy' ? (
              <>
                <BrainViewer />
                <SceneCamera />
              </>
            ) : null}
            {mode === 'surface' ? <SurfaceStage /> : null}
          </Canvas>
        </div>
      </main>
      {mode === 'error' ? null : mode === 'surface' ? <SurfaceInfoPanel /> : panelMode === 'learn' ? <InfoPanel /> : <QuizPanel />}
    </div>
  )
}

export default App
