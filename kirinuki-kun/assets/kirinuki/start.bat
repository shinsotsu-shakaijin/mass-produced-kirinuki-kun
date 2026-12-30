@echo off
setlocal
title kirinuki kaiseki
call "%~dp0junbi.bat"
if errorlevel 1 goto end
"%RT%\uv\uv.exe" run --no-project --no-config --managed-python --python 3.12 --with-requirements requirements.txt kaiseki.py
:end
echo.
pause
