@echo off
setlocal
set "HOME_DIR=%~dp0"
set "PATH=%HOME_DIR%.venv\Scripts;%HOME_DIR%node;%PATH%"
set "PYTHONIOENCODING=utf-8"
rem --- MinerU local parsing: force CPU-friendly pipeline backend + workspace caches
set "DEEPTUTOR_MINERU_BACKEND=pipeline"
set "MINERU_MODEL_SOURCE=modelscope"
set "MODELSCOPE_CACHE=%HOME_DIR%.cache\modelscope"
set "HF_HOME=%HOME_DIR%.cache\huggingface"
set "MINERU_TOOLS_CONFIG_JSON=%HOME_DIR%.cache\mineru.json"
set "DEEPTUTOR_EMBED_CONCURRENCY=4"
cd /d "%HOME_DIR%"
if not exist "%HOME_DIR%data" mkdir "%HOME_DIR%data"
rem --- local GPU embedding server (OpenAI-compatible, port 8123) must be up first
if exist "%HOME_DIR%local-embed\start-embed.cmd" call "%HOME_DIR%local-embed\start-embed.cmd"
"%HOME_DIR%.venv\Scripts\deeptutor.exe" start --no-browser --detach > "%HOME_DIR%data\shortcut-start.log" 2>&1
exit /b 0
