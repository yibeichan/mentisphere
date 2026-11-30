// SPDX-License-Identifier: Apache-2.0
import fs from 'node:fs'
import http from 'node:http'
import os from 'node:os'
import path from 'node:path'
import type { AddressInfo } from 'node:net'
import { afterAll, beforeAll, describe, expect, it } from 'vitest'
import { dataMiddleware, describeRoot, layoutRelativePath, resolveDataFile } from './mentiDataPlugin'

let tmp: string
let root: string
let outside: string
let server: http.Server
let port: number

beforeAll(async () => {
  tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'menti-data-test-'))
  root = path.join(tmp, 'data')
  outside = path.join(tmp, 'outside')
  fs.mkdirSync(path.join(root, 'labels/demo/demo-surf'), { recursive: true })
  fs.mkdirSync(path.join(root, 'surfaces/demo-surf'), { recursive: true })
  fs.mkdirSync(outside)
  fs.writeFileSync(path.join(root, 'catalog.json'), '{"atlases":[]}')
  fs.writeFileSync(path.join(root, 'labels/demo/demo-surf/L.labels.bin'), Buffer.from([1, 0, 0, 0]))
  fs.writeFileSync(path.join(root, 'surfaces/demo-surf/L.inflated.glb'), 'glb')
  fs.writeFileSync(path.join(root, 'notes.txt'), 'not in the layout')
  fs.writeFileSync(path.join(root, 'labels/demo/secret.json'), 'not in the layout')
  fs.writeFileSync(path.join(outside, 'secret.json'), 'outside the folder')
  // A layout-shaped name that points out of the folder.
  fs.symlinkSync(path.join(outside, 'secret.json'), path.join(root, 'labels/demo/table.json'))
  server = http.createServer((req, res) =>
    dataMiddleware(root)(req, res, () => {
      res.writeHead(200, { 'Content-Type': 'text/plain' })
      res.end('fallthrough')
    }),
  )
  await new Promise<void>((resolve) => server.listen(0, '127.0.0.1', resolve))
  port = (server.address() as AddressInfo).port
})

afterAll(async () => {
  await new Promise<void>((resolve) => server.close(() => resolve()))
  fs.rmSync(tmp, { recursive: true, force: true })
})

// fetch() would normalize `..`; a raw request sends the path exactly as written.
function raw(requestPath: string, method = 'GET'): Promise<{ status: number; body: string }> {
  return new Promise((resolve, reject) => {
    const req = http.request({ host: '127.0.0.1', port, path: requestPath, method }, (res) => {
      const chunks: Buffer[] = []
      res.on('data', (chunk: Buffer) => chunks.push(chunk))
      res.on('end', () => resolve({ status: res.statusCode ?? 0, body: Buffer.concat(chunks).toString() }))
    })
    req.on('error', reject)
    req.end()
  })
}

describe('layoutRelativePath', () => {
  it('accepts the layout paths', () => {
    for (const p of [
      'build-manifest.json',
      'catalog.json',
      'surfaces/fsLR-32k/L.inflated.glb',
      'surfaces/fsLR-32k/R.midthickness.coords.bin',
      'labels/hcpmmp1/table.json',
      'labels/hcpmmp1/fsLR-32k/R.labels.bin',
      'volumes/tian-s4/MNI152.nii.gz',
      'subcortex/tian-s4/blob_1.glb',
    ]) {
      expect(layoutRelativePath(`/data/${p}`)).toBe(p)
    }
  })

  it('ignores a query string', () => {
    expect(layoutRelativePath('/data/catalog.json?x=1')).toBe('catalog.json')
  })

  it('rejects traversal in every spelling', () => {
    for (const p of [
      '/data/../catalog.json',
      '/data/surfaces/../catalog.json',
      '/data/%2e%2e/catalog.json',
      '/data/%2E%2E%2Fcatalog.json',
      '/data/surfaces/demo-surf/..%2f..%2fcatalog.json',
      '/data/surfaces\\demo-surf\\L.inflated.glb',
      '/data//etc/passwd',
      '/data/catalog.json%00.png',
      '/data/catalog.json\u0000',
      '/data/surfaces/a..b/L.inflated.glb',
      '/data/.hidden',
      '/data/./catalog.json',
      '/etc/passwd',
      '/data',
      '/data/',
    ]) {
      expect(layoutRelativePath(p), p).toBeNull()
    }
  })

  it('rejects paths outside the layout', () => {
    for (const p of [
      '/data/notes.txt',
      '/data/labels/demo/secret.json',
      '/data/labels/demo/demo-surf/X.labels.bin',
      '/data/surfaces/demo-surf/L.inflated.glb.bak',
      '/data/surfaces/demo-surf/',
      '/data/surfaces',
    ]) {
      expect(layoutRelativePath(p), p).toBeNull()
    }
  })
})

