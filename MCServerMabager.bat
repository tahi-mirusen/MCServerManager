@echo off
cd /d "%~dp0"

set "TARGET_PY="
if exist "MCServerManager.py" set "TARGET_PY=MCServerManager.py"
if not defined TARGET_PY if exist "SetupServer.py" set "TARGET_PY=SetupServer.py"

if not defined TARGET_PY (
    echo [ERROR] MCServerManager.py or SetupServer.py was not found.
    pause
    exit /b
)

where pyw > nul 2>&1
if %errorlevel%==0 (
    start "" pyw "%TARGET_PY%"
    exit /b
)

where pythonw > nul 2>&1
if %errorlevel%==0 (
    start "" pythonw "%TARGET_PY%"
    exit /b
)

py "%TARGET_PY%"
pause
