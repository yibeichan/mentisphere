// SPDX-License-Identifier: Apache-2.0
import { useBrainStore } from '@/store/brainStore'

const MAX_SHOWN = 5
const MAX_LENGTH = 160

/** Plain-text notice for problems found while reading the URL. Values are rendered as text, never as HTML. */
function UrlNotice() {
  const errors = useBrainStore((state) => state.urlErrors)
  const readOnly = useBrainStore((state) => state.urlReadOnly)
  const writeError = useBrainStore((state) => state.urlWriteError)
  const dismiss = useBrainStore((state) => state.dismissUrlErrors)

  if (errors.length === 0 && writeError === null) {
    return null
  }

  return (
    <div
      role="status"
      aria-label="URL notice"
      className="absolute top-4 right-4 z-20 w-80 max-w-[calc(100vw-2rem)] rounded border border-amber-300 bg-amber-50 p-3 text-xs text-amber-950 shadow-sm"
    >
      <div className="flex items-start justify-between gap-2">
        <p className="font-semibold">About this link</p>
        <button type="button" className="rounded px-2 py-0.5 hover:bg-amber-100" onClick={dismiss}>
          Dismiss
        </button>
      </div>
      {readOnly ? <p className="mt-1">The address bar is left unchanged for this link.</p> : null}
      {writeError ? <p className="mt-1">{`Note: ${writeError}`.slice(0, MAX_LENGTH)}</p> : null}
      <ul className="mt-1 list-disc pl-4">
        {errors.slice(0, MAX_SHOWN).map((error, index) => (
          <li key={index}>{`${error.param}: ${error.message}`.slice(0, MAX_LENGTH)}</li>
        ))}
      </ul>
      {errors.length > MAX_SHOWN ? <p className="mt-1">{`${errors.length - MAX_SHOWN} more`}</p> : null}
    </div>
  )
}

export default UrlNotice
