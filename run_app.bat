@echo off
title INV-INTEL Operations Launcher
echo ============================================================
echo   INV-INTEL - Ingestion ^& Inventory Automation Launcher
echo ============================================================
echo.

echo Cleaning up existing server processes on ports 8000, 3000, 8080...
for /f "tokens=5" %%a in ('netstat -aon ^| findstr :8000 ^| findstr LISTENING') do taskkill /F /PID %%a >nul 2>&1
for /f "tokens=5" %%a in ('netstat -aon ^| findstr :3000 ^| findstr LISTENING') do taskkill /F /PID %%a >nul 2>&1
for /f "tokens=5" %%a in ('netstat -aon ^| findstr :8080 ^| findstr LISTENING') do taskkill /F /PID %%a >nul 2>&1
echo.

REM Optional: force CPU-only for all engines (uncomment to disable GPU).
REM set INV_FORCE_CPU=1

set PYTHON_CMD=python
if exist .venv\Scripts\python.exe set PYTHON_CMD=.venv\Scripts\python.exe
set INV_ALLOW_ANONYMOUS=1

REM Detect compute device up front so you can see whether CUDA is actually
REM engaged (GLM-OCR, PaddleOCR, and llama.cpp all auto-use the GPU when present).
echo Detecting compute device...
%PYTHON_CMD% -c "from app.services import device; i=device.detect(); print('   Device:', i['device'].upper(), '| GPU:', i.get('device_name') or 'none', '| dtype:', i['dtype'], '| paddle_gpu:', i['paddle_gpu'])" 2>nul
if errorlevel 1 echo    (device probe skipped - check your Python environment)
echo.

REM 1. Start FastAPI Backend in background
echo [1/3] Starting Backend Server (Uvicorn http://127.0.0.1:8000)...
start "INV-INTEL Backend" /B %PYTHON_CMD% -m uvicorn app.main:app --host 127.0.0.1 --port 8000

REM 2. Start Frontend Server in background (served from frontend_new/ — NOT from root)
echo [2/3] Starting Frontend Server (HTTP http://localhost:3000)...
start "INV-INTEL Frontend" /B %PYTHON_CMD% -m http.server 3000 --directory frontend_new

REM 3. Trigger Local Llama.cpp & Qwen2.5-1.5B model initialization
echo [3/3] Initiating Local Llama.cpp Server...
start "INV-INTEL Llama Server" /B %PYTHON_CMD% -c "import logging; logging.basicConfig(level=logging.INFO); from app.services.llama_extractor import init_local_llama; init_local_llama()"

REM 4. Wait for uvicorn & HTTP server to boot (use ping sleep to avoid redirection errors)
ping 127.0.0.1 -n 4 >nul
echo.
echo Launching Ingestion Console in your browser...
start http://localhost:3000/
echo.
echo ============================================================
echo Systems are running! Press Ctrl+C or close this window to exit.
echo ============================================================
pause >nul
