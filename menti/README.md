# menti

Agent-facing lookups over a built MentiSphere data folder. Five commands:
`resolve` (term to candidate regions), `at` (label under a coordinate), `show` (link that
opens the app on chosen regions), `snap` (PNG of that view) and `serve` (local server for the data folder and the app).

```bash
cd menti
uv run menti --data "$MENTI_DATA" resolve "L_46" [--atlas K]
uv run menti --data "$MENTI_DATA" at -42,18,30 --space MNI152NLin6Asym
uv run menti at 10,-20,30 --space MNI152NLin6Asym --text
uv run menti --data "$MENTI_DATA" show hcpmmp1:L_46 --view medial --text
uv run --extra snap menti --data "$MENTI_DATA" snap hcpmmp1:L_46 --view medial -o view.png
uv run menti --data "$MENTI_DATA" serve
```

Global options: `--data <dir>` (default `$MENTI_DATA`; an error if neither is set) and
`--text` (human-readable output; JSON is the default). They work before or after the command.
A coordinate with a negative first value needs no `--`.

## resolve

Returns every candidate as JSON: `id`, `atlas`, `label`, `name`, `hemisphere`, `space`,
`match_type` (`exact`, `alias` or `fuzzy`), `matched_text`, `score`, `alias_citation`.
Candidates are ordered exact, alias, fuzzy; ties are all returned, never one picked for you.

- exact: casefolded equality with a region id, label or name, or with the label or name without
  its hemisphere part: `V1` matches `hcpmmp1:L_V1` (label `L_V1`, name `V1 (L)`) and
  `hcpmmp1:R_V1`. The full label still names one hemisphere (`L_V1`). The hemisphere part is
  removed only when it matches the region's own hemisphere (`L_`/`LH_` and ` (L)` for L, `R_`/`RH_`
  and ` (R)` for R). A bare name matches every region of that name in every atlas: Schaefer
  `Vis_1` returns the parcel of that name in each hemisphere of both 7-network atlases, which are
  different parcels (use `--atlas`). Underscores of a bare label
  can be typed as spaces (`Vis 1`, or `Vis 1 (L)` for one hemisphere). `matched_text` is the form that matched (`V1`).
  A region matched exactly that an alias also names keeps that alias's `alias_citation`.
  When exact matches differ only in letter case, the ones written as the term is come first; the
  others are still returned.
- alias: equality with a term in an alias table (`--aliases FILE`, default
  `src/menti/aliases.yaml`). Every entry needs a citation; the loader rejects one without,
  and rejects a term that repeats an earlier entry's term (casefolded). The shipped
  table maps common cortical terms (for example `dlPFC`, `Broca's area`, `MT+`, `supplementary motor area`) to
  HCP-MMP areas in both hemispheres, each cited to the page that ties the term to those areas:
  Glasser et al. (2016), Supplementary Neuroanatomical Results, and for the scene-selective regions
  Sulpizio et al. (2020) and Rolls et al. (2024). `retrosplenial cortex`, `retrosplenial complex`
  and `RSC` return both readings of the name: area RSC (the anatomical retrosplenial cortex) and
  POS1, ProS and DVT, which the scene-selective region of fMRI studies spans; `retrosplenial scene
  area` returns only POS1, ProS and DVT. `parahippocampal place area` and `PPA` return PHA1-3 and VMV1-3,
  the areas both papers name; Sulpizio et al. also place parts of it in the anterior V3, V4 and V8, and
  Rolls et al. also list VVC. None of these are returned. A citation that relies on several sources lists them
  separated by ` | `.
  Subcortical terms (for example `putamen`, `globus pallidus`, `anterior hippocampus`, `NAc`) map to the
  scale IV regions of the Tian atlas (`tians4`) that make up the structure, cited to the nomenclature table
  its authors publish with the atlas. Names such as `anterior thalamus`, `medial amygdala` or `posterior
  globus pallidus` are divisions of that atlas, drawn from functional connectivity; they are not the anatomical
  nuclei or segments of similar names. `hippocampus` returns the HCP-MMP area `H` and the `tians4` regions;
  `show` draws one atlas at a time, so pass `--atlas` to `resolve` to get the ids of one.
