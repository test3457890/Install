@echo off
setlocal
cd /d "%~dp0"
where py.exe >nul 2>nul
if errorlevel 1 goto python
py -3 installer.py %*
goto done
:python
python installer.py %*
:done
if errorlevel 1 (
  echo The source launcher needs Python 3.10 or newer with Tk. See README.md.
  pause
)
