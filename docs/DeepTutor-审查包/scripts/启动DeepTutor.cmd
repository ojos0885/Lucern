@echo off
chcp 65001 >nul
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
cd /d "%HOME_DIR%"
echo 正在启动 DeepTutor（后端 8001 / 前端 3782）...
echo 这个窗口不要关，关掉就等于停止服务。按 Ctrl+C 可停止。
echo.
"%HOME_DIR%.venv\Scripts\deeptutor.exe" start
