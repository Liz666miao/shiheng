@echo off
setlocal
chcp 65001 >nul
title Shiheng Launcher
set "ROOT=%~dp0"
set "PYTHON_EXE="

if exist "%ROOT%backend\.venv\Scripts\python.exe" call :try_python "%ROOT%backend\.venv\Scripts\python.exe"
if not defined PYTHON_EXE if exist "%ROOT%.venv\Scripts\python.exe" call :try_python "%ROOT%.venv\Scripts\python.exe"
if not defined PYTHON_EXE for /d %%P in ("%LocalAppData%\Programs\Python\Python*") do call :try_python "%%~fP\python.exe"
if not defined PYTHON_EXE for /f "delims=" %%P in ('where python 2^>nul') do call :try_python "%%P"
if not defined PYTHON_EXE (
  echo No usable Python with uvicorn was found.
  echo Install backend requirements with your actual Python interpreter, then retry.
  goto :failed
)
where node >nul 2>&1
if errorlevel 1 (
  echo Node.js was not found in PATH.
  goto :failed
)
where npm >nul 2>&1
if errorlevel 1 (
  echo npm was not found in PATH.
  goto :failed
)
set "WEB_DIR=%ROOT%miniprogram-uniapp"
if not exist "%WEB_DIR%\node_modules\@dcloudio\vite-plugin-uni" set "WEB_DIR=%ROOT%legacy\miniprogram-taro"
if not exist "%WEB_DIR%\node_modules" (
  echo Frontend dependencies are missing. Run npm install in miniprogram-uniapp first.
  goto :failed
)
echo Python: "%PYTHON_EXE%"
echo Project: "%ROOT%"
if /i "%~1"=="--check" exit /b 0

call :port_in_use 8000
if errorlevel 1 (
  start "shiheng-backend" /D "%ROOT%backend" cmd /k ""%PYTHON_EXE%" -m uvicorn app.main:app --host 127.0.0.1 --port 8000"
) else (
  echo Port 8000 is already in use; leaving its service unchanged.
)
call :port_in_use 10086
if errorlevel 1 (
  start "shiheng-h5" /D "%WEB_DIR%" cmd /k "npm run dev:h5"
) else (
  echo Port 10086 is already in use; leaving its service unchanged.
)
call :port_in_use 10087
if errorlevel 1 (
  start "shiheng-admin" /D "%ROOT%" cmd /k ""%PYTHON_EXE%" -m http.server 10087 --bind 127.0.0.1 --directory admin"
) else (
  echo Port 10087 is already in use; leaving its service unchanged.
)

echo Waiting for backend, H5 and admin HTTP responses, up to 90 seconds...
powershell -NoProfile -Command "$urls=@('http://127.0.0.1:8000/health','http://127.0.0.1:10086/','http://127.0.0.1:10087/'); $end=(Get-Date).AddSeconds(90); do { $ready=$true; foreach($url in $urls) { try { $r=[Net.WebRequest]::Create($url); $r.Proxy=$null; $r.Timeout=1000; $response=$r.GetResponse(); $response.Close() } catch { $ready=$false } }; if($ready) { exit 0 }; Start-Sleep -Milliseconds 500 } while((Get-Date) -lt $end); exit 1"
if errorlevel 1 (
  echo A service did not become ready. Read its terminal error; do not delete data or reinstall blindly.
  goto :failed
)

start "" "http://127.0.0.1:10086"
start "" "http://127.0.0.1:10087"
echo Mini program: http://127.0.0.1:10086
echo Admin: http://127.0.0.1:10087
echo Keep the service windows open. Closing them stops the preview.
echo If an old tab reports ChunkLoadError, press Ctrl+F5 after these services are ready.
pause
exit /b 0

:try_python
if defined PYTHON_EXE exit /b 0
if not exist "%~1" exit /b 0
set "CANDIDATE=%~1"
if not "%CANDIDATE:WindowsApps=%"=="%CANDIDATE%" exit /b 0
"%~1" -c "import sys, uvicorn; assert sys.version_info >= (3, 11)" >nul 2>&1
if not errorlevel 1 set "PYTHON_EXE=%~1"
exit /b 0

:port_in_use
powershell -NoProfile -Command "if (Get-NetTCPConnection -State Listen -LocalPort %1 -ErrorAction SilentlyContinue) { exit 0 }; exit 1"
exit /b %errorlevel%

:failed
if /i "%~1"=="--check" exit /b 1
pause
exit /b 1
