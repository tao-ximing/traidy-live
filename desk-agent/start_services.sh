#!/bin/bash
# Starts the local services in the background: Holo on :18090, OCR on :18093. Logs go to runtime/.
# env: LLAMA_SERVER (llama-server.exe), OCR_PYTHON (a Python with requirements-ocr.txt installed)
cd "$(dirname "$0")"; mkdir -p runtime
LLAMA_SERVER="${LLAMA_SERVER:-$HOME/work/shared/llama.cpp-b11193/llama-server.exe}"
M=$(python models.py holo-3.1-4b path); P=$(python models.py holo-3.1-4b mmproj)
"$LLAMA_SERVER" -m "$M" --mmproj "$P" -ngl 999 -c 16384 -fa on --jinja --host 127.0.0.1 --port 18090 --no-webui > runtime/holo.log 2>&1 &
"${OCR_PYTHON:-python}" ocr_server.py > runtime/ocr.log 2>&1 &
echo "started; wait for 'ocr ready' in runtime/ocr.log and curl http://127.0.0.1:18090/health"