describe('resolveDataFile', () => {
  it('returns the file for a layout path and null for a missing one', () => {
    expect(resolveDataFile(root, '/data/catalog.json')).toBe(fs.realpathSync(path.join(root, 'catalog.json')))
    expect(resolveDataFile(root, '/data/surfaces/demo-surf/R.inflated.glb')).toBeNull()
  })

  it('refuses a symlink that leaves the folder', () => {
    expect(resolveDataFile(root, '/data/labels/demo/table.json')).toBeNull()
  })

  it('refuses a directory', () => {
    expect(resolveDataFile(root, '/data/labels/demo/demo-surf/L.labels.bin')).not.toBeNull()
    fs.mkdirSync(path.join(root, 'subcortex/demo-sub/x.glb'), { recursive: true })
    expect(resolveDataFile(root, '/data/subcortex/demo-sub/x.glb')).toBeNull()
  })
})

describe('data middleware over HTTP', () => {
  it('serves layout files with unchanged bytes', async () => {
    const catalog = await raw('/data/catalog.json')
    expect(catalog).toEqual({ status: 200, body: '{"atlases":[]}' })
    const labels = await raw('/data/labels/demo/demo-surf/L.labels.bin')
    expect(labels.status).toBe(200)
    expect(Buffer.from(labels.body, 'latin1')).toEqual(Buffer.from([1, 0, 0, 0]))
  })

  it('answers 404 for non-layout files, escapes and symlinks out of the folder', async () => {
    for (const p of [
      '/data/notes.txt',
      '/data/../outside/secret.json',
      '/data/%2e%2e/outside/secret.json',
      '/data/labels/demo/table.json',
      '/data/labels/demo/',
      '/data/',
    ]) {
      const res = await raw(p)
      expect(res.status, p).toBe(404)
      expect(res.body, p).not.toContain('outside the folder')
    }
  })

  it('is read-only', async () => {
    expect((await raw('/data/catalog.json', 'POST')).status).toBe(405)
    expect((await raw('/data/catalog.json', 'DELETE')).status).toBe(405)
    expect((await raw('/data/catalog.json', 'HEAD')).status).toBe(200)
  })

  it('passes other paths on', async () => {
    expect(await raw('/index.html')).toEqual({ status: 200, body: 'fallthrough' })
  })

  it('answers 404 for everything when no folder is configured', async () => {
    const bare = http.createServer((req, res) => dataMiddleware(null)(req, res, () => res.end('fallthrough')))
    await new Promise<void>((resolve) => bare.listen(0, '127.0.0.1', resolve))
    const barePort = (bare.address() as AddressInfo).port
    const status = await new Promise<number>((resolve) => {
      http.get({ host: '127.0.0.1', port: barePort, path: '/data/catalog.json' }, (res) => {
        res.resume()
        resolve(res.statusCode ?? 0)
      })
    })
    await new Promise<void>((resolve) => bare.close(() => resolve()))
    expect(status).toBe(404)
  })
})

describe('describeRoot', () => {
  it('says so when MENTI_DATA is not set', () => {
    expect(describeRoot('', tmp)).toEqual({ root: null, message: expect.stringContaining('MENTI_DATA is not set') })
  })

  it('takes a relative path from the repository root, not from the working directory', () => {
    const result = describeRoot('data', tmp)
    expect(result.root).toBe(root)
    expect(result.message).toContain(root)
  })

  it('keeps an absolute path', () => {
    expect(describeRoot(root, '/somewhere/else').root).toBe(root)
  })

  it('serves nothing and says why for a missing folder or a file', () => {
    const missing = describeRoot('nope', tmp)
    expect(missing.root).toBeNull()
    expect(missing.message).toContain('not a folder')
    expect(describeRoot(path.join(root, 'catalog.json'), tmp).root).toBeNull()
  })
})
