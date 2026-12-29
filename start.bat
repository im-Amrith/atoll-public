@echo off
setlocal
cd /d "%~dp0"
title Atoll
rem Keep download caches in this folder, not on drive C:.
set "PIP_CACHE_DIR=%~dp0.cache\pip"
set "npm_config_cache=%~dp0.cache\npm"

rem Already running? Then just open it.
curl.exe -s -f -m 2 http://127.0.0.1:8000/api/health 2>nul | findstr /c:"ok" >nul && (
  echo Atoll is already running.
  start "" http://127.0.0.1:8000
  exit /b 0
)
netstat -ano | findstr /r /c:"127.0.0.1:8000 .*LISTENING" /c:"0.0.0.0:8000 .*LISTENING" >nul && (
  set "MSG=Another program is using port 8000. Close it, then run start.bat again."
  goto fail
)

py -3.12 --version >nul 2>&1 || (
  set "MSG=Python 3.12 is missing. Install it from https://www.python.org/downloads/ and run start.bat again."
  goto fail
)
where npm >nul 2>&1 || (
  set "MSG=Node.js is missing. Install version 22 or newer from https://nodejs.org and run start.bat again."
  goto fail
)

if not exist .venv\Scripts\python.exe (
  echo Creating the Python environment...
  py -3.12 -m venv .venv || (set "MSG=Could not create .venv. The error is above." & goto fail)
)

echo Installing server packages...
.venv\Scripts\python -m pip install -q --disable-pip-version-check -r backend\requirements.txt || (
  set "MSG=Could not install the server packages. Check your internet connection and the error above."
  goto fail
)

rem npm ci is slow, so run it only when the lock file changed.
fc /b frontend\package-lock.json frontend\node_modules\.atoll-lock >nul 2>&1 || (
  echo Installing web packages...
  call npm --prefix frontend ci || (set "MSG=Could not install the web packages. The error is above." & goto fail)
  copy /y frontend\package-lock.json frontend\node_modules\.atoll-lock >nul
)

echo Building the page...
call npm --prefix frontend run build || (set "MSG=Could not build the page. The error is above." & goto fail)

echo Starting Atoll at http://127.0.0.1:8000. Close this window to stop it.
rem Open the browser once the server answers, for up to 30 seconds.
start "" /b powershell -NoProfile -Command "foreach ($i in 1..60) { try { Invoke-WebRequest -UseBasicParsing -TimeoutSec 2 http://127.0.0.1:8000/api/health | Out-Null; Start-Process http://127.0.0.1:8000; break } catch { Start-Sleep -Milliseconds 500 } }"
.venv\Scripts\python -m uvicorn atoll.api:app --app-dir backend --port 8000 --timeout-graceful-shutdown 3
if errorlevel 1 (set "MSG=The server stopped with an error. It is shown above." & goto fail)
exit /b 0

:fail
echo.
echo %MSG%
pause
exit /b 1
