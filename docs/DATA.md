# Data

MentiSphere does not ship atlas files, surfaces or meshes. Licensed source files, built meshes and label arrays will live on your machine in `$MENTI_DATA`, outside git. Your own result files stay where they are.

## The data folder

Set `MENTI_DATA` to a local folder that is not inside a git checkout. The pipeline stages that use it are not implemented yet; today only the manifest check below exists. The folder is planned to hold:

- downloaded source files (surfaces, atlases, templates),
- built meshes and label arrays produced by the pipeline,
- caches.

Your own result files (parcel tables, CIFTI, GIFTI) will be read from the local paths you give. They are never copied into the repository or into this folder.

## Source manifest

`pipeline/sources.yaml` lists every external source. Each entry has:

| Field | Meaning |
| --- | --- |
| `key` | Unique short name, for example `hcpmmp1`. |
| `kind` | What the source is, such as a surface or an atlas. |
| `name`, `version` | Full name and release. |
| `space` | Coordinate space of the data, for example `fsLR-32k`. |
| `license.name`, `license.url` | License or data use terms. |
| `license.local_use` | `true` if the terms allow using the files locally, `false` if they do not, `null` if not decided. |
| `license.copy_between_own_machines` | Whether you may copy the files between your own machines. Recorded for you; the build does not check it. |
| `license.redistribute` | Whether the files may be redistributed. Recorded for you; the build does not check it. |
| `license.attribution` | Required acknowledgement text. |
| `license.audited` | Date the terms were read and recorded. `null` means not audited. |
| `citation.text`, `citation.doi` | How to cite the source. |
| `acquisition` | How to obtain the file or file set, `fetch` or `manual` (below). |

Check the manifest from `pipeline/`:

```bash
uv run menti-pipeline check-sources sources.yaml
```

`check-sources` validates the file and reports each source as `buildable` or `not buildable`, followed by every missing condition.

## When a source is built

The pipeline will build a source only when all three hold:

1. the license is audited (`license.audited` is set),
2. `license.local_use` is `true`,
3. a `sha256` checksum is recorded for the acquired file. For a manual acquisition with a `files` list, every listed file needs its own checksum.

Otherwise the build will stop with a message naming each missing condition. `copy_between_own_machines` and `redistribute` are not part of this rule.

## Fetch and manual sources

A `fetch` source has a `url` and a `sha256`. The pipeline will download the file and verify the checksum. Download and verification are not implemented yet.

A `manual` source cannot be downloaded automatically, usually because the provider requires you to accept data use terms first. A single-file entry has an `instructions_url`, `filename` and `sha256`. For a collection, use `files` and record each relative filename with its own `sha256`:

```yaml
acquisition:
  mode: manual
  instructions_url: https://example.org/download
  files:
    - filename: data/component-a.dat
      sha256: null
    - filename: data/component-b.dat
      sha256: null
```

Download the files from the instructions page, accept any required terms, and keep them under exactly the listed relative paths. A source with any missing checksum remains unbuildable.

Some FreeSurfer sources consist of several files or directories (`fsaverage`, `dk`, `dkt`, `brodmann-fs-ba`, and `aseg-fsaverage`). The manifest supports a `files` list so each file can be checked separately. List the complete set of files required by a build before recording their checksums; a checksum for only one file does not verify the rest. The download stage will use the relative paths recorded in the manifest.

## What the data guard rejects

`scripts/check_no_data_files.py` runs in CI and checks every tracked file. It rejects:

- tracked symbolic links, whatever they point to,
- files with a data, mesh or archive suffix (for example `.nii`, `.nii.gz`, `.gii`, `.mgz`, `.annot`, `.glb`, `.npy`, `.csv`, `.tsv`, `.gz`, `.zip`, `.bin`, `.pial`), compared case-insensitively against the full suffix, and files whose content starts with gzip or zip bytes under any name,
- files larger than 1 MB,
- Git LFS pointers, and `.gitattributes` lines that set `filter=` or `working-tree-encoding=`, because the checked-out file would then differ from what git stores,
- tracked files that are missing or cannot be read,
- file names and text that match a leak pattern: participant identifiers (`NDAR`, an optional underscore, hyphen or space, and eight letters or digits, in any case, not preceded by a letter), and absolute home or cluster paths such as home directories (`/home/<user>`, `/Users/<user>`) and root-level cluster mounts (`orcd`, `scratch`, `net`, `mnt`, `nfs`, `gpfs`, `lustre`). Text is decoded leniently, so a stray non-UTF-8 byte does not hide a match, and text containing NUL bytes (UTF-16 or UTF-32) is scanned again with the NULs removed. The guard's own files are scanned too.

