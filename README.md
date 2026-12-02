# Promo Video Generator

Create polished promotional videos from product information and images. Generate an AI-assisted storyboard, review and customize every scene, then render the finished video with narration, music, and your selected visual style.

## Features

- Generate product storyboards from descriptions, features, uploaded images, and a call to action.
- Create videos from 5 seconds up to 4 minutes, with paced scenes and layouts tailored to 1:1, 16:9, or 9:16.
- Review before rendering: assign images, choose layouts, and edit narration. Open a scene to drag its image and text or select either element to resize it from any edge or corner; image cropping is a separate tool. Double-click text to edit it inline; edits save when you click away.
- Customize solid, linear, or radial backgrounds with two or three colors, plus typography and text sizes; receive optional WCAG contrast warnings.
- Add generated narration or upload background music.
- Track rendering progress and browse video history.
- Reopen rendered storyboards to make frame edits and create a revised video without generating a new storyboard.

## Tech stack

- **Frontend:** Next.js, React, TypeScript
- **Backend:** Python, FastAPI, Pydantic
- **Generation and rendering:** Google Gemini, Edge TTS, MoviePy, Pillow

## Requirements

- Python 3.10 or later
- Node.js 20.9 or later
- A Google Gemini API key

## Setup

### 1. Configure the backend

From the project root, create and activate a virtual environment, then install the Python dependencies:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r Requirements.txt
Copy-Item .env.example .env
```

On macOS or Linux, use:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r Requirements.txt
cp .env.example .env
```

Add your Gemini API key to `.env`:

```dotenv
GEMINI_API_KEY_1=your_gemini_api_key
GEMINI_MODEL=gemini-2.5-flash
```

`GEMINI_API_KEY_2` and `GEMINI_API_KEY_3` are optional fallback keys. Never commit `.env` or share API keys.

Start the API from the project root:

```bash
uvicorn main:app --reload
```

The API runs at `http://127.0.0.1:8000`; interactive API documentation is available at `http://127.0.0.1:8000/docs`.

### 2. Configure the frontend

In a second terminal:

```bash
cd frontend
npm ci
npm run dev
```

Open `http://localhost:3000`. The frontend uses `http://127.0.0.1:8000` as its default API URL. To use a different backend, set `NEXT_PUBLIC_API_BASE_URL` in `frontend/.env.local`.

## Run tests

From the project root, run the focused backend regression tests:

```bash
python -m unittest test_scene_pacing_layout test_history_video_edit test_product_typography -v
```

For frontend checks:

```bash
cd frontend
npm run lint
npm run build
```

## Project structure

```text
.
├── main.py                 # FastAPI application and API routes
├── models/                 # Product and storyboard models
├── services/               # Storyboards, assets, audio, history, and rendering
├── assets/                 # Runtime image, audio, and processed assets
├── outputs/                # Rendered videos and temporary files
├── frontend/               # Next.js application
└── test_*.py               # Backend tests and manual test scripts
```

User uploads, generated videos, local history, virtual environments, and environment files are runtime data and are excluded by `.gitignore`.
