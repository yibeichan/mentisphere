# MentiSphere Project Plan

## Product Goal

Build an interactive learning app for human brain anatomy, centered on two linked 3D views:

- A surface brain for learning cortical lobes, gyri, and atlas parcels.
- A whole/deep brain view for learning subcortical structures and region relationships.

The app should help a learner answer four questions quickly:

1. Where is this brain region?
2. What does it roughly do?
3. What other regions is it near or commonly discussed with?
4. What source supports this claim?

The first usable version should prioritize learning flow and trustworthy data over atlas completeness.

## Current State

The repository is an early prototype.

- Frontend: React, TypeScript, Vite, Tailwind, React Three Fiber. It draws both hemispheres from a built data folder (`$MENTI_DATA`), colored by a switchable surface atlas, with click and name search, a side panel and view state in the URL. Without a data folder it shows how to build one.
- Pipeline: license-gated source manifest and data guard; `fetch-sources` downloads the sources that allow it; `build-fslr` builds the fsLR 32k surfaces (midthickness, inflated, very inflated) with HCP-MMP 1.0 and Schaefer 2018 (100 and 400 parcels, 7 and 17 networks) label arrays; `build-demo` builds a small synthetic dataset for clones without the source files.
- `menti` CLI: `resolve` (region names to catalog IDs), `at` (coordinates to parcels), `show` (a viewer link) and `serve` (a local viewer over a data folder). The alias table holds a first batch of HCP-MMP terms, each with a citation: most to the atlas paper, and the retrosplenial and parahippocampal place area terms to papers on scene-selective regions, some alongside the atlas paper. Names of subcortical structures map to Tian S4 regions, cited to that atlas's nomenclature table.
- Backend: FastAPI with `/` and `/api/health` only.
- CI: frontend typecheck, lint, unit, build and end-to-end tests; backend, pipeline and `menti` tests, including `menti serve` against the demo dataset; data guard and source manifest check.

The milestones below were written for an earlier prototype that drew 12 placeholder regions; that prototype, including its quiz and view filters, has been removed. The Build order further down is the current plan.

## Product Principles

- Make the first screen the actual learning tool, not a landing page.
- Show anatomy directly and clearly; avoid purely decorative 3D.
- Keep region claims conservative. Use "associated with" unless a source supports stronger wording.
- Every educational claim about function should have a source.
- Prefer a small, correct atlas subset over broad but unreliable coverage.
- Keep interaction fast: click, search, rotate, isolate, and compare should feel immediate.

## Technical Direction

Keep React Three Fiber as the main interactive renderer because the current app already uses it and it supports custom learning UI well.

Use a data pipeline to convert neuroimaging assets into web-friendly files:

- Source atlas volumes or surfaces: NIfTI, FreeSurfer, Workbench, GIFTI, or CIFTI where appropriate.
- Processing: Python with `nibabel`, `scikit-image` marching cubes, and `trimesh`.
- Browser assets: `glb`/`gltf`, ideally Draco-compressed when meshes become large.
- Metadata: JSON first, database later.

NiiVue is worth revisiting later for raw neuroimaging-format viewing, but it should not replace the custom React Three Fiber learning surface unless the project shifts toward clinical/research image inspection.

## Data Strategy

### MVP Data

Start with a curated static set of high-value educational regions:

- Frontal lobe
- Parietal lobe
- Temporal lobe
- Occipital lobe
- Cerebellum
- Brainstem
- Thalamus
- Basal ganglia
- Hippocampus
- Amygdala
- Insula
- Corpus callosum

Each region should include:

- `id`
- `name`
- `category`
- `hemisphere` when applicable
- `summary`
- `functions`
- `nearbyRegions`
- `searchTerms`
- `citations`
- `modelRef` or `meshObjectName`

### Atlas Data

Brainnetome is not in the current plan.

Atlas sources are listed in `pipeline/sources.yaml`. A source is built only after its license is audited, local use is allowed and a checksum is recorded. Source files and built meshes stay in local folders outside git (`$MENTI_DATA` for the built data). See [DATA.md](DATA.md).

## Milestones

### Milestone 1: Runnable Vertical Slice

Status: done, then superseded. The placeholder meshes and sphere described here were removed in favor of real surfaces (see Build order).

Goal: make the existing scaffold a working learning loop.

Frontend tasks:

- Install dependencies and create lockfiles.
- Fix TypeScript errors and unused variables.
- Add Zustand store for:
  - selected region
  - hovered region
  - search query
  - active view mode
  - active atlas/layer
- Add static region metadata under `frontend/src/data/regions.ts` or shared JSON.
- Connect `BrainViewer`, `SearchBar`, and `InfoPanel` through shared state.
- Replace the single placeholder sphere with distinct placeholder region meshes or labeled selectable primitives.
- Add hover highlight, selected highlight, and camera focus behavior.

Backend tasks:

- Add region endpoints backed by static JSON (removed later; the viewer reads regions from the built data folder):
  - `GET /api/regions`
  - `GET /api/regions/{id}`
  - `GET /api/search?q=...`
- Fix root npm workspace/dev script so frontend and backend can start cleanly.

Acceptance criteria:

