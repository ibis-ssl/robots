@echo off
cd /d "%~dp0"
start "" /min uv run --locked pythonw.exe src\pc\viewer.py --wifi --latest
