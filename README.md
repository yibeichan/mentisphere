# MentiSphere

Interactive 3D viewer of real brain anatomy: cortical surfaces colored by atlas parcels, with links to exact views.

MentiSphere is an early prototype. The React/Three.js frontend draws the brain from a built data folder (`$MENTI_DATA`, see [docs/DATA.md](docs/DATA.md)); it ships no atlas or surface files. A synthetic demo dataset can be generated for trying it out. Real fsLR and fsaverage surfaces and atlases are built from licensed sources by the pipeline as it is completed.

## What Works Today

- Both hemispheres of a data folder's surface, colored by the selected atlas, with an atlas switch and midthickness/inflated surfaces.
- Click or search to select a region; the side panel shows its id, name, atlas, hemisphere, license and citation.
- Hemisphere and view controls (lateral, medial, top, bottom, front, back); atlas, selection, surface, hemisphere and view are in the URL, so a link reopens the same view ([docs/URL_STATE.md](docs/URL_STATE.md)).
- A banner for synthetic demo data, and an error instead of wrong colors when the data is inconsistent.
- A page that says how to build and serve a data folder when none is available.
- FastAPI endpoints for the starter region metadata (not used by the viewer).
- CI for frontend build/lint/typecheck and backend tests.
- Unit tests for data parsing, label validation, URL state and the dev data server; Playwright end-to-end tests on the synthetic demo dataset covering the surface, atlas switch, selection, URL state, data errors and the no-data page.

## Roadmap

Planned, on top of the viewer:

- Real fsLR 32k and fsaverage cortical surfaces, colored by an atlas: HCP-MMP 1.0, Desikan-Killiany (DK/DKT), Harvard-Oxford, Julich-Brain, Brodmann and Schaefer 2018.
- Real subcortical meshes, including the Tian S4 subcortical atlas.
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
- Pydantic
- Pytest
- Python 3.12

Data/tooling:

- Shared region metadata in [data/metadata/regions.json](data/metadata/regions.json)
- Data pipeline in [pipeline/](pipeline/) with a license-gated source manifest (`pipeline/sources.yaml`)

## Repository Layout

```text
mentisphere/
  backend/              FastAPI API and backend tests
  data/metadata/        Shared starter region metadata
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

`menti serve --data <dir>` serves the same folder with the built frontend. A relative `MENTI_DATA` is taken from the repository root. Real atlas data is built into `MENTI_DATA` by the pipeline stages as they are implemented (see [docs/DATA.md](docs/DATA.md)).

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
GET /api/health
GET /api/regions
GET /api/regions/{region_id}
GET /api/search?q=memory
```

## Data Notes

The starter region metadata behind the `/api/regions` endpoints is a small educational set, not an atlas, and the viewer does not use it. Functional descriptions are deliberately conservative and should be treated as learning summaries, not medical advice.

Atlas assets are not bundled. Each source has a license entry in `pipeline/sources.yaml`, and a source will be used only when its license is audited, local use is allowed and a checksum is recorded. Downloaded files and built meshes will live in `$MENTI_DATA`, outside git. See [docs/DATA.md](docs/DATA.md).

## Status

This project is not ready for clinical, diagnostic, or research use. It is a learning-oriented prototype under active development.

## Security

Please report suspected vulnerabilities privately. See [SECURITY.md](SECURITY.md).

## License

Apache-2.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE). Commits up to efe0053 were made available under the MIT License.

Atlas and surface data are not covered by this license; see [docs/DATA.md](docs/DATA.md).