Run it locally:

```bash
python3.12 scripts/check_no_data_files.py
```

`scripts/data_guard_allow.txt` lists repo-relative paths that skip the size and leak checks. It cannot exempt a file from any other check. Keep real data in `$MENTI_DATA`.

## Built data folder layout

A built data folder (`$MENTI_DATA`, or the demo folder below) has this layout, version 0:

```
<root>/
  build-manifest.json   layout_version, demo flag, complete flag (demo builds), created (UTC ISO 8601), sources, tools
  catalog.json          atlases and regions (id, name, hemisphere, space, centroid, counts)
  surfaces/<template>/<hemi>.<surface>.glb          hemi is L or R
  surfaces/<template>/<hemi>.<surface>.coords.bin   float32 little-endian, n_vertices x 3
  labels/<atlas>/<template>/<hemi>.labels.bin       int32 little-endian per vertex, 0 = unlabeled
  labels/<atlas>/table.json                         index, label, id, name, hemisphere, color
  volumes/<atlas>/<space>.nii.gz                    integer label volume
  subcortex/<atlas>/<label>.glb                     one mesh per label of a volume atlas
```

Vertex order is the same in the GLB, the `coords.bin` and the `labels.bin` of one hemisphere and template. Label 0 means unlabeled and has no row in `table.json`. Region ids are `<atlas>:<label>`. Left hemisphere coordinates have negative x, right hemisphere positive x. A coordinate query is only answered in the atlas's own `space`.

## Synthetic demo dataset

When `$MENTI_DATA` is absent, tools use a small synthetic dataset generated by code in this repository. It holds a toy ellipsoid surface per hemisphere (template `demo-surf`, surfaces `midthickness` and `inflated`), a surface atlas `demo` of 8 octant parcels per hemisphere with unlabeled polar caps (octants follow the signs of the unit-sphere x, y and z of each vertex; a vertex exactly on x=0, y=0 or z=0 goes to the negative side), and a volume atlas `demo-sub` of three blobs in space `demo`. All names say they are synthetic ("Demo parcel 3 (L)"). Nothing in it comes from a real atlas or surface. The demo atlases carry the license `Apache-2.0` in `catalog.json`.

```bash
cd pipeline
uv run menti-pipeline build-demo <outdir>
```

The output is deterministic: running the command twice gives byte-identical files on the same dependency versions (numpy and nibabel versions are recorded in `build-manifest.json`). The one value that changes is `created` in `build-manifest.json`. Pin it with `--created 2026-01-01T00:00:00Z` or the `MENTI_DEMO_CREATED` environment variable. Centroids and vertex and voxel counts in `catalog.json` are computed from the generated arrays. `build-demo` refuses a non-empty folder unless it already holds a demo build (`build-manifest.json` with `"demo": true`) and nothing else: any entry outside the set of paths it writes (a symbolic link counts as foreign) makes it refuse and list up to five of them. It never deletes files, so use a new folder when it refuses. It writes a provisional `build-manifest.json` with `"complete": false` first and the final one with `"complete": true` last, so an interrupted build is still recognised and can be rebuilt. `--created` and `MENTI_DEMO_CREATED` must be ISO 8601 timestamps with a timezone (for example `2026-01-01T00:00:00Z`); the manifest stores them in UTC as `YYYY-MM-DDTHH:MM:SSZ`. Naive times, date-only values and an empty value are errors. Write the output outside git; the data guard rejects `.glb`, `.bin` and `.nii.gz` files.

