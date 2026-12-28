// SPDX-License-Identifier: Apache-2.0
import { useEffect } from 'react'
import { Canvas } from '@react-three/fiber'
import SurfaceStage from './components/BrainViewer/SurfaceStage'
import DataBanner from './components/Controls/DataBanner'
import NoDataPanel from './components/Controls/NoDataPanel'
import SurfaceControls from './components/Controls/SurfaceControls'
import SurfaceController from './components/Controls/SurfaceController'
import SceneStatus from './components/Controls/SceneStatus'
import SurfaceInfoPanel from './components/InfoPanel/SurfaceInfoPanel'
import RegionSearch from './components/SearchBar/RegionSearch'
import UrlNotice from './components/Controls/UrlNotice'
import { useDataStore } from './data/dataStore'
import { useSurfaceSource } from './data/useSurfaceSource'
import { useBrainStore } from './store/brainStore'

type Mode = 'loading' | 'surface' | 'unavailable' | 'error'

function App() {
  const selectAtlasRegion = useBrainStore((state) => state.selectAtlasRegion)
  const indexStatus = useDataStore((state) => state.index.status)
  const source = useSurfaceSource()

  useEffect(() => {
    void useDataStore.getState().loadIndex()
  }, [])

  const mode: Mode = indexStatus === 'loading' ? 'loading' : indexStatus === 'ready' ? 'surface' : indexStatus === 'error' ? 'error' : 'unavailable'

  return (
    <div className="w-full h-screen flex bg-slate-100 text-slate-950">
      <main className="flex-1 flex flex-col min-w-0">
        <DataBanner />
        <div className="flex-1 relative min-h-0">
          {mode === 'surface' ? <RegionSearch /> : null}
          {mode === 'surface' ? <SurfaceControls /> : null}
          {mode === 'surface' ? <SurfaceController /> : null}
          <UrlNotice />
          <SceneStatus />
          {/* A new canvas per mode, so the camera (z-up RAS space) is set up fresh when the surface appears. */}
          {mode === 'unavailable' ? (
            <NoDataPanel />
          ) : (
          <Canvas
            key={mode}
            camera={{ position: [0, 0, 300], up: [0, 0, 1], fov: 45 }}
            onPointerMissed={() => {
              if (mode === 'surface' && source) selectAtlasRegion(source.atlas.key, null)
            }}
          >
            <color attach="background" args={['#eef2f7']} />
            <ambientLight intensity={0.65} />
            <directionalLight position={[40, 50, 60]} intensity={1.1} />
            <directionalLight position={[-30, -20, 40]} intensity={0.35} />
            {mode === 'surface' ? <SurfaceStage /> : null}
          </Canvas>
          )}
        </div>
      </main>
      {mode === 'surface' ? <SurfaceInfoPanel /> : null}
    </div>
  )
}

export default App
