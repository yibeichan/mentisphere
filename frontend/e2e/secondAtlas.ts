// SPDX-License-Identifier: Apache-2.0
import fs from 'node:fs'
import path from 'node:path'

interface Row {
  label: string
  id: string
  name: string
  color: string
  [key: string]: unknown
}

/**
 * Adds a second surface atlas, `demo2`, to a freshly built demo folder so the atlas switch has
 * something to switch to. It reuses the demo label arrays under new ids, names and rotated
 * colors. Written at test time into the temporary folder; nothing is committed.
 */
export function addSecondAtlas(folder: string): void {
  const readJson = (rel: string) => JSON.parse(fs.readFileSync(path.join(folder, rel), 'utf8'))
  const table: Row[] = readJson('labels/demo/table.json')
  const second = table.map((row, i) => ({
    ...row,
    id: `demo2:${row.label}`,
    name: `Second demo parcel ${row.label}`,
    color: table[(i + 3) % table.length].color,
  }))
  fs.mkdirSync(path.join(folder, 'labels/demo2/demo-surf'), { recursive: true })
  fs.writeFileSync(path.join(folder, 'labels/demo2/table.json'), JSON.stringify(second))
  for (const hemi of ['L', 'R']) {
    fs.copyFileSync(
      path.join(folder, `labels/demo/demo-surf/${hemi}.labels.bin`),
      path.join(folder, `labels/demo2/demo-surf/${hemi}.labels.bin`),
    )
  }
  const catalog = readJson('catalog.json')
  const demoAtlas = catalog.atlases.find((atlas: { key: string }) => atlas.key === 'demo')
  catalog.atlases.push({ ...demoAtlas, key: 'demo2', name: 'Second demo parcellation (synthetic)' })
  const extra = catalog.regions
    .filter((region: { atlas: string }) => region.atlas === 'demo')
    .map((region: { label: string }) => {
      const row = second.find((candidate) => candidate.label === region.label) as Row
      return { ...region, id: row.id, atlas: 'demo2', name: row.name }
    })
  catalog.regions.push(...extra)
  fs.writeFileSync(path.join(folder, 'catalog.json'), JSON.stringify(catalog))
}
