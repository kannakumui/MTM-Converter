@echo off
setlocal
cd /d "%~dp0"
set "APP_PY=.venv\Scripts\python.exe"
if exist "%APP_PY%" goto install
py -3.12 -m venv .venv 2>nul
if not exist "%APP_PY%" python -m venv .venv
if not exist "%APP_PY%" goto missing
:install
"%APP_PY%" -c "import uvicorn,fastapi,httpx,zen,pydantic" 2>nul && goto start
"%APP_PY%" -c "import sys,platform;sys.exit(0 if sys.version_info[:2]==(3,12) and platform.machine().lower()=='amd64' else 1)"
if errorlevel 1 goto online
if not exist "wheelhouse\*.whl" goto online
"%APP_PY%" -m pip install --no-index --find-links=wheelhouse -r requirements.txt
if errorlevel 1 goto fail
goto start
:online
"%APP_PY%" -m pip install -r requirements.txt
if errorlevel 1 goto fail
:start
if /I "%~1"=="configure" goto config
echo MTM Converter   http://127.0.0.1:8765/
"%APP_PY%" run.py
if errorlevel 1 goto fail
exit /b 0
:config
"%APP_PY%" configure.py
pause
exit /b
:missing
echo Please install Python 3.12 x64 from python.org and enable PATH.
:fail
echo Startup failed. See the error above and README.md.
pause
exit /b 1
