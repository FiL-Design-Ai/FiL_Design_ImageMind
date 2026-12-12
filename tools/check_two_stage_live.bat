@echo off
setlocal
set "task_python=%COMFY_PYTHON%"
if not defined task_python set "task_python=%~dp0..\..\..\..\python_embeded\python.exe"
if not exist "%task_python%" (
  echo Set COMFY_PYTHON to the portable Python executable.
  exit /b 2
)
"%task_python%" "%~dp0check_two_stage_live.py" %*
exit /b %errorlevel%
