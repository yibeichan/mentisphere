# MentiSphere

Interactive 3D viewer of real brain anatomy: cortical surfaces colored by atlas parcels, with links to exact views.

MentiSphere is an early prototype. The React/Three.js frontend draws the brain from a built data folder (`$MENTI_DATA`, see [docs/DATA.md](docs/DATA.md)); it ships no atlas or surface files. A synthetic demo dataset can be generated for trying it out. The pipeline builds the real fsLR 32k surfaces with the HCP-MMP 1.0 and Schaefer 2018 atlases, and the Tian S4 subcortical atlas with its meshes, from licensed source files (`build-fslr`); fsaverage, the FreeSurfer atlases and the other sources are not built yet.

## What Works Today

- Both hemispheres of a data folder's surface, colored by the selected atlas, with an atlas switch and midthickness and inflated surfaces, plus very inflated when the data folder has it.
- Volume atlases drawn as one mesh per region inside a translucent outline of the brain, when the data folder has them (the demo dataset does).
- Click or search to select a region; the side panel shows its id, name, atlas, hemisphere, license and citation.
- Hemisphere and view controls (lateral, medial, top, bottom, front, back); atlas, selection, surface, hemisphere and view are in the URL, so a link reopens the same view ([docs/URL_STATE.md](docs/URL_STATE.md)).
- A banner for synthetic demo data, and an error instead of wrong colors when the data is inconsistent.
- A page that says how to build and serve a data folder when none is available.
- CI for frontend build/lint/typecheck and backend tests.
- Unit tests for data parsing, label validation, URL state and the dev data server; Playwright end-to-end tests on the synthetic demo dataset covering the surface, volume meshes, atlas switch, selection, URL state, data errors and the no-data page.

## Roadmap

Planned, on top of the viewer:

- fsaverage cortical surfaces and more atlases: Desikan-Killiany (DK/DKT), Harvard-Oxford, Julich-Brain and Brodmann. The fsLR 32k surfaces with HCP-MMP 1.0 and Schaefer 2018 are built already.
- More subcortical atlases. The Tian S4 subcortical atlas and its meshes are built already, and the viewer draws volume atlases.
- A command-line tool, `menti`, with `resolve`, `at`, `show`, `snap` and `serve`: it resolves region names and coordinates to atlas parcels and produces links and snapshots of exact views.
- Overlays of your own result files, read from local paths.
- Function information only from cited sources.

Licensed atlas files and built data will live in a local folder outside git (`$MENTI_DATA`); your own result files stay where they are and are never copied. See [docs/DATA.md](docs/DATA.md).

See [docs/PROJECT_PLAN.md](docs/PROJECT_PLAN.md) for the detailed plan.

## Tech Stack

Frontend:

- React 18
- TypeScript
- Vite
- Three.js / React Three Fiber
- Drei
- Zustand
- Tailwind CSS

Backend:

- FastAPI
- Pytest
- Python 3.12

Data/tooling:

- Data pipeline in [pipeline/](pipeline/) with a license-gated source manifest (`pipeline/sources.yaml`)

## Repository Layout

```text
mentisphere/
  backend/              FastAPI API and backend tests
  docs/                 Planning, architecture and data notes
  frontend/             React/Vite frontend
  pipeline/             Source manifest and data pipeline
  scripts/              Repository checks (data guard)
```

## Requirements

- Node.js 20 recommended
- npm
- Python 3.12

## Setup

```bash
npm install
python3.12 -m venv .venv312
.venv312/bin/python -m pip install -r backend/requirements.txt
```

Without data the app shows a page with these steps. Build the synthetic demo dataset into a new folder outside the repository, then run the app with it:

```bash
cd pipeline && uv run --locked menti-pipeline build-demo <dir> && cd ..
MENTI_DATA=<dir> npm run dev
```

`menti serve --data <dir>` serves the same folder with the built frontend. A relative `MENTI_DATA` is taken from the repository root. The real fsLR 32k surfaces with HCP-MMP 1.0 and Schaefer 2018, and the Tian S4 subcortical atlas, are built from the licensed source files with `menti-pipeline build-fslr` (see [docs/DATA.md](docs/DATA.md)); the other sources are not built yet.

## Development

Start both frontend and backend:

```bash
npm run dev
```

Local URLs:

- Frontend: http://127.0.0.1:3000
- Backend: http://127.0.0.1:8000

Useful commands:

```bash
npm run typecheck --workspace=frontend
npm run lint --workspace=frontend
npm run build --workspace=frontend
cd backend && ../.venv312/bin/python -m pytest
```

## API

Current endpoints:

```text
GET /
GET /api/health
```

The region list and search endpoints (`/api/regions`, `/api/search`) and their starter metadata were removed; the viewer reads atlas regions from the built data folder.

## Data Notes

Atlas assets are not bundled. Each source has a license entry in `pipeline/sources.yaml`, and a source is used only when its license is audited, local use is allowed and a checksum is recorded. Downloaded source files stay in a sources folder you choose and built meshes in `$MENTI_DATA`, both outside git. See [docs/DATA.md](docs/DATA.md).

## Status

This project is not ready for clinical, diagnostic, or research use. It is a learning-oriented prototype under active development.

## Security

Please report suspected vulnerabilities privately. See [SECURITY.md](SECURITY.md).

## License

Apache-2.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE). Commits up to efe0053 were made available under the MIT License.

Atlas and surface data are not covered by this license; see [docs/DATA.md](docs/DATA.md).