## Viewing a data folder in the app

The frontend draws the brain from a built data folder and fetches it only through relative `/data/<layout path>` URLs (see the layout above). Two servers provide that mapping: `menti serve`, and the development server of the frontend, which serves the folder named by `MENTI_DATA` and nothing else:

```bash
MENTI_DATA=/path/to/data-folder npm run dev
```

The same works with the demo dataset: build it into a new folder with `build-demo` (above) and point `MENTI_DATA` at it. The development server answers only the layout paths, read-only, with `404` for any other path, a path with `..`, `%`, a backslash or an empty segment, and a file that is a symbolic link out of the folder. With `MENTI_DATA` unset, every `/data/` request is a `404`.

What the viewer does with the folder:

- It reads `build-manifest.json` and `catalog.json`. When the manifest has `"demo": true`, a banner says the data is synthetic. A folder with `"complete": false`, a different `layout_version` or an unreadable file is not used.
- It lists the surface atlases of the catalog in the atlas switch and colors both hemispheres by the selected atlas, with unlabeled vertices in neutral gray. The URL parameters `atlas`, `surface` (`midthickness` or `inflated`), `hemi`, `view` and `ids` select what is shown, as described in [URL_STATE.md](URL_STATE.md).
- Dragging turns the brain and never changes the selection. The camera stays where you leave it, also when you switch to another atlas on the same surface. Choosing a view (also the current one), another hemisphere or another surface frames the brain again.
- A click selects the region of the nearest vertex of the clicked triangle and sets `ids` to that region id (ids of other atlases stay). The selected region keeps its colors and the rest of the surface fades. The side panel shows the id, name, atlas, hemisphere, license and citation of the atlas.
- It refuses to draw, with an error message, when a label file has a different number of values than the surface has vertices, when a label is not in `table.json`, or when a label belongs to the other hemisphere in `table.json`.
- A lateral view with both hemispheres looks from the right. A medial view with both hemispheres hides the right (near) hemisphere so the left hemisphere's inner wall is visible; `hemi` in the URL stays `both`. With `hemi=left` or `hemi=right` only that hemisphere is drawn, and a selected region on the other one is named in the side panel as not drawn.
- `surface` can be `midthickness`, `inflated` or `veryinflated` (the last has no button); a surface file the folder lacks is reported as missing. For `midthickness`, the mean x of the left mesh must be negative and of the right mesh positive, or the viewer refuses the folder (the mesh files may be swapped).
- On load it checks that `catalog.json` and each surface atlas's `table.json` agree on region ids, labels, indices, names and hemispheres, and that atlas keys and region ids are valid in a link; the side panel shows the table's values.
- Volume atlases and subcortical meshes are not drawn yet.

When nothing is served at `/data/` (both `build-manifest.json` and `catalog.json` are missing, or the server answers with its HTML page), the viewer shows a page that says no data folder is being served, with the commands to build the demo dataset and run with it. When the requests to `/data/` fail at the network level instead (server down), the page says the data folder could not be reached and gives the reason. When a folder is served but cannot be used (one of the two files missing, invalid JSON, `complete: false`, a different `layout_version`, a catalog without a surface atlas), the viewer shows an error and draws nothing.

`MENTI_DATA` may be absolute or relative; a relative path is taken from the repository root, not from the folder `npm` started in. The development server prints one line at startup (`menti-data: ...`) saying which folder it serves, or that `MENTI_DATA` is not set or is not a folder.

## Serving a data folder

`menti serve` (see `menti/README.md`) serves a built data folder to the app over HTTP:
`GET /data/<path>` returns a file of the layout (`catalog.json`, `build-manifest.json`,
`surfaces/`, `labels/`, `volumes/`, `subcortex/`), read-only and unchanged. Any regular file whose path matches
a layout pattern is served, whether or not the build produced it; every other path in that
folder is 404 and there are no listings. Other paths serve the built frontend. It listens on
`127.0.0.1:8765` by default, or on a Unix socket with `--uds`, and refuses a non-loopback host without
`--allow-remote`. The user's own result files are not served.
