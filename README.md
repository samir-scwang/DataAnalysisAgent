# Chat Demo

`demo/chat_v2` is the browser-based DeepAnalyze demo. It includes the backend API, the workspace/file layer, the frontend UI, and both local and Docker execution modes.

[Chinese Version](./README_ZH.md)

## Features

- Upload and manage tables, databases, text files, logs, and documents in the workspace
- Preview common workspace files directly in the UI
- Stream structured `<Analyze> / <Understand> / <Code> / <Execute> / <File> / <Answer>` blocks
- Execute Python analysis code inside the workspace
- Export Markdown and PDF reports
- Switch between Chinese and English UI
- Run code either locally or inside Docker
- Choose model provider: Local, HeyWhale API, or Custom OpenAI-compatible API

## Model Provider Settings

In the left configuration panel:

- `Local`: uses your local DeepAnalyze-compatible endpoint.
- `HeyWhale API`: requires `API Key`; API base uses the built-in HeyWhale endpoint by default.
- `Custom Model`: requires your own `Model Name` and `API Base`; `API Key` is optional.

When provider is `Custom Model`, the frontend automatically prepends a structured data-analysis system prefix:

- English UI => English prefix
- Chinese UI => Chinese prefix

For local or HeyWhale DeepAnalyze usage, this extra prefix is not injected.

## Prerequisites

### 1. Model service

Start a DeepAnalyze model service first, for example:

```bash
vllm serve DeepAnalyze-8B
```

By default the chat demo connects to an OpenAI-compatible endpoint around `http://localhost:8000`.

### 2. Python, uv, and Node.js

Recommended setup:

- Python: install Python `3.12`
- `uv`: use it to create and manage the backend `.venv`
- Node.js: use a version that can run the bundled Next.js frontend

Create the backend virtual environment once:

```bash
cd demo/chat_v2
uv sync
```

Install frontend dependencies once:

```bash
cd demo/chat_v2/frontend
npm install
cd ..
```

### 3. Environment variables

Use the sample config file:

```bash
cd demo/chat_v2
cp .env.example .env
```

Windows:

```powershell
cd demo/chat_v2
Copy-Item .env.example .env
```

Important:

- Never keep the sample placeholder secrets for real deployments.
- For production deployments, set:

```env
DEEPANALYZE_DEPLOYMENT=production
```

In production mode, the backend will refuse to start if:

- `DEEPANALYZE_JWT_SECRET` is missing or still the sample placeholder
- `DEEPANALYZE_MYSQL_URL` still uses the sample default credentials

## Backend Environment

The backend now uses a project-local `.venv` managed by `uv`.

- `uv sync` creates or updates `.venv`
- `uv run python backend.py` always uses the project-local interpreter
- `start.bat` and `start.sh` automatically run `uv sync --frozen` before starting the backend

## Sessions and Redis

- Session metadata and chat messages are stored in Redis
- The default Redis URL is `redis://localhost:6379/0`
- `start.bat` and `start.sh` automatically run `docker compose up -d redis`
- You can also start Redis manually:

```bash
cd demo/chat_v2
docker compose up -d redis
```

## Execution Modes

### Local mode

Recommended as the default if the local machine already has the required Python data-analysis dependencies.

```env
DEEPANALYZE_EXECUTION_MODE=local
```

### Docker mode

Use this if you want an isolated execution environment.

```env
DEEPANALYZE_EXECUTION_MODE=docker
```

Important:

- The system does not auto-build the Docker image
- If the target machine has no image, Docker execution will fail immediately
- You must build the image manually first

Example:

```bash
cd demo/chat_v2
docker build -t deepanalyze-chat-exec:latest -f Dockerfile.exec .
```

## Run

### Linux / macOS

```bash
cd demo/chat_v2
bash start.sh
```

Stop:

```bash
cd demo/chat_v2
bash stop.sh
```

### Windows

```bat
cd demo\chat_v2
start.bat
```

Stop:

```bat
cd demo\chat_v2
stop.bat
```

Default addresses after startup:

- Frontend: `http://localhost:4000`
- Backend API: `http://localhost:8200`
- File service: `http://localhost:8100`

## PDF Export

PDF export depends on:

- `pypandoc`
- `pandoc`
- `xelatex`

Behavior details:

- If `pandoc` is missing, the backend will try to auto-download it (enabled by default).
- `xelatex` is still required and must be installed manually.
- You can control this with:
  - `DEEPANALYZE_PDF_AUTO_DOWNLOAD_PANDOC` (`true` by default)
  - `DEEPANALYZE_PDF_PANDOC_CACHE_DIR` (optional pandoc cache path)

## Directory Overview

- `backend.py`: backend startup entry
- `backend_app/`: FastAPI backend implementation
- `frontend/`: Next.js frontend
- `Dockerfile.exec`: Docker image for code execution
- `workspace/`: per-session workspace
- `logs/`: runtime logs

## Extension point index (start here)

- Backend service-layer extension points: `backend_app/services/README.md`
- Frontend three-panel “large file” extension points: `frontend/components/README.md`
