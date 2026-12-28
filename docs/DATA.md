# Data

MentiSphere does not ship atlas files, surfaces or meshes. Licensed source files live in a sources folder and built meshes and label arrays in `$MENTI_DATA`, both on your machine outside git. Your own result files stay where they are.

## The data folder

Set `MENTI_DATA` to a local folder that is not inside a git checkout. It holds the built meshes and label arrays produced by the pipeline: the synthetic demo dataset (`build-demo`) and the fsLR dataset with the Tian S4 subcortical atlas (`build-fslr`). Source files are kept in a separate sources folder (below). The other sources in the manifest are not built yet.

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

The pipeline builds a source only when all three hold:

1. the license is audited (`license.audited` is set),
2. `license.local_use` is `true`,
3. a `sha256` checksum is recorded for the acquired file. For an acquisition with a `files` list (manual or fetch), every listed file needs its own checksum.

Otherwise the build stops with a message naming each missing condition. `copy_between_own_machines` and `redistribute` are not part of this rule.

## Fetch and manual sources

A `fetch` source has a `url` and a `sha256`, or a `files` list in which each entry has `filename`, `url` and `sha256` (not both forms). `fetch-sources` downloads and verifies the files (below). A single `url` is stored under the last segment of its path.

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

Some FreeSurfer sources consist of several files or directories (`fsaverage`, `dk`, `dkt`, `brodmann-fs-ba`, and `aseg-fsaverage`). The manifest supports a `files` list so each file can be checked separately. List the complete set of files required by a build before recording their checksums; a checksum for only one file does not verify the rest. Files are expected at `<sources dir>/<key>/<relative path>`. These FreeSurfer sources have no checksums yet and are not built.

## Sources folder and `fetch-sources`

Source files live in a sources folder of your choice, outside git, as `<sources dir>/<source key>/<filename>`. The folder is read by the builders and never modified by them. `fetch-sources` fills it for the sources that can be downloaded:

```bash
cd pipeline
uv run menti-pipeline fetch-sources --sources-dir <sources dir> [--manifest sources.yaml] [KEY...]
```

With no `KEY` it fetches every `fetch` source that passes the license and checksum gate and skips the others; a named key that is manual, unknown or not buildable is an error. Each file is downloaded over https only (a redirect to another scheme is refused) with a timeout and a size limit into a temporary file in the target folder, and renamed into place only after its sha256 matches. A file that is already there with the right checksum is kept; one with a different checksum is an error and is never overwritten.

## Building the fsLR dataset

`build-fslr` builds the fsLR 32k template with the HCP-MMP 1.0 and Schaefer 2018 atlases, and the Melbourne Subcortex Atlas (Tian 2020) scale IV as a volume atlas with meshes. It needs four sources, all of which must pass the gate above:

| Source key | Files in `<sources dir>/<key>/` | How to get them |
| --- | --- | --- |
| `fslr-hcp-s1200` | `S1200.{L,R}.{midthickness,inflated,very_inflated}_MSMAll.32k_fs_LR.surf.gii` (six files) | Manual: accept the HCP data use terms on the BALSA reference page <https://balsa.wustl.edu/reference/show/pkXDZ> and download these files. |
| `hcpmmp1` | the `Q1-Q6_RelatedValidation210.CorticalAreas_dil_Final_Final_Areas_Group_Colors.32k_fs_LR.dlabel.nii` file | Manual: BALSA study <https://balsa.wustl.edu/study/show/RVVG>. |
| `schaefer2018` | `Schaefer2018_{100,400}Parcels_{7,17}Networks_order.dlabel.nii` (four files) and `Yeo2011_{7,17}networks_N1000.split_components.glossary.csv` (two files, the authors' full words for the label abbreviations) | `fetch-sources`: pinned to a CBIG commit, not to `master`. |
| `tians4` | `Tian_Subcortex_S4_3T.nii`, `Tian_Subcortex_S4_3T_label.txt`, `Tian_Subcortex_S4_3T_COG.txt` | `fetch-sources`: pinned to a commit of <https://github.com/yetianmed/subcortex>. |

```bash
cd pipeline
uv run menti-pipeline fetch-sources --sources-dir <sources dir> schaefer2018 tians4
uv run menti-pipeline build-fslr <outdir> --sources-dir <sources dir> [--manifest sources.yaml] [--created 2026-01-01T00:00:00Z]
```

The sha256 of every file is checked before the file is parsed, and the same bytes are parsed. A missing file is reported with its path and, for a manual source, the instructions page. `<outdir>` must not exist or must be empty; nothing is ever deleted. As with `build-demo`, `build-manifest.json` is written first with `"complete": false` and last with `"complete": true`, and with a pinned `--created` the output is byte-identical between runs. `build-manifest.json` records `"demo": false`, each source's version and file checksums, and the tool versions.

The output has the template `fsLR-32k` with the surfaces `midthickness`, `inflated` and `veryinflated`, the surface atlases `hcpmmp1` (180 parcels per hemisphere), `schaefer100-7`, `schaefer100-17` (50 per hemisphere) and `schaefer400-7`, `schaefer400-17` (200 per hemisphere), and the volume atlas `tians4` (27 regions per hemisphere, below). Label indices are the files' own (HCP-MMP numbers the right hemisphere 1-180 and the left 181-360). A region label is the file's label without the `_ROI` suffix (HCP-MMP) or the `7Networks_`/`17Networks_` prefix (Schaefer), for example `hcpmmp1:L_V1` and `schaefer100-7:LH_Vis_1`. The `name` is the label without its hemisphere prefix and with underscores replaced by spaces, followed by the hemisphere, for example `V1 (L)`. For the Schaefer atlases the `name` has the full words of the authors' glossary instead: the network, the component when the network is split, and the parcel number, for example `visual 1 (L)` for `LH_Vis_1` and `control, lateral prefrontal cortex 1 (L)` for `LH_Cont_PFCl_1`. The glossary does not expand `S2`, so it stays as is. HCP-MMP abbreviations are not expanded. Colors are the files' own. `labels.bin` holds one value per surface vertex (32492 per hemisphere), placed through the vertex indices of the file's brain models; vertices the file does not cover, such as the medial wall of HCP-MMP, are 0. A region's centroid is the mean midthickness coordinate of its vertices. License and citation text (with the DOI) in `catalog.json` come from the manifest.

The build stops with an error, before it writes anything, when a source file fails these checks: vertex and triangle counts (32492 and 64980), identical triangles in the three surfaces of a hemisphere, finite coordinates, the hemisphere named in the GIFTI metadata, the sign of the mean x of each surface, the GIFTI geometric type matching the surface, a CIFTI file with exactly the left and right cortex surfaces of 32492 vertices, unique vertex indices in range, integer label values that all appear in the label table, label names whose hemisphere prefix agrees with the hemisphere of the vertices that carry them, the exact parcel count per hemisphere, no empty parcel, no repeated label or index, a glossary entry for every Schaefer label, and region ids valid in a link.

Catalog `space` is `MNI152NLin6Asym`: the HCP pipelines register the group average to the FSL MNI152 template, so a point in that space is looked up on the midthickness surface with no transform (`menti at ... --space MNI152NLin6Asym`). The surface files themselves carry no MNI space code. The dlabel files have a zero pixdim, which `nibabel.load` refuses, so the builder reads the NIfTI-2 header and the CIFTI extension itself.

### Subcortical atlas `tians4`

`volumes/tians4/MNI152NLin6Asym.nii.gz` holds the atlas's own 2 mm grid (91 x 109 x 91) and affine, with the labels stored as int16. `labels/tians4/table.json` and `catalog.json` have one region per label: index 1-54 as in the source, label and id as upstream (`tians4:HIP-head-m1-lh`), hemisphere from the `-lh` or `-rh` ending, and a `name` without that ending followed by the hemisphere (`HIP-head-m1 (L)`); abbreviations are not expanded. A region's centroid is the mean center of its voxels, and `n_voxels` its voxel count. Upstream provides no colors: the colors are assigned by this project, one per structure and shared by its left and right region, picked to be far apart from each other.

The build stops with an error, before it writes anything, unless all of this holds: the grid and affine above (sform, and qform when set); integer label values from 0 to 54; 54 distinct names, each valid in a link and ending in `-lh` or `-rh`, 27 of each; every label with at least one voxel; no voxel of an `-lh` label with x > 0 or of an `-rh` label with x < 0 (voxels at x = 0 are allowed); and the mean of each label's voxels within half a voxel, on every axis, of its line in the center file. The names must also pair up: lines n and n + 27 name the same structure.

What these checks do and do not cover: the center file gives the mean voxel index of each label rounded to a voxel, and holds no names. The center check therefore ties the label numbers and orientation of the volume to the center file, and says nothing about the names. Which name belongs to which label rests on the pinned sha256 of the name file alone. The name checks catch a name on the wrong side, and a reordering made on one side only; the same reordering made on both sides passes, and no other source file can show it. Check the names again before pinning another version of the files.

`subcortex/tians4/<label>.glb` is one closed mesh per label, in mm in the space of the volume (the frame of the fsLR midthickness surface), with triangles facing outward. The meshes are made by marching tetrahedra on the lattice of voxel centers. Each vertex lies on a lattice edge from a voxel of the label to a voxel outside it. Smoothing (10 Laplacian iterations) only slides vertices along their edges, keeping each at least a tenth of the edge away from both voxel centers, and one final shift along the edges restores the voxel volume. The volume is not resampled or blurred. As a result, every voxel center of a label is inside its mesh and every other voxel center outside, so no label can vanish or move past a voxel center. Left and right labels of the atlas are exact voxel mirrors of each other about the plane x = +1 mm, not x = 0, so a point and its counterpart at -x can get different answers. The meshes of a left and right pair are not exact mirrors: the tetrahedra are split along one fixed diagonal direction, and after mirroring, the nearest vertex of the other side can be up to 1.20 mm away (`CAU-tail`). The difference comes from the meshing, not from the atlas. Each label is meshed on its own, so the meshes of neighboring regions can overlap or leave a gap of less than one voxel; use the volume, not the meshes, to decide which region a point is in.

Measured on the 54 labels (42 to 245 voxels of 8 mm³): the largest distance between a mesh and the boundary of its voxels, over points sampled on both, is 0.90 mm from the mesh to the boundary and 1.51 mm from the boundary to the mesh, both under one 2 mm voxel; the ratio of mesh volume to voxel volume is 1.000 for every label (range 0.9999999 to 1.0000001).

Not built yet: Desikan-Killiany and DKT (the manifest lists them on fsaverage, with no fsLR file), fsaverage surfaces, other volume atlases, and every other source in the manifest.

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
  build-manifest.json   layout_version, demo flag, complete flag, created (UTC ISO 8601), sources, tools
  catalog.json          atlases and regions (id, name, hemisphere, space, centroid, counts)
  surfaces/<template>/<hemi>.<surface>.glb          hemi is L or R
  surfaces/<template>/<hemi>.<surface>.coords.bin   float32 little-endian, n_vertices x 3
  labels/<atlas>/<template>/<hemi>.labels.bin       int32 little-endian per vertex, 0 = unlabeled
  labels/<atlas>/table.json                         index, label, id, name, hemisphere, color
  volumes/<atlas>/<space>.nii.gz                    integer label volume
  subcortex/<atlas>/<label>.glb                     one mesh per label of a volume atlas
```

Vertex order is the same in the GLB, the `coords.bin` and the `labels.bin` of one hemisphere and template. Label 0 means unlabeled and has no row in `table.json`. Region ids are `<atlas>:<label>`. Left hemisphere coordinates have negative x, right hemisphere positive x. A coordinate query is only answered in the atlas's own `space`; the fsLR atlases use `MNI152NLin6Asym` (see above).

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
- It lists the surface and volume atlases of the catalog in the atlas switch; the first surface atlas is shown when the URL names none. For a surface atlas it colors both hemispheres by the selected atlas, with unlabeled vertices in neutral gray. Parcel borders are drawn as darker vertices, one side of each edge: between two parcels the vertex with the larger label index is marked, and a parcel vertex next to unlabeled surface is marked; unlabeled vertices never are. A selected parcel is drawn without border shading. Parcel colors darker than an OKLab lightness of 0.55 are lightened for display: lightness in [0, 0.55) is mapped linearly onto [0.40, 0.55), which keeps the order of dark parcels, with hue kept, and chroma kept where the sRGB gamut allows and reduced otherwise. Colors at or above 0.55 are drawn as published. The data folder keeps the atlas's published colors, and the side panel and catalog are unchanged. The URL parameters `atlas`, `surface` (`midthickness`, `inflated` or `veryinflated`), `hemi`, `view` and `ids` select what is shown, as described in [URL_STATE.md](URL_STATE.md).
- Dragging turns the brain and never changes the selection. The camera stays where you leave it, also when you switch to another atlas on the same surface. Choosing a view (also the current one), another hemisphere or another surface frames the brain again.
- A click selects the region of the nearest vertex of the clicked triangle and sets `ids` to that region id (ids of other atlases stay). The selected region keeps its colors and gets a dark outline, drawn on the vertices just outside it, and the rest of the surface fades. Selected regions that touch share one outline. The side panel shows the id, name, atlas, hemisphere, license and citation of the atlas.
- It refuses to draw, with an error message, when a label file has a different number of values than the surface has vertices, when a label is not in `table.json`, or when a label belongs to the other hemisphere in `table.json`.
- A lateral view with both hemispheres looks from the right. A medial view with both hemispheres hides the right (near) hemisphere so the left hemisphere's inner wall is visible; `hemi` in the URL stays `both`. With `hemi=left` or `hemi=right` only that hemisphere is drawn, and a selected region on the other one is named in the side panel as not drawn.
- `surface` can be `midthickness`, `inflated` or `veryinflated` (the surface control shows a "Very inflated" button only when the folder serves both hemispheres of that mesh, checked with HEAD requests); a surface file the folder lacks is reported as missing. For `midthickness`, the mean x of the left mesh must be negative and of the right mesh positive, or the viewer refuses the folder (the mesh files may be swapped).
- On load it checks that `catalog.json` and the drawn atlas's `table.json` agree on region ids, labels, indices, names and hemispheres, and that atlas keys and region ids are valid in a link; the side panel shows the table's values.
- A volume atlas is drawn as one mesh per region (`subcortex/<atlas>/<label>.glb`, in the atlas's `space`) in the region's table color, with the same lightening of dark colors as parcels. At most six mesh files are fetched at a time. Around the meshes is a translucent gray shell: the `midthickness` surface of the template of the first surface atlas whose catalog `space` is the same, with only its nearest layer blended. Inflated surfaces are not in the volume's coordinate frame, so the shell is midthickness whatever the URL's `surface` says; the value is kept in the URL and the surface buttons are disabled. When no surface atlas shares the space, the meshes are drawn without a shell and a notice says so.
- For a volume atlas, a click selects the mesh under the pointer (the shell does not take clicks). With a selection the other meshes fade, and the part of a selected region that other meshes cover is drawn faintly through them; a click on that faint part selects the region in front. `hemi` draws the left or right regions and shell; a region without a hemisphere is always drawn. A medial view with both hemispheres hides the right regions and the right shell, as for surfaces. The camera is framed on the drawn meshes, with room for most of the shell.
- It refuses to draw a volume atlas, with an error message, when a region's mesh is missing, unreadable or empty, has a vertex that is not finite or a triangle pointing outside its vertices, when the mean x of a left region is not negative or of a right region not positive (regions without a hemisphere are not checked), when the mean of a region's vertices lies closer to another region's centroid in `catalog.json` than to its own (which catches files swapped within one hemisphere; a region without a centroid is not checked), or when a shell surface is missing, unreadable or on the wrong side.

When nothing is served at `/data/` (both `build-manifest.json` and `catalog.json` are missing, or the server answers with its HTML page), the viewer shows a page that says no data folder is being served, with the commands to build the demo dataset and run with it. When the requests to `/data/` fail at the network level instead (server down), the page says the data folder could not be reached and gives the reason. When a folder is served but cannot be used (one of the two files missing, invalid JSON, `complete: false`, a different `layout_version`, a catalog without a surface atlas), the viewer shows an error and draws nothing.

`MENTI_DATA` may be absolute or relative; a relative path is taken from the repository root, not from the folder `npm` started in. The development server prints one line at startup (`menti-data: ...`) saying which folder it serves, or that `MENTI_DATA` is not set or is not a folder.

## Snapshots of a view

`menti snap` (see `menti/README.md`) renders a view of a data folder to a PNG without opening a port: the browser's requests for `/data/...` are answered inside the `menti` process with the same rules as `menti serve`.

## Serving a data folder

`menti serve` (see `menti/README.md`) serves a built data folder to the app over HTTP:
`GET /data/<path>` returns a file of the layout (`catalog.json`, `build-manifest.json`,
`surfaces/`, `labels/`, `volumes/`, `subcortex/`), read-only and unchanged. Any regular file whose path matches
a layout pattern is served, whether or not the build produced it; every other path in that
folder is 404 and there are no listings. Other paths serve the built frontend. It listens on
`127.0.0.1:8765` by default, or on a Unix socket with `--uds`, and refuses a non-loopback host without
`--allow-remote`. The user's own result files are not served.