- fuzzy: the term as a whole token inside a label (also typed with spaces for underscores, `PFCl 1`) or name, or a difflib ratio of at least 0.85.
  A fuzzy match whose digits differ from the term's is dropped, so `parcel 1` does not return `parcel 10`.

## at

Looks up the point in every atlas of the data folder, in `--space`. An atlas in another
space is listed as `skipped` with the reason; no transform is applied. The `warnings` field
is reserved for transforms between template spaces.

- Surface atlases: nearest vertex of the template's midthickness surface, per hemisphere file.
  Near the midline (L and R vertices within `--midline-margin`, default 1 mm, an exact tie, or the
  point on the other side of the midplane from the nearest vertex) the status is `ambiguous` and
  both hemispheres are listed; no single label.
- Volume atlases: voxel under the point through the NIfTI affine. A point outside the grid is
  `outside_volume`. A point exactly on a voxel boundary (within 1e-6 voxel) is `ambiguous` with
  every neighboring voxel listed, unless they all carry the same label.
- The fsLR data folder has one volume atlas, `tians4` (subcortex), in the same space as the surface
  atlases, so it answers every query too. A cortical point gets a `tians4` entry with status
  `nearest` (null unless a subcortical voxel is within `--max-distance`), and a point in the
  subcortex gets a `tians4` label and exit code 0 where the surface atlases alone would give 1 or 3.
  Its grid is 2 mm, so a point with an odd integer coordinate lies on a voxel boundary and can be
  `ambiguous`. `--atlas` limits the query to one atlas.
- `resolve` ignores letter case, so `PGp` (an HCP-MMP parietal area) and `pGP` (the posterior
  globus pallidus in `tians4`) match each other: either term returns both, with their atlas and
  name. Pass `--atlas` to get one.
- An unlabeled vertex or voxel, or one beyond `--max-distance` (default 5 mm), gives status
  `nearest` with a `reason`. `nearest` holds the closest labeled vertex or voxel within
  `--max-distance` and its distance, or null when there is none. It is never a label.
- `--max-distance` and `--midline-margin` must be finite and at least 0.
- Why 5 mm: the fsLR group-average midthickness surface is smoother than the cortex of the MNI152
  template, so cortical coordinates often lie a few millimeters from it. Over every 1 mm voxel of the
  Harvard-Oxford subcortical atlas (maxprob thr50, MNI152NLin6Asym), voxels labeled cortex lie a median
  of 2.4 mm from the surface. At 5 mm, 83% of them get an HCP-MMP label (59% at 3 mm). Other classes
  at 5 mm (3 mm): putamen 0.8% (0%), accumbens 1.6% (0%), lateral ventricle 0.9% (1 voxel), brainstem 0.3%
  (0%), thalamus 2 of 18,335 voxels at both limits, caudate and pallidum none, amygdala 5.7% (2.5%).
  Hippocampus voxels get a label about half the time (53%, 47% at 3 mm); HCP-MMP includes hippocampal
  and nearby medial temporal areas. Every `label` result reports its distance (`distance_mm`, also with
  `--text`), so a borderline label is visible.
- The same default bounds the nearest-voxel search in volume atlases, and `in_range` and exit code 3
  follow it: a point whose nearest vertex or labeled voxel lies 3 to 5 mm away exits 0 or 1, not 3,
  unless `--max-distance 3` is passed.
- Why 1 mm: among voxels labeled cortex with |x| < 2 mm, a 1 mm margin assigned 0.17% (32 of 19,130)
  to the wrong hemisphere and made 27% ambiguous; at |x| >= 2 mm it assigned none to the wrong
  hemisphere.
- A `--space` that matches no atlas (exact, case-sensitive match) is an error listing the
  available spaces. Atlases in other spaces are `skipped` when at least one atlas matches.
