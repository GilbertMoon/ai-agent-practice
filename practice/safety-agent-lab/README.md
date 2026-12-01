# Chapter 15 Safety Agent Starter Kit

Windows PowerShell · Python 3.12 · Offline synthetic classroom lab. Do not use the generated documents as safety guidance or work authorization.

## Startup

From this directory, run the following. Stop if any verification port is occupied by another process.

```powershell
./scripts/preflight.ps1
./scripts/setup.ps1 -Backend Local -PgBin 'C:/Program Files/PostgreSQL/18/bin'
./.venv/Scripts/python.exe scripts/seed.py
```

The native path needs pgvector installed in the selected PostgreSQL installation. It creates a separate cluster, DB and login under this checkout. The optional Docker path is `./scripts/setup.ps1 -Backend Docker`; it uses a checkout-specific Compose project. Do not remove its volume to recover from a command error. Database setup is local-only. Keep the generated `.env` private. To keep a setup log, `./scripts/setup.ps1 ... *>&1 | Tee-Object setup.log` works in Windows PowerShell 5.1 and PowerShell 7.

Use three terminals in this directory:

```powershell
./.venv/Scripts/python.exe -m uvicorn app:app --host 127.0.0.1 --port 8000
./.venv/Scripts/python.exe -m streamlit run dashboard.py --server.address 127.0.0.1 --server.port 8501
./.venv/Scripts/python.exe scripts/smoke_test.py
```

Run the first two commands in separate terminals. Open `http://127.0.0.1:8000/docs` and `http://127.0.0.1:8501`. Use Ctrl+C in those terminals and `./scripts/stop.ps1` when finished.

## DataOps and evaluation

`scripts/generate_fixture.py` generates v1/v2/additional PDFs per category, blank/low-text pages, a broken PDF, and a SHA-256 manifest at `data/fixtures/manifest.json`. `scripts/seed.py --variant v2` stages revisions. Activate a candidate only after checking its reference page. Seed the four v1 files first in a clean DB to obtain version IDs 1–4 for the checked-in evaluation file. On a reused DB, verify the active version IDs and create a new dataset version when changing reference pages.

`scripts/seed.py --variant extra` adds an active `LAB-*-EXTRA` document with a different lab code in each category. While those documents are active, single-category questions abstain because the evidence conflicts, `scripts/smoke_test.py` fails its answer check, and the checked-in evaluation drops to 2/12 for both profiles. After observing that effect, deactivate the four extra documents (`DELETE /documents/LAB-FALL-EXTRA` and the other three, or the DataOps tab) before running the smoke test or the evaluation.

```powershell
./.venv/Scripts/python.exe evaluate.py evaluation/synthetic-v1.json --profile baseline
./.venv/Scripts/python.exe evaluate.py evaluation/synthetic-v1.json --profile improved
./.venv/Scripts/python.exe -m unittest discover -s tests -v
```

Compare the profiles with the same data and SHA. Baseline searches the first requested category, improved searches all requested categories. Reference coverage requires every expected document/version/page in the union of selected per-tool results, with at most five hits per tool. This measure is distinct from global Hit@5.

OFFLINE is the only approved runnable mode in this kit. REAL_DATA and LIVE are recognized approval gates and fail closed. Actual document ingestion or external transmission, paid calls, and public deployment require separate approval and implementation review. Manual candidate approval remains the course path. Automatic quality-gate activation, production authentication, job queues, external deployment and real safety decisions are outside the local exercise.
