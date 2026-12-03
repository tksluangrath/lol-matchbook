# LoL Matchbook

lol-matchbook gives you League of Legends matchup tips during champ select. It reads your pick and your lane opponent from the League client, then shows advice for the early, mid, and late game. You can also ask follow-up questions in a chat box.

It runs on your own computer. Advice is computed ahead of time and stored in a local database, so answers show up instantly and the app doesn't use your GPU while you play.

This is a fan project. It is not made or endorsed by Riot Games.

## How it works

- **Data:** match data from the Riot API is grouped by matchup, lane, and rank.
- **Advice:** a small fine-tuned model writes early, mid, and late game tips for each matchup ahead of time. The tips are saved in an embedded Postgres database.
- **Lookup:** `GET /advice` reads the saved tips. If your rank has no data, it uses a nearby rank. If the matchup has no data at all, it shows a short description of each champion.
- **Follow-ups:** `/ask` streams answers from a quantized model running on your CPU, with a fact check on the result.
- **Auto-detect:** the backend watches the League client's local API and sends your champ-select state to the app.

## Repo layout

```
backend/    FastAPI app, data pipeline, fine-tuning code, and tests
frontend/   React + Vite chat UI
desktop/    Tauri app that bundles the backend and frontend
```

## Setup

You need a Riot API key from https://developer.riotgames.com/.

```bash
cp .env.example .env    # add your RIOT_API_KEY

# backend
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload

# frontend (in a second terminal)
cd frontend
npm install
npm run dev
```

Then open http://localhost:5173.

`requirements.txt` includes the training tools (torch, vllm). If you only want to run the app, install `requirements-serving.txt` instead.

You can also run just the backend with Docker: `docker compose up`.

### Windows

`vllm` and `llama-cpp-python` don't have Windows wheels. For the full backend, use WSL2 with Ubuntu and Python 3.10 to 3.12:

```bash
cd backend
python3 -m venv .venv-wsl && source .venv-wsl/bin/activate
pip install -r requirements.txt
cd .. && bash wsl-dev.sh
```

## Chat commands

- `/advice <champ> vs <champ> [rank] [role]`: matchup advice. Rank and role come from the dropdowns if you leave them out.
- `/ask <question>`: a follow-up question. Plain text works too.
- `/report <bug|matchup> <message>`: report a bug or a bad tip.
- `/help`: list the commands.

## Desktop app

The Tauri app in `desktop/` bundles the backend as a sidecar binary. To build it:

1. Build the backend binary from `backend/` with its venv active: `pip install pyinstaller && pyinstaller lol-matchbook-backend.spec`. The binary lands in `backend/dist/`.
2. Copy it to `desktop/src-tauri/binaries/lol-matchbook-backend-<target-triple>` (add `.exe` on Windows). Get the target triple with `rustc --print host-tuple`.
3. Run `cargo tauri build` from `desktop/src-tauri/` (needs `cargo install tauri-cli`). This also builds the frontend.

## Tests

```bash
cd backend && pytest tests
cd ../frontend && npm test && npm run build
```

Some backend tests need the full training stack (`requirements.txt`) and local training data. GitHub Actions runs only the tests that don't; see the `--ignore` list in `.github/workflows/backend-tests.yml`.

## License

MIT. League of Legends and Riot Games are trademarks of Riot Games, Inc. This project uses Riot data under Riot's Developer API terms.