- An atlas whose files are broken is reported with status `error` and a `reason`; the other
  atlases are still answered, and the exit code is 2.

`menti` refuses a data folder whose `build-manifest.json` is missing, has no `complete` field
or says `complete: false` (an unfinished build).

## show

`menti show <id>... [--atlas K] [--overlay PATH] [--surface S] [--view V] [--hemi H] [--opacity X] [--base-url URL]`
prints the URL that opens the app in exactly that state. The encoding is the one in
`docs/URL_STATE.md` (`v=1`, same parameter names and order, opacity as fixed point with 3 decimals,
comma between ids, at most 500 ids); `docs/url-state-vectors.json` holds state-to-URL cases that
this encoder and `frontend/src/state/viewUrl.ts` are both tested against.

```json
{"url": "http://127.0.0.1:8765/?v=1&atlas=demo&ids=demo:L_1,demo:R_2&view=medial",
 "state": {"atlas": "demo", "ids": ["demo:L_1", "demo:R_2"], "surface": "inflated",
           "view": "medial", "hemi": "both", "overlay": null, "opacity": 1.0}}
```

`--text` prints the bare URL. `--base-url` defaults to `http://127.0.0.1:8765/`, the address of
`menti serve`; it must be http or https without a query, fragment, whitespace or control characters.

- Every id must be in the data folder's `catalog.json`; an unknown id is an error (exit 2) naming it.
- `--atlas` must be an atlas of the data folder, and every id must belong to it. Without `--atlas`
  the atlas is taken from the ids, which must then all share one atlas. With no ids and no `--atlas`
  the link carries no atlas.
- Duplicate ids are dropped, order kept, as the viewer does. More than 500 ids is an error.
- `--overlay` is a relative path inside the overlay grammar of `docs/URL_STATE.md` (an absolute path,
  `..`, a backslash and so on are refused). `show` checks the path's grammar only, not whether the file exists: it writes the path into the link and
  neither reads nor checks the file, and `serve` has no overlay endpoint yet.
- `--opacity` is a decimal from 0 to 1; the state in the JSON output carries the rounded value the link holds.

The viewer draws a volume atlas such as `tians4` as one mesh per region inside a translucent brain
outline; `--surface` does not apply to it.

## snap

`menti snap <arguments of show> -o out.png [--force] [--width PX] [--height PX] [--timeout S] [--frontend DIR] [--data DIR]`
renders the view that `menti show` with the same arguments links to, in a headless Chromium, and writes
it as a PNG. It is for a program that cannot see the browser: take the picture and look at it before
giving a person the link.

The picture is the whole page at the given size (default 1280 x 800; width 1024 to 4096, height 700 to
4096), with the side panel, the controls and any demo data banner, as a person with a window of that
size sees it. The JSON output is that of `show` (`url`, `state`) plus `path`, `width`, `height` and
`sandboxed` (whether Chromium ran with its sandbox);
`--text` prints the path.

Setup, once, needs a built frontend (`npm run build` in `frontend/`), the `snap` extra and Chromium:

```bash
cd menti
uv run --extra snap playwright install chromium      # PLAYWRIGHT_BROWSERS_PATH sets where it goes
uv run --extra snap menti --data "$MENTI_DATA" snap hcpmmp1:L_V1 --view medial -o v1.png
```

The extra pins Playwright to the minor version the frontend uses, so both use one Chromium build. On a
new Linux system Chromium may also need system libraries (`playwright install-deps chromium`, which
needs administrator rights). The other commands work without the extra.

Nothing is captured unless the page reports the requested view as drawn. Each of these is exit code 2
with a message, and no file is written:

- a region id whose hemisphere is not in sight: the other side of `--hemi`, a right hemisphere id in
  a medial view with both hemispheres, or a left hemisphere id of a surface atlas in a lateral view with
  both (the right hemisphere covers the left one). The message names the `--hemi` to pass or, for ids on both
  hemispheres, `--view superior` or one snapshot per hemisphere. `show` accepts these;
