#!/bin/bash
# Start the full backend from WSL (vllm and llama-cpp-python have no Windows wheels).
cd "$(dirname "${BASH_SOURCE[0]}")/backend"
source .venv-wsl/bin/activate
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
