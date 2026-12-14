# RefracIQ

Interactive refractory engineering application combining an ML + domain-constraint recommender, explainable suitability screening, side-by-side material comparison (with optional LLM enrichment), and automated PDF screening reports.

## Architecture

```text
React + Vite UI (frontend/)
  └── FastAPI Backend (app.py)
        ├── Catalog & Metadata (refraciq/catalog.py) → materials.csv
        ├── ML Recommender (refraciq/recommender.py) → RandomForest + domain constraints
        ├── Engineering Screening & Risk Flags (refraciq/screening.py)
        ├── Knowledge Base & LLM Agent Enrichment (refraciq/knowledge.py)
        └── PDF Report Builder (refraciq/reporting.py)
```

## Run locally

### 1. Start the FastAPI backend

```powershell
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app:app --reload --port 8000
```

Optional LLM enrichment for comparison: set `GEMINI_API_KEY` or `OPENAI_API_KEY` in your environment before starting `uvicorn`. If not set, RefracIQ uses its internal engineering knowledge base.

### 2. Start the React frontend (development)

```powershell
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173`. Vite proxies `/api/*` requests to `http://127.0.0.1:8000`.

### Production single-server build

```powershell
cd frontend
npm run build
cd ..
.\.venv\Scripts\uvicorn.exe app:app --port 8000
```

FastAPI automatically serves `frontend/dist` when present.

## Deploy on Render

This repository includes [Dockerfile](Dockerfile), [.dockerignore](.dockerignore), and [render.yaml](render.yaml) for one-click single-service deployment on Render:

1. Push the latest commit (including `Dockerfile`, `.dockerignore`, and `render.yaml`) to GitHub.
2. In the [Render Dashboard](https://dashboard.render.com/), click **New +** -> **Blueprint** (or **Web Service** -> select `anirban1221/RefracIQ`).
3. Render reads `render.yaml`, builds the React frontend and Python backend in Docker, and runs health checks against `/api/health`.
4. *(Optional)* In Render's **Environment** tab, add `GEMINI_API_KEY`, `GROQ_API_KEY`, or `OPENAI_API_KEY` to enable LLM commentary in **Compare Materials**.

## Current scope and limits

- Top-3 family and 3–4 candidate recommendation uses a `RandomForestClassifier` trained on `materials.csv` combined with deterministic chemical/thermal engineering constraints.
- Missing properties are reported explicitly as **Insufficient data**.
- Electrical insulation checks return **Insufficient data** for direct numeric verification because `materials.csv` contains no electrical resistivity column; family-level dielectric guidance is included for context.
- Thermal shock, chemical corrosion, and mechanical degradation risk levels are rule-based engineering indicators until failure-labelled operational data is available.
- Crystal structures are family-level mineralogical references; catalog `source_ids` await a full bibliographic source register.