- anything the page would list in its link notice or as an error (ignored parameter, unknown atlas or id),
  missing or unusable data, or, for a surface atlas, a surface the data folder lacks. The banner for demo
  data and the one for a volume atlas without a brain outline do not stop the snapshot;
- `--overlay`: the viewer does not draw overlays yet;
- a page error, a renderer error, no WebGL, a browser crash, or no drawn view within `--timeout`
  seconds (default 60, 1 to 600). A picture during which the view changed is taken again, within the
  same time;
- a request of the page to somewhere else than the data folder and the app. (A WebSocket of a web or
  shared worker and WebRTC traffic are stopped by the browser settings and do not fail the snapshot.)

A highlighted region can still face away from the camera (for example an area of the medial wall in a
lateral view). That is what the link shows, so it is not an error: look at the picture and choose `--view`.
In a volume atlas a region behind others can look faint, and in a lateral view with both hemispheres
the left and right regions merge into one patch; `--view superior` or one snapshot per hemisphere is
clearer.

Ending the browser after a timeout can take a few seconds more than `--timeout`, and a browser process
that no longer responds can take much longer.

The output must end in `.png` and its folder must exist. An existing file is left alone unless
`--force` is given. The file is written to a temporary name in the same folder and then renamed, so it
is complete or absent.

No port or socket is opened for the page, so other users of the machine cannot reach the data through
`snap`: it loads from a host name that never resolves, and each request is answered inside the `menti`
process by the `serve` application with the same path checks. Rendering uses software WebGL, so no GPU
or display is needed. Chromium runs with its sandbox; where the system does not allow the sandbox (for
example when run as root, or where unprivileged user namespaces are restricted), it is started without
it, `menti` prints a warning on stderr and the output says `"sandboxed": false`. Without the sandbox, a
flaw in the pinned Chromium could be reached through the files of the data folder, so take snapshots
there only of data you trust.

## serve

`menti serve [--data DIR] [--frontend DIR] [--host 127.0.0.1] [--port 8765] [--uds PATH] [--allow-remote]`
serves the HTTP contract of `docs/DATA.md`:

- `GET /data/<layout path>` returns that file of the data folder unchanged: `build-manifest.json`,
  `catalog.json`, `surfaces/<template>/<L|R>.<surface>.glb` and `.coords.bin`,
  `labels/<atlas>/<template>/<L|R>.labels.bin`, `labels/<atlas>/table.json`,
  `volumes/<atlas>/<space>.nii.gz`, `subcortex/<atlas>/<label>.glb`. Anything else is 404, including
  directories (no listings) and other files in the folder.
- Every other path outside `/data/` and `/api/` serves the built frontend (`frontend/dist` of this
  checkout, or `--frontend DIR`). An unknown path without a file extension gets `index.html`, so the
  query string reaches the app; a missing file with an extension (`/assets/x.js`) is 404. `/api/` is 404.
- Content types: `.json` application/json, `.glb` model/gltf-binary, `.bin` application/octet-stream,
  `.nii.gz` application/gzip. Every response has `X-Content-Type-Options: nosniff`; no CORS headers are sent.
- Only GET and HEAD are accepted.

`catalog.json`, `build-manifest.json` and the label tables are read without following symbolic links and
without blocking on a pipe (every `menti` command does this; a link or pipe in their place is an error).
The server refuses to start when the data folder is missing, has an unsupported layout version, or its
manifest says `complete: false`, and when the frontend folder has no `index.html`.

Shared machines. There is no authentication, and a TCP port on `127.0.0.1` is reachable by every user
of the same machine: another user can read the data folder through it, or bind the port first, in which
case a link printed by `menti show` opens that user's page instead of yours (the bind fails for you, but
nothing checks a listener that was there before). On a shared machine such as an HPC node use
`--uds PATH`: the socket is created with mode 0600 and only your account can connect. `menti show --base-url`
assumes the URL it prints is served by you. The server also accepts at most 128 open connections, so a local
user who keeps re-opening 128 silent connections can hold it at 503 (silent ones are dropped after 10 s, but
they can be re-opened); `--uds` avoids this on shared nodes.

