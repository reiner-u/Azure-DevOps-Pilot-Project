@echo off
setlocal
cd /d "%~dp0"

rem ===========================================================================
rem  Run Converter.bat  --  opens the ADO Migration Tool from its Python source.
rem
rem  There is NO .exe involved here, so there is nothing for antivirus to flag
rem  or quarantine. This file changes no setting on the machine: it only starts
rem  the Python program, the same one the .exe wraps.
rem
rem  Keep this file in the SAME folder as the "scripts" folder. The machine
rem  needs Python 3 (most dev machines have it; "python --version" in a command
rem  prompt will say). If the window never appears, double-click is hard to
rem  debug, so run this from a command prompt as:   "Run Converter.bat" debug
rem ===========================================================================

if not exist "%~dp0scripts\converter_gui.py" (
  echo This launcher has been separated from its "scripts" folder.
  echo Keep "Run Converter.bat" and the "scripts" folder together in one place.
  echo.
  pause
  exit /b 1
)

rem --- find a Python 3 to run with ---
set "PY="
py -3 -c "import sys" >nul 2>&1
if not errorlevel 1 set "PY=py -3"
if not defined PY (
  python -c "import sys" >nul 2>&1
  if not errorlevel 1 set "PY=python"
)
if not defined PY (
  echo Python 3 was not found on this machine.
  echo Either ask IT to install Python 3 ^(Software Center^), or use the folder
  echo build of the tool instead -- the zip named ADO_Migration_Tool_v..._folder.
  echo.
  pause
  exit /b 1
)

rem --- the converter needs one extra library: openpyxl (standard library otherwise) ---
%PY% -c "import openpyxl" >nul 2>&1
if errorlevel 1 (
  echo Setting up the one library the converter needs ^(openpyxl^)...
  %PY% -m pip install --user --quiet openpyxl >nul 2>&1
  %PY% -c "import openpyxl" >nul 2>&1
  if errorlevel 1 (
    echo Could not set up "openpyxl". This machine may block downloads or be offline.
    echo Ask IT to install the Python package "openpyxl", then run this again.
    echo.
    pause
    exit /b 1
  )
)

rem --- debug mode: run with a console so any error is visible ---
if /i "%~1"=="debug" (
  echo Debug mode: the converter window should open. Close it to come back here.
  %PY% "%~dp0scripts\converter_gui.py"
  echo.
  echo The converter has closed. Any error it printed is shown above.
  pause
  exit /b 0
)

rem --- normal: open the window with no console, like the packaged tool ---
where pythonw >nul 2>&1
if not errorlevel 1 (
  start "" pythonw "%~dp0scripts\converter_gui.py"
  exit /b 0
)
pyw -3 -c "import sys" >nul 2>&1
if not errorlevel 1 (
  start "" pyw -3 "%~dp0scripts\converter_gui.py"
  exit /b 0
)
start "" %PY% "%~dp0scripts\converter_gui.py"
exit /b 0
