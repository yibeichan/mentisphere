// SPDX-License-Identifier: Apache-2.0
import { useDataStore } from '@/data/dataStore'

const code = 'block overflow-x-auto rounded bg-slate-900 px-3 py-2 text-xs text-slate-100'

/** Shown when nothing is served at /data/: says so and how to get a data folder. */
function NoDataPanel() {
  const index = useDataStore((state) => state.index)
  const reason = index.status === 'unavailable' ? index.reason : ''
  const network = index.status === 'unavailable' && index.network

  return (
    <div role="status" aria-label="No data folder" className="flex h-full items-center justify-center overflow-y-auto p-6">
      <div className="w-full max-w-2xl space-y-4 rounded border border-slate-300 bg-white p-6 shadow-sm">
        <h1 className="text-xl font-semibold text-slate-950">
          {network ? 'The data folder could not be reached' : 'No data folder is being served'}
        </h1>
        {network ? (
          <p className="text-sm leading-6 text-slate-700">
            {`The request to /data/ failed (${reason}). Check that the server is running and reload. Nothing is drawn until the data can be read.`}
          </p>
        ) : (
          <p className="text-sm leading-6 text-slate-700">
            MentiSphere draws the brain from a built data folder, and none is available at <code>/data/</code>
            {reason ? ` (${reason})` : ''}. Nothing is drawn until one is.
          </p>
        )}
        <div className="space-y-2">
          <p className="text-sm font-semibold text-slate-900">Build the synthetic demo dataset</p>
          <code className={code}>cd pipeline &amp;&amp; uv run --locked menti-pipeline build-demo &lt;dir&gt;</code>
        </div>
        <div className="space-y-2">
          <p className="text-sm font-semibold text-slate-900">Then run the app with it</p>
          <code className={code}>MENTI_DATA=&lt;dir&gt; npm run dev</code>
          <p className="text-xs text-slate-500">or, for the built app and the command-line tool:</p>
          <code className={code}>menti serve --data &lt;dir&gt;</code>
        </div>
        <p className="text-xs leading-5 text-slate-600">
          Real atlases are built from licensed sources into a folder outside git. See docs/DATA.md in the repository for
          the layout, the demo dataset and how to build real data.
        </p>
      </div>
    </div>
  )
}

export default NoDataPanel