- `npm run dev` starts the app.
- A learner can search for "memory", click hippocampus, and see region information.
- Clicking a 3D object updates the info panel.
- Hover and selected states are visually distinct.
- Frontend typecheck/build passes.
- Backend health and region endpoints pass basic tests (region endpoints removed later).

### Milestone 2: Learning UX

Status: partly built on the placeholder prototype (view filters, camera presets, quiz), which has been removed. Region comparison, related regions and keyboard navigation were not built. Treat this list as a backlog for the surface viewer, not as current features.

Goal: make the app useful for studying, not just viewing.

Tasks:

- Add view controls:
  - surface brain
  - deep structures
  - both
  - left/right/bilateral
- Add camera presets:
  - left lateral
  - right lateral
  - medial
  - superior
  - anterior
  - posterior
- Add search result keyboard navigation.
- Add region comparison panel.
- Add "related regions" navigation.
- Add basic quiz mode:
  - prompt: "Find the amygdala"
  - click target
  - immediate feedback
  - next prompt

Acceptance criteria:

- Users can complete a 10-question region-finding quiz.
- Search can find regions by name and function terms.
- The UI works on desktop and tablet-sized screens.
- No major text overlap or canvas layout breakage.

### Build order

Milestones 3 to 6 are replaced by this order of work. Steps 1 to 3 are done; step 4 is done except for further alias batches.

1. Done: license-gated source manifest, data guard and docs.
2. Done: pipeline for fsLR surfaces plus Schaefer 2018 and HCP-MMP 1.0 label arrays (built by `build-fslr`; the HCP files need a manual download under the HCP data use terms). DKT label arrays are not built yet: the manifest lists DKT on fsaverage only.
3. Done: frontend with a synthetic demo dataset for clones without data, the real surface, an atlas switch and view state in the URL. The 12 proxy regions are removed.
4. `menti resolve / at / show / serve` and a region catalog with stable IDs such as `hcpmmp1:L_46` are done. A first batch of cited aliases maps common terms (dlPFC, Broca's area, MT+ and others) to HCP-MMP areas, and a second maps subcortical structures (putamen, thalamus and others) to Tian S4 regions. Still to do: more batches, including Schaefer parcels and terms such as TPJ that the first source does not tie to specific areas. Each alias has a citation. Ambiguous terms map to several candidates.
5. Subcortex: Tian S4, Harvard-Oxford subcortical and FreeSurfer aseg meshes.
6. `menti snap`: a headless PNG render of a view.
7. Overlays of local result files (parcel tables, CIFTI, GIFTI), read only from allowlisted local roots.
8. Function content: meta-analytic term associations and curated notes, each with a citation.
9. Volume atlases projected to the surface for display (Harvard-Oxford cortical, Julich-Brain, Brodmann), and fsaverage.

Later: live updates of an open browser tab.

The app runs locally. There is no hosted public site in this plan.

## Suggested File Layout

```text
frontend/src/
  components/
    BrainViewer/
    Controls/
    InfoPanel/
    SearchBar/
  data/
    surfaceData.ts
    loadScene.ts
    dataStore.ts
  state/
    viewUrl.ts
    urlSync.ts
  store/
    brainStore.ts

backend/
  main.py

pipeline/
  sources.yaml
  src/mentisphere_pipeline/
    sources.py   # manifest and license gate
    fetch.py     # fetch-sources
    fslr.py      # build-fslr
    demo.py      # build-demo
    buildio.py   # shared writers

menti/
  src/menti/
    resolve.py   # menti resolve
    lookup.py    # menti at
    viewurl.py   # menti show
    server.py    # menti serve
    aliases.yaml # cited aliases

scripts/
  check_no_data_files.py
```

Atlas files, surfaces and built meshes are not in the repository; they live in `$MENTI_DATA` (see `docs/DATA.md`).

## Naming

Current name: **MentiSphere**

Strengths:

- Sounds like a learning product, not just a research tool.
- "Sphere" hints at 3D exploration.
- Distinct enough to be memorable.

Weaknesses:

- "Menti" may read as mental health, mentoring, or general mind content rather than neuroanatomy.
- It does not immediately say "brain atlas" or "brain regions".
- It may feel softer than the scientific/educational direction of the app.

Recommendation:

Keep **MentiSphere** as a working name for now, but consider renaming before public release if the target audience is students, researchers, or clinicians who need immediate clarity.

Better name directions:

- **NeuroSphere**: closest upgrade; clearer brain association while preserving the 3D idea.
- **Cortex Atlas**: very clear, but narrower because the app also covers deep regions.
- **BrainRegion Atlas**: plain and searchable, less brand-like.
- **NeuroVista**: broad, visual, and learning-oriented.
- **Cerebra3D**: direct 3D brain signal, slightly product-like.
- **Atlas Cortex**: polished, but cortex-biased.
- **NeuroMap 3D**: descriptive and easy to understand.

Best practical choice right now:

- Use **MentiSphere** internally during development.
- Revisit naming after Milestone 2, once the product identity is clearer.
- If choosing today, use **NeuroSphere** for a broader public learning tool or **NeuroMap 3D** for a more explicit educational tool.

Before final branding, check domain availability, package-name availability, search collisions, and trademark risk.
