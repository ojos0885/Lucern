@echo off
rem Start the local GPU embedding server (OpenAI-compatible, port 8123) silently.
rem pythonw.exe has no console, so nothing flashes on screen.
setlocal
set "HOME_DIR=%~dp0..\"
for %%I in ("%HOME_DIR%") do set "HOME_DIR=%%~fI\"
set "PY=%HOME_DIR%.venv\Scripts\pythonw.exe"
set "MODELSCOPE_CACHE=%HOME_DIR%.cache\modelscope"
set "HF_HOME=%HOME_DIR%.cache\huggingface"
if not defined LOCAL_EMBED_MODEL set "LOCAL_EMBED_MODEL=%MODELSCOPE_CACHE%\models\Qwen--Qwen3-Embedding-0.6B\snapshots\master"
if not defined LOCAL_EMBED_NAME set "LOCAL_EMBED_NAME=qwen3-embedding-0.6b"
if not defined LOCAL_EMBED_PORT set "LOCAL_EMBED_PORT=8123"
if not defined LOCAL_EMBED_MAX_TOKENS set "LOCAL_EMBED_MAX_TOKENS=1024"
if not defined LOCAL_EMBED_BATCH set "LOCAL_EMBED_BATCH=16"
rem Reduce CUDA allocator fragmentation: the server holds the model for days and
rem long textbooks produce several distinct activation sizes.
if not defined PYTORCH_CUDA_ALLOC_CONF set "PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True"
rem Cross-encoder reranking is served from here too (POST /v1/rerank), so the
rem main app never has to import torch / transformers / sentence-transformers.
if not defined LOCAL_RERANK_MODEL set "LOCAL_RERANK_MODEL=%MODELSCOPE_CACHE%\models\BAAI--bge-reranker-base\snapshots\master"
if not defined LOCAL_RERANK_NAME set "LOCAL_RERANK_NAME=bge-reranker-base"
if not defined LOCAL_RERANK_MAX_LENGTH set "LOCAL_RERANK_MAX_LENGTH=512"
if not defined LOCAL_RERANK_PRELOAD set "LOCAL_RERANK_PRELOAD=1"
rem Preload both models at service start. Loading takes ~14 s for the embedding
rem model; doing it here overlaps with the DeepTutor backend boot instead of
rem landing inside the warm-up (and the user's first query).
if not defined LOCAL_EMBED_PRELOAD set "LOCAL_EMBED_PRELOAD=1"

rem Already running? Do nothing.
netstat -ano | findstr /r /c:"%LOCAL_EMBED_PORT%.*LISTENING" >nul
if not errorlevel 1 exit /b 0

if not exist "%HOME_DIR%data" mkdir "%HOME_DIR%data"
start "" /b cmd /c ""%PY%" -u "%HOME_DIR%local-embed\server.py" >> "%HOME_DIR%data\local-embed.log" 2>&1"
exit /b 0