Security model. The server has no login. It binds `127.0.0.1` by default and refuses any other
`--host` unless `--allow-remote` is given, which prints a warning. On a loopback bind it also answers
only requests whose `Host` header is `127.0.0.1`, `localhost` or `[::1]` (status 421 otherwise), so a web
page cannot reach it through DNS rebinding. Request paths are untrusted: a file is served only when its
path matches a layout pattern, contains no `..`, backslash, control character, NUL or empty segment, and
is opened without following a symbolic link at any step; it must be a regular file with a single hard
link (a hard link to a file outside the folder is refused), and the response is sent from the file opened
for that check, so swapping the path afterwards changes nothing. The frontend folder gets the same
treatment, and its dotfiles and `.map` files are never served. The `Host` header must be exactly
`host[:port]` with one of the three loopback names. Range requests are not supported.
Limits: at most 128 open connections (more get 503), request headers up to 16 KiB in total (431
beyond that), an idle keep-alive connection is closed after 5 s, and a request whose header block is not
complete 10 s after its first byte is dropped. Every file response carries `ETag`, `Last-Modified` and
`Cache-Control: no-cache`, so a reload revalidates (304) instead of downloading again, and reading stops
when the client disconnects. `--port` must be 1 to 65535. A port in use and a permission error are reported
separately, and "serving on" is printed only after the bind succeeded. A failure to start (port in use, bad socket path) exits 2 with the usual error
message. `--uds PATH` listens on a Unix socket created with mode 0600 instead of a TCP port, which fits
`hpc-serve`-style tunnels; `--host` and `--port` are then ignored. A stale socket file is replaced, a live
one or a non-socket file is refused, and the socket file is removed on exit, including on SIGTERM, only
if it is still the socket this server created.

## Exit codes and errors

| code | meaning |
| --- | --- |
| 0 | `resolve`: at least one candidate. `at`: a label, or an ambiguous midline or voxel-boundary result. `show`: link printed. `snap`: PNG written. `serve`: stopped normally |
| 1 | no match: `resolve` found nothing, or `at` found no label (for example only an unlabeled vertex) |
| 2 | error: bad input, unknown atlas, space or region id, missing, malformed or unfinished data, a broken atlas, any unexpected failure |
| 3 | `at` only: no queried atlas has a label, surface vertex or voxel within `--max-distance` of the point |

Code 3 does not say the point is outside the brain; the tool does not know the brain's extent.

Where output goes:

- Success, JSON mode (default): the result document on stdout. `resolve` warnings are in its `warnings` field.
- Success, `--text`: the text on stdout; `resolve` warnings go to stderr as `warning: ...` lines.
- Error, JSON mode: `{"error": "..."}` on stdout and `menti: error: ...` on stderr.
- Error, `--text`: `menti: error: ...` on stderr only.
- `at` with a broken atlas: the full document on stdout (that atlas has `status: "error"`, and the
  top-level `errors` lists it) and exit code 2.
- Command-line usage errors (missing argument, a bad `--max-distance`): argparse prints usage and
  the message to stderr as plain text, exit code 2, nothing on stdout.

Tests build their own synthetic data folders; no atlas files are committed. The browser tests of `snap`
(`tests/test_snap_browser.py`) are skipped, with the reason, without the extra, Chromium or a built
frontend; `MENTI_SNAP_REQUIRE=1` turns a skip into a failure:
`uv run --extra snap --with ../pipeline pytest tests/test_snap_browser.py`.

Debugging: set `MENTI_DEBUG` to `1`, `true` or `yes` (any case; other values are off) to re-raise an unexpected (non-data) exception with its traceback
instead of the `unexpected ...` error and exit code 2.
