# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview
MentiSphere is being built as a viewer of real brain anatomy: fsLR 32k and fsaverage cortical surfaces colored by several atlases, and real subcortical meshes. The planned command-line tool, `menti`, resolves region names and coordinates to atlas parcels and produces links and snapshots of exact views. It will overlay the user's own result files, read from local paths. Function information will come only from cited sources.

Licensed source files live in a sources folder and built data in a local folder outside git (`$MENTI_DATA`). The user's own result files stay where they are and will be read from local paths; they are never copied into the repository or `$MENTI_DATA`. See `docs/DATA.md`. The frontend draws only what a data folder provides; without one it shows how to build the demo dataset.

## Development Commands

### Initial Setup
```bash
# Install dependencies
npm install
cd backend && pip install -r requirements.txt

# Start development servers
npm run dev  # Runs both frontend (port 3000) and backend (port 8000)
```

### Frontend Commands
```bash
cd frontend
npm run dev        # Start Vite dev server on port 3000
npm run build      # Build for production
npm run typecheck  # Run TypeScript type checking
npm run lint       # Run ESLint
```

### Backend Commands
```bash
cd backend
python main.py              # Start FastAPI server on port 8000
pytest                      # Run tests
python -m pytest -v         # Run tests with verbose output
```

## Architecture

### Frontend Structure
- **React + TypeScript** with Vite
- **Three.js/React-Three-Fiber** for 3D rendering
- **Zustand** for state management
- **TailwindCSS** for styling
- Components in `frontend/src/components/`:
  - `BrainViewer/`: surface meshes colored by atlas labels (parcel borders darkened), camera, click picking
  - `Controls/`: atlas, surface, hemisphere and view controls, data banners, the no-data page, URL notice
  - `InfoPanel/`: id, name, atlas, hemisphere, license and citation of the selected region
  - `SearchBar/`: name search over the regions of the drawn atlas (from `catalog.json`)
- `src/data/`: reads the built data folder over `/data/...` (manifest, catalog, GLB surfaces, label arrays), validates it and builds one colored geometry per hemisphere; `src/state/surfaceSelection.ts` keeps the URL `ids` in step with clicks
- `frontend/dev/mentiDataPlugin.ts`: dev-server and e2e middleware that serves `$MENTI_DATA` at `/data/` (layout paths only, read-only)

### Backend Structure
- **FastAPI** with async support
- **Main entry**: `backend/main.py`
- Serves only `/` and `/api/health`; the region API was removed because the viewer reads regions from the built data folder

### Data Pipeline
1. **Atlas Processing**: NIfTI → 3D meshes → glTF format
2. **Metadata**: Region descriptions, functions, citations
3. **Search Index**: Text embeddings for semantic search

## Key Implementation Priorities

### Phase 1 (MVP, done and superseded)
The first prototype drew 12 placeholder regions with a quiz and a Both/Surface/Deep filter; that prototype was removed once the viewer drew real surfaces from a data folder (the backend region API and `data/metadata/regions.json` were removed later).

### Phase 2
1. License-gated source manifest and data guard
2. Real fsLR surfaces with Schaefer 2018, HCP-MMP 1.0 and DKT labels (fsLR, Schaefer and HCP-MMP done; DKT not built yet)
3. Frontend on the real surface with atlas switch and view state in the URL
4. `menti resolve / at / show / serve` with a region catalog and cited aliases

### Phase 3
1. Subcortical meshes (Tian S4, Harvard-Oxford, FreeSurfer aseg)
2. `menti snap` (headless PNG of a view)
3. Overlays of local result files (parcel tables, CIFTI, GIFTI)
4. Cited function content
5. Volume atlases projected to the surface, and fsaverage

## Data Sources
- Surfaces and atlases: HCP S1200 fsLR 32k, fsaverage, HCP-MMP 1.0, Desikan-Killiany/DKT, Schaefer 2018, Harvard-Oxford, Julich-Brain, Brodmann, Tian S4
- **Neurosynth**: Function-region associations
- Every source is listed in `pipeline/sources.yaml` with its license and citation, and is built only when its license is audited, local use is allowed and a checksum is recorded.

## Performance Targets
- Initial load: <3 seconds
- 3D interaction: 60fps
- Search response: <200ms
- Mobile memory: <100MB

## Scientific Accuracy Requirements
- All region functions must include citations
- Never generate fictional brain region data
- Use authoritative sources only (BrainInfo, Neurosynth)
- Include uncertainty indicators where appropriate

## API Endpoints (Planned)
```
GET /api/models/{atlas}/manifest  # Get 3D model paths
GET /api/atlases          # List available atlases
```

## Testing Approach
- Frontend: Component tests with React Testing Library
- Backend: pytest with async support
- E2E: Playwright for critical user flows
- Visual: Three.js rendering consistency

## Current Status
✅ Basic project structure created
✅ Frontend setup with React + Three.js
✅ Backend setup with FastAPI
✅ Viewer of a built data folder (surface, atlas switch, selection, URL state), exercised with the synthetic demo dataset
✅ The 12 placeholder regions, the quiz and the Both/Surface/Deep filter are removed
✅ License-gated source manifest and data guard (CI)
✅ `menti-pipeline fetch-sources` and `build-fslr`: fsLR 32k surfaces with HCP-MMP 1.0 and Schaefer 2018 labels (space MNI152NLin6Asym)
⏳ DKT and fsaverage surfaces (not built yet)
⏳ `menti` CLI
⏳ Overlays, function content

---

## 📝 Project Memory Log

This section maintains a living record of important decisions, implementations, and learnings. Update after major features, architectural decisions, challenges, or work sessions.

### [2025-01-23] - Initial Project Setup

#### What Changed
- Created MentiSphere project structure with frontend/backend separation
- Set up React + Three.js frontend with basic 3D sphere placeholder
- Initialized FastAPI backend with health check endpoints
- Established component structure: BrainViewer, InfoPanel, SearchBar

#### Key Decisions
- **Chose React-Three-Fiber over vanilla Three.js**: Better React integration and declarative 3D scene management
- **Monorepo with npm workspaces**: Simplified dependency management between frontend/backend
- **Start with static JSON before database**: Faster MVP iteration, easier testing
- **Single atlas (Brainnetome) first** (superseded): Reduced complexity for initial implementation
- **Vite over Create React App**: Faster builds and better TypeScript support

#### Challenges & Solutions
- **Challenge**: Scope creep with multiple atlases and complex features
- **Solution**: Phased approach - MVP with placeholder, then real data, then advanced features
- **Challenge**: Performance requirements (60fps, <3s load)
- **Solution**: Plan for progressive enhancement, LOD system, and lazy loading from the start

#### Patterns Established
- Component structure in `frontend/src/components/[ComponentName]/`
- API routes follow RESTful conventions `/api/[resource]`
- Separation of concerns: rendering (BrainViewer), data (InfoPanel), interaction (SearchBar)

#### Next Steps
- Implement real brain mesh loading from glTF files
- Create mock JSON data for brain regions
- Add state management with Zustand
- Implement region click detection with raycasting

---

### Template for Future Updates
```markdown
### [DATE] - [TOPIC/FEATURE]

#### What Changed
- [List concrete implementations]

#### Key Decisions
- [Decision]: [Reasoning]

#### Challenges & Solutions
- **Challenge**: [Description]
- **Solution**: [How it was resolved]

#### Patterns Established/Learned
- [What worked well]
- [What to avoid]

#### Next Steps
- [Immediate priorities]
```