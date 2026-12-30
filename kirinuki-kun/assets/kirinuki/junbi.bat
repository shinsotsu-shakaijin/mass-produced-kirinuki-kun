rem Called from start.bat. Prepares uv (fixed version) inside this folder.
cd /d "%~dp0"
if exist "requirements.txt" goto ready
echo Please extract the zip file first, then run again.
exit /b 1
:ready
set "UV_VER=0.14.0"
set "RT=%~dp0_runtime"
set "UV_CACHE_DIR=%RT%\cache"
set "UV_PYTHON_INSTALL_DIR=%RT%\python"
set "UV_UNMANAGED_INSTALL=%RT%\uv"
set "HF_HOME=%RT%\hf"
set "HF_HUB_DISABLE_SYMLINKS_WARNING=1"
set "HF_HUB_DISABLE_TELEMETRY=1"
set "PYTHONUTF8=1"
set "TEMP=%RT%\tmp"
set "TMP=%RT%\tmp"
if not exist "%RT%\tmp" mkdir "%RT%\tmp"
set "OLD="
if exist "%RT%\place.txt" set /p OLD=<"%RT%\place.txt"
if "%OLD%"=="%RT%" goto placed
if exist "%RT%\cache" rmdir /s /q "%RT%\cache"
if exist "%RT%\python" rmdir /s /q "%RT%\python"
for /d %%D in ("%RT%\*") do if exist "%%D\ok.txt" rmdir /s /q "%%D"
>"%RT%\place.txt" echo %RT%
:placed
if exist "%RT%\uv\uv.exe" exit /b 0
echo Setting up. This happens only once.
powershell -NoProfile -ExecutionPolicy Bypass -Command "irm https://github.com/astral-sh/uv/releases/download/%UV_VER%/uv-installer.ps1 | iex"
if exist "%RT%\uv\uv.exe" exit /b 0
echo Setup failed. Check the internet connection and run again.
exit /b 1
