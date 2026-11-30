// SPDX-License-Identifier: Apache-2.0
// Dev and e2e only: serves the data folder named by MENTI_DATA at /data/<layout path>,
// the same mapping `menti serve` implements. This is a local listener, so it serves
// only the files of the documented layout (docs/DATA.md), read-only, and answers 404
// for everything else.
import fs from 'node:fs'
import path from 'node:path'
import type { IncomingMessage, ServerResponse } from 'node:http'
import type { Connect, Plugin } from 'vite'

export const DATA_PREFIX = '/data/'

const SEG = '[A-Za-z0-9][A-Za-z0-9._-]*'
const LAYOUT: RegExp[] = [
  /^build-manifest\.json$/,
  /^catalog\.json$/,
  new RegExp(`^surfaces/${SEG}/[LR]\\.${SEG}\\.(glb|coords\\.bin)$`),
  new RegExp(`^labels/${SEG}/table\\.json$`),
  new RegExp(`^labels/${SEG}/${SEG}/[LR]\\.labels\\.bin$`),
  new RegExp(`^volumes/${SEG}/${SEG}\\.nii\\.gz$`),
  new RegExp(`^subcortex/${SEG}/${SEG}\\.glb$`),
]

const CONTENT_TYPES: Record<string, string> = {
  '.json': 'application/json',
  '.glb': 'model/gltf-binary',
  '.bin': 'application/octet-stream',
  '.gz': 'application/gzip',
}

/**
 * The layout-relative path for a request URL, or null. The check runs on the raw text
 * and never decodes it: any `%`, backslash, NUL, `..`, empty segment or absolute path is
 * refused, and what remains must match one of the layout patterns.
 */
export function layoutRelativePath(requestUrl: string): string | null {
  const urlPath = requestUrl.split('?')[0]
  if (!urlPath.startsWith(DATA_PREFIX)) return null
  const rel = urlPath.slice(DATA_PREFIX.length)
  if (rel.length === 0 || rel.length > 512) return null
  if (/[%\\]/.test(rel) || rel.includes(String.fromCharCode(0)) || rel.includes('..') || rel.startsWith('/') || rel.includes('//')) return null
  return LAYOUT.some((pattern) => pattern.test(rel)) ? rel : null
}

function inside(root: string, candidate: string): boolean {
  return candidate.startsWith(root + path.sep)
}

/** Absolute path of the regular file for a request URL, or null; symlinks may not leave the folder. */
export function resolveDataFile(root: string, requestUrl: string): string | null {
  const rel = layoutRelativePath(requestUrl)
  if (rel === null) return null
  try {
    const rootReal = fs.realpathSync(root)
    const candidate = path.resolve(rootReal, ...rel.split('/'))
    if (!inside(rootReal, candidate)) return null
    const real = fs.realpathSync(candidate)
    if (!inside(rootReal, real)) return null
    return fs.statSync(real).isFile() ? real : null
  } catch {
    return null
  }
}

function reply(res: ServerResponse, status: number, body: string, extra: Record<string, string> = {}): void {
  res.writeHead(status, { 'Content-Type': 'text/plain; charset=utf-8', 'X-Content-Type-Options': 'nosniff', ...extra })
  res.end(body)
}

export function dataMiddleware(root: string | null): Connect.NextHandleFunction {
  return (req: IncomingMessage, res: ServerResponse, next: Connect.NextFunction) => {
    const url = req.url ?? ''
    if (url !== '/data' && !url.startsWith(DATA_PREFIX)) {
      next()
      return
    }
    if (req.method !== 'GET' && req.method !== 'HEAD') {
      reply(res, 405, 'method not allowed', { Allow: 'GET, HEAD' })
      return
    }
    const file = root === null ? null : resolveDataFile(root, url)
    if (file === null) {
      reply(res, 404, 'not found')
      return
    }
    const stat = fs.statSync(file)
    res.writeHead(200, {
      'Content-Type': CONTENT_TYPES[path.extname(file)] ?? 'application/octet-stream',
      'Content-Length': String(stat.size),
      'Cache-Control': 'no-store',
      'X-Content-Type-Options': 'nosniff',
    })
    if (req.method === 'HEAD') {
      res.end()
      return
    }
    const stream = fs.createReadStream(file)
    stream.on('error', () => res.destroy())
    stream.pipe(res)
  }
}

/**
 * The folder to serve and a one-line description for the dev server log. A relative path is
 * taken from the repository root (not from wherever npm happened to start), an unset value,
 * a missing folder or a non-folder serves nothing.
 */
export function describeRoot(configured: string, repoRoot: string): { root: string | null; message: string } {
  if (!configured) return { root: null, message: 'MENTI_DATA is not set: /data/ answers 404 and the app shows its placeholder regions' }
  const root = path.resolve(repoRoot, configured)
  let isDirectory = false
  try {
    isDirectory = fs.statSync(root).isDirectory()
  } catch {
    // not there
  }
  if (!isDirectory) return { root: null, message: `MENTI_DATA=${configured} resolves to ${root}, which is not a folder: /data/ answers 404` }
  return { root, message: `serving /data/ from ${root}` }
}

/** Reads MENTI_DATA when the server starts; with it unset or unusable every /data/ request is a 404. */
export function mentiData(options: { root?: string | null } = {}): Plugin {
  let current: string | null = options.root !== undefined && options.root !== null ? path.resolve(options.root) : null
  const serve: Connect.NextHandleFunction = (req, res, next) => dataMiddleware(current)(req, res, next)
  return {
    name: 'menti-data',
    configResolved(config) {
      if (options.root !== undefined) return
      const { root, message } = describeRoot(process.env.MENTI_DATA ?? '', path.resolve(config.root, '..'))
      current = root
      if (config.command === 'serve') config.logger.info(`  menti-data: ${message}`)
    },
    configureServer(server) {
      // Registered directly (not after the internals) so the SPA fallback never answers /data/.
      server.middlewares.use(serve)
    },
    configurePreviewServer(server) {
      server.middlewares.use(serve)
    },
  }
}
