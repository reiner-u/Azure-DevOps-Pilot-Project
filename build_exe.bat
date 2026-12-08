@echo off
rem Builds the ADO Migration Tool: ADO_Migration_Tool.exe in this folder (one file, no Python needed to run it).
rem Needs Python 3 and internet access once (pip installs PyInstaller and openpyxl into a temporary _build folder, which is deleted at the end).
rem Run this again after ANY change under scripts\ (converter\, converter_ui\, converter_gui.py), and bump TOOL_VERSION in scripts\converter\settings.py first.
rem The zip (exe plus ADO_Migration_Tool_README.txt if present) goes in releases\ and is named from TOOL_VERSION. Hand the zip out through a work channel, never GitHub.
rem The tests (tests\) run first; a failing test stops the build.
rem   build_exe.bat            builds the usual one-file exe and its zip.
rem   build_exe.bat onedir     builds a FOLDER version instead, zipped as ..._v<version>_folder.zip, and leaves
rem                            the one-file exe and zip in place. A folder build does not unpack itself into
rem                            %TEMP% at launch, which is one of the things antivirus heuristics react to; use it
rem                            when a machine quarantines the one-file exe.
rem scripts\local_config.json (Area Path) and scripts\LabelInfo.xml (sensitivity label) are bundled into the exe when they exist; they are not kept in the code repository.
cd /d "%~dp0"
set ADD=
if exist "%~dp0scripts\LabelInfo.xml" set ADD=%ADD% --add-data "%~dp0scripts\LabelInfo.xml;."
if exist "%~dp0scripts\local_config.json" set ADD=%ADD% --add-data "%~dp0scripts\local_config.json;."
set V=
for /f "tokens=2 delims==" %%a in ('findstr /b /c:"TOOL_VERSION" "%~dp0scripts\converter\settings.py"') do set V=%%a
set V=%V: =%
set V=%V:"=%
if "%V%"=="" echo COULD NOT READ TOOL_VERSION from scripts\converter\settings.py & goto :fail
set ONEDIR=
if /i "%1"=="onedir" set ONEDIR=1
if /i "%2"=="onedir" set ONEDIR=1
if exist _build rd /s /q _build
python -m venv _build\venv || goto :fail
_build\venv\Scripts\python -m pip install --quiet --disable-pip-version-check pyinstaller openpyxl || goto :fail
set PYTHONDONTWRITEBYTECODE=1
_build\venv\Scripts\python -m unittest discover -s tests || goto :fail
_build\venv\Scripts\python "%~dp0scripts\build_version_file.py" %V% _build\version_info.txt || goto :fail
set COMMON=--noconfirm --clean --windowed --name ADO_Migration_Tool --workpath _build\work --specpath _build --version-file "%~dp0_build\version_info.txt" --paths "%~dp0scripts" %ADD% --exclude-module numpy --exclude-module pandas --exclude-module matplotlib --exclude-module PIL
if defined ONEDIR goto :onedir
_build\venv\Scripts\python -m PyInstaller %COMMON% --onefile --distpath "%~dp0." "%~dp0scripts\converter_gui.py" || goto :fail
goto :packed
:onedir
_build\venv\Scripts\python -m PyInstaller %COMMON% --onedir --distpath _build\dist "%~dp0scripts\converter_gui.py" || goto :fail
if exist "%~dp0ADO_Migration_Tool_README.txt" copy /y "%~dp0ADO_Migration_Tool_README.txt" _build\dist\ADO_Migration_Tool\ >nul
if not exist releases md releases
powershell -NoProfile -Command "$ErrorActionPreference='Stop'; try { Add-Type -A System.IO.Compression.FileSystem; $z='releases\ADO_Migration_Tool_v%V%_folder.zip'; if (Test-Path $z) { Remove-Item $z }; [IO.Compression.ZipFile]::CreateFromDirectory((Resolve-Path '_build\dist'), (Join-Path (Get-Location) $z)); exit 0 } catch { Write-Output $_.Exception.Message; exit 1 }" || goto :fail
if not exist "releases\ADO_Migration_Tool_v%V%_folder.zip" echo ZIP WAS NOT WRITTEN & goto :fail
rd /s /q _build
echo.
echo Built the FOLDER version: releases\ADO_Migration_Tool_v%V%_folder.zip (the one-file exe is unchanged).
echo Extract the whole folder and run ADO_Migration_Tool.exe from inside it.
if not "%1"=="nopause" if not "%2"=="nopause" pause
goto :eof
:packed
rd /s /q _build
if not exist releases md releases
set ZIPFILES=ADO_Migration_Tool.exe
if exist "%~dp0ADO_Migration_Tool_README.txt" set ZIPFILES=ADO_Migration_Tool.exe,ADO_Migration_Tool_README.txt
powershell -NoProfile -Command "$ErrorActionPreference='Stop'; try { Compress-Archive -Force -Path %ZIPFILES% -DestinationPath releases\ADO_Migration_Tool_v%V%.zip; exit 0 } catch { Write-Output $_.Exception.Message; exit 1 }" || goto :fail
echo.
echo Built ADO_Migration_Tool.exe (version %V%) and releases\ADO_Migration_Tool_v%V%.zip
if not "%1"=="nopause" pause
goto :eof
:fail
echo BUILD FAILED
if not "%1"=="nopause" pause
