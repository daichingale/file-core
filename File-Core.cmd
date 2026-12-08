@echo off
where py >nul 2>nul
if not errorlevel 1 (
    py -3 "%~dp0file_core.py"
) else (
    python "%~dp0file_core.py"
)
if errorlevel 1 pause
