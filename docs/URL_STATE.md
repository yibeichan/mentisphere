# URL view state

The URL query string is the source of truth for what the viewer shows, so a link
printed by the command-line tool and a browser session agree. The viewer reads the
query on load and again on back/forward navigation. It rewrites the query with
`history.replaceState` after a change to the view, so browsing adds no history
entries. It does not touch the address bar on load. The code is in
`frontend/src/state/viewUrl.ts`.

Example:

    ?v=1&atlas=schaefer400-7&ids=schaefer400-7:LH_Vis_1,hcpmmp:L_V1&surface=inflated&view=medial&overlay=results/zmap.pscalar.nii&opacity=0.6

| Parameter | Meaning | Values | Default (omitted) |
|---|---|---|---|
| `v` | Schema version | `1` | written always |
| `atlas` | Atlas key | `[A-Za-z0-9][A-Za-z0-9_-]*` | none |
| `ids` | Highlighted regions, comma-separated | `<atlas>:<label>`, see below | none |
| `surface` | Surface geometry | `midthickness`, `inflated`, `veryinflated` | `inflated` |
| `view` | Camera preset | `lateral`, `medial`, `superior`, `inferior`, `anterior`, `posterior` | `lateral` |
| `hemi` | Hemisphere shown | `left`, `right`, `both` | `both` |
| `overlay` | Result file, relative path | see below | none |
| `opacity` | Overlay opacity | decimal from 0 to 1 | `1` |

## Command-line links

`menti show` prints a link in this schema (see `menti/README.md`). Its encoder is
`menti/src/menti/viewurl.py`, a port of `encodeViewState`: same validation, parameter order and
opacity text (ties round up, as `toFixed`). `docs/url-state-vectors.json` lists states with the exact
query they encode to, and states both encoders must refuse; `menti/tests/test_viewurl.py` and
`frontend/src/state/viewUrl.test.ts` both read it, so a change to the schema in one language fails
the other's tests until the file and both encoders agree. `menti show` is stricter than the viewer
on one point: it refuses ids from an atlas other than `--atlas`, though the schema allows them.

## Region ids

An id is `<atlas>:<label>`, matched by `^[A-Za-z0-9][A-Za-z0-9_-]*:[A-Za-z0-9][A-Za-z0-9._-]*$`.
Both parts start with a letter or digit, and ids are case-sensitive (`a:b` and `A:b`
are different ids). The label may contain `.`, `_` and `-` after its first character.
Ids are keys in the region catalog, not display names: a name with spaces,
parentheses or commas has a separate key. An id may belong to an atlas other than
`atlas=`; that parameter selects the atlas that is drawn, and the id's own
prefix says which atlas the region comes from. Duplicates are dropped, order is kept,
and at most 500 ids are read.

## Overlay paths

`overlay` names a file under an allowlisted root that the viewer or the command-line
tool resolves; the URL never carries file contents. Grammar: one or more segments
separated by `/`; each segment uses only ASCII `[A-Za-z0-9._ -]`, does not start with a dash, does not start or
end with a dot or space, is not only dots, and is not a Windows device name (`CON`,
`PRN`, `AUX`, `NUL`, `COM1` to `COM9`, `LPT1` to `LPT9`, case-insensitive, with or
without an extension). The whole path is at most 1024 characters. Absolute paths, a
leading `~`, URL schemes, drive letters, backslashes, `%`, `:`, NUL and other control
characters, empty segments and `..` all fall outside that grammar.

This client-side check is advisory. Whatever resolves the path (the command-line
tool or a server) must treat the value as untrusted, validate it again without
normalizing first, resolve it against its allowlisted roots and verify that the real
path, after symlinks, stays inside a root.

## Opacity

The decoder accepts any finite decimal that JavaScript reads, including a sign, a
leading or trailing dot (`.5`, `1.`) and exponent form (`1e-05`, which Python prints),
and clamps it to 0..1 (an out-of-range value is also reported). It rejects `NaN`,
`Infinity`, hex, an empty value and numbers that overflow. The encoder writes fixed
point rounded to 3 decimals without trailing zeros, and omits the parameter at 1.

## Encoder

`encodeViewState` throws on an invalid atlas key, id, overlay path, opacity (not
finite or outside 0..1), surface, view or hemisphere, so it never produces a link that
`decodeViewState` rejects. Unknown parameters passed to it (as raw `key=value` text) are appended unchanged.

## Errors and rewrites

Decoding never throws. Each problem becomes an entry `{param, message}` and the
affected field takes its default:

- unknown parameters are ignored and reported, and kept as their original raw query text so a later rewrite preserves them byte for byte;
- a repeated parameter uses its first value and is reported;
- a malformed `v` is reported; the fields this version knows are still read;
- a `v` newer than 1 is reported and the page is read-only for that URL: the viewer
  shows what it understands and never rewrites the address bar;
- an invalid value for `atlas`, `surface`, `view`, `hemi` or `overlay` is reported and defaulted;
- an invalid id is dropped and reported.

The viewer lists these problems in a dismissible notice (as plain text) and keeps them
in the store as `urlErrors`. If a later change cannot be encoded (more than 500 ids, for example) the viewer stops updating the URL and says so in the same notice. The first change to the view state after load rewrites
the URL in canonical form, keeping unknown parameters.

## What the viewer does with the fields

`atlas` picks the atlas that is drawn: a surface atlas colors the brain's surface, a volume
atlas is drawn as one mesh per region (an atlas the data folder does not have is reported and
the first surface atlas is shown). `surface`, `view` and `hemi` set the geometry and camera.
A volume atlas is always shown inside the midthickness surface, so `surface` does not apply
to it; the value is kept in the URL. Selecting a region by click or search replaces every id of the
drawn atlas with the chosen one and leaves ids of other atlases in place; clicking the
background clears only the drawn atlas's ids. At 500 ids a new selection replaces the
last id instead of appending. Ids that name no region of the drawn atlas are kept in the
URL and harmless.

A medial view with both hemispheres hides the right hemisphere so the left hemisphere's
inner wall is visible; `hemi` stays `both`. Regions of a volume atlas without a hemisphere
are drawn with every `hemi`. `overlay` and `opacity` are held in the
store; nothing renders them yet.

## Drawn state

The page has a hidden element `#menti-scene` for programs that need to know whether the view of the URL
is on screen (`menti snap` waits for it). `data-state` is `loading` until frames with the complete scene
have been rendered, again while a newer view loads, `ready` after that, and `error` when the view cannot
be shown as asked; `data-problems` is a JSON list of the reasons (no or unusable data, the link notices
above, an overlay, an atlas the folder cannot draw, a requested id that no hemisphere in sight highlights).
`data-query` is the query of the view it describes. With `ready`, `data-size` is the canvas size
(`[width, height]` in CSS pixels) the view was drawn at: the view is on screen only while the canvas
container has that size, so a reader compares the two at the moment it reads. `data-frame` changes each
time the view is drawn anew: a picture is good only if the marker and the container are the same before
and after it. A new kind of scene reports through the `FrameReport` component.

## Links from the placeholder viewer

Earlier versions drew 12 placeholder regions and wrote them as `proxy:<region id>` (for
example `proxy:hippocampus`). Those regions no longer exist. The decoder drops such ids,
lists each one in the notice as ignored, and reads the rest of the link normally; the
next change to the view rewrites the URL without them.
