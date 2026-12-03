#!/bin/bash
# Start the full backend from WSL (vllm and llama-cpp-python have no Windows wheels).
# WSL2 forwards localhost, so Windows can reach it at http://127.0.0.1:8000.
cd "$(dirname "${BASH_SOURCE[0]}")/backend"
source .venv-wsl/bin/activate
uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
