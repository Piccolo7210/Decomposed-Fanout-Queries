# Fan-Out Visualizer

A small project that breaks a user prompt into sub-queries and shows them inside ChatGPT.

## Project structure

### `backend/`
Python FastAPI service that sends a prompt to an Ollama model, captures the tool-based sub-query decomposition, and stores session output in `sub_queries.json`.

- `main.py` — API server and decomposition flow
- `requirements.txt` — Python dependencies
- `sub_queries.json` — saved session data

### `extension/`
Chrome extension that watches ChatGPT prompts and opens a sidebar with the generated fan-out queries.

- `content.js` — injects the sidebar into ChatGPT pages and calls the backend
- `background.js` — sets default extension settings
- `panel.html` / `popup.js` — small popup to configure backend URL and model
- `panel.css` — sidebar styling
- `manifest.json` — extension configuration

## How it works

1. You send a prompt in ChatGPT.
2. The extension detects the prompt and sends it to the backend.
3. The backend asks Ollama to split the prompt into sub-queries.
4. The extension displays those sub-queries in a sidebar.

## Quick start

- Run the backend from `backend/`
- Load `extension/` as an unpacked Chrome extension
- Open ChatGPT and submit a prompt

This repo is mainly a lightweight demo of LLM query decomposition plus a browser-based visualization layer.
