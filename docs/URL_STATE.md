# URL view state

The URL query string is the source of truth for what the viewer shows, so a link
printed by the command-line tool and a browser session agree. The viewer reads the
query on load and rewrites it with `history.replaceState` on every change, so
browsing does not add history entries. The code is in
`frontend/src/state/viewUrl.ts`.

Example:

    ?v=1&atlas=schaefer400-7&ids=schaefer400-7:LH_Vis_1,hcpmmp:L_V1&surface=inflated&view=medial&overlay=results/zmap.pscalar.nii&opacity=0.6

| Parameter | Meaning | Values | Default (omitted) |
|---|---|---|---|
| `v` | Schema version | `1` | written always |
| `atlas` | Atlas key | letters, digits, `_`, `-` | none |
| `ids` | Highlighted regions, comma-separated | `<atlas>:<label>`; label uses letters, digits, `.`, `_`, `-` | none |
| `surface` | Surface geometry | `midthickness`, `inflated`, `veryinflated` | `inflated` |
| `view` | Camera preset | `lateral`, `medial`, `superior`, `inferior`, `anterior`, `posterior` | `lateral` |
| `hemi` | Hemisphere shown | `left`, `right`, `both` | `both` |
| `overlay` | Result file, relative path | see below | none |
| `opacity` | Overlay opacity | number from 0 to 1 | `1` |

## Overlay paths

`overlay` names a file under an allowlisted root that the viewer or the command-line
tool resolves; the URL never carries file contents. A path is rejected when it is
empty, starts with `/` or `~`, has a URL scheme or drive letter (`file:`, `https:`,
`C:`), contains `..`, `.` or empty segments, a backslash, a NUL or other control
character, a percent sign, or is longer than 1024 characters.

## Errors

Decoding never throws. Each problem becomes an entry `{param, message}` and the
affected field takes its default:

- unknown parameters are ignored and reported;
- a repeated parameter uses its first value and is reported;
- an unsupported or malformed `v` is reported; the fields this version knows are still read;
- an invalid value for `atlas`, `surface`, `view`, `hemi`, `overlay` or `opacity` is reported and defaulted;
- an `opacity` above 1 is clamped to 1; below 0 or non-numeric is defaulted;
- an invalid id is dropped and reported, duplicates are dropped, and at most 500 ids are kept.

The store keeps the errors in `urlErrors`.

## Current proxy viewer

Until real atlases load, the 12 proxy regions appear as `proxy:<region id>` (for
example `proxy:hippocampus`). The viewer selects the first such id. The existing
camera presets map as follows: Left and Right are `view=lateral` with `hemi=left`
or `hemi=right`; Top, Front and Back are `superior`, `anterior` and `posterior`
with `hemi=both`; Free is the default. Views the proxy viewer cannot show
(`medial`, `inferior`) stay in the URL and the store and select Free. The fields
`atlas`, `surface`, `overlay` and `opacity` are held in the store; nothing renders
them yet.
