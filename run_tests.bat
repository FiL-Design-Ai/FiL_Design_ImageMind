@echo off
setlocal DisableDelayedExpansion
title FiL Design ImageMind - Test Suite

echo =======================================================
echo    FiL Design ImageMind - Backend Test Runner
echo =======================================================
echo.

cd /d "%~dp0"

for %%I in ("%~dp0..\..\..\python_embeded") do set "EMBEDDED_HOME=%%~fI"
set "TEST_PYTHON=python"
if exist "%~dp0.venv\Scripts\python.exe" set "TEST_PYTHON=%~dp0.venv\Scripts\python.exe"
if exist "%EMBEDDED_HOME%\python.exe" if exist "%EMBEDDED_HOME%\imagemind-test-tools\pytest\__main__.py" (
    set "TEST_PYTHON=%EMBEDDED_HOME%\python.exe"
)
if exist "%~dp0.test-python.local" set /p "TEST_PYTHON=" < "%~dp0.test-python.local"

:: The system interpreter may need portable ComfyUI dependencies.
set "EMBEDDED_PACKAGES=%EMBEDDED_HOME%\Lib\site-packages"
if /i "%TEST_PYTHON%"=="python" (
    if exist "%EMBEDDED_PACKAGES%" (
        set "PYTHONPATH=%EMBEDDED_PACKAGES%;%PYTHONPATH%"
    )
) else if not exist "%TEST_PYTHON%" (
    echo [FAILED] Python executable not found: "%TEST_PYTHON%"
    pause
    exit /b 2
)
echo [*] Python: "%TEST_PYTHON%"

:: If arguments passed, run with them, otherwise run all tests
if "%~1"=="" (
    echo [*] Running full test suite...
    echo.
    "%TEST_PYTHON%" -B "%~dp0scripts\run_backend_tests.py" tests/ -v --tb=short
) else (
    echo [*] Running custom test query: %*
    echo.
    "%TEST_PYTHON%" -B "%~dp0scripts\run_backend_tests.py" %*
)

set TEST_EXIT_CODE=%ERRORLEVEL%
echo.
echo =======================================================
if %TEST_EXIT_CODE% EQU 0 (
    echo [SUCCESS] All tests passed cleanly!
) else (
    echo [FAILED] Tests failed with exit code: %TEST_EXIT_CODE%
)
echo =======================================================
echo.

pause
exit /b %TEST_EXIT_CODE%
