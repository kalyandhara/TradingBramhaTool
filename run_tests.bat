@echo off
setlocal
title Trading Bramha - test suite
cd /d "%~dp0"

REM ── B-83 / x0b ──────────────────────────────────────────────────────────────
REM
REM There is now ONE interpreter for this repo: the pythoncore install that
REM every scheduled .bat, start_desk.bat, start.bat, .claude\launch.json and the
REM `py` launcher all point at (x0b). Before that, the desk and the jobs ran on
REM two different Python 3.14 installs with different yfinance versions — the
REM same symbol could fetch and score differently live vs nightly.
REM
REM Usage:
REM   run_tests.bat                     the whole suite
REM   run_tests.bat tools\test_pcr*.py  anything after the name goes to pytest
REM   run_tests.bat --batch             accepted for compat; same interpreter
REM                                     now, so it just runs the suite again
REM
REM The lock file tools\requirements.lock.txt is `pip freeze` of THIS
REM interpreter — regenerate it after any deliberate dependency change:
REM   "%PY%" -m pip freeze > tools\requirements.lock.txt

REM PY_TEST must stay a LITERAL path — test_test_runner.py parses this file and
REM asserts it agrees with .claude\launch.json and the pre-commit hook.
set "PY=C:\Users\Owner\AppData\Local\Python\pythoncore-3.14-64\python.exe"
set "PY_TEST=C:\Users\Owner\AppData\Local\Python\pythoncore-3.14-64\python.exe"
set "PY_BATCH=%PY%"
set "PYTHONIOENCODING=utf-8"

REM Strip --batch out of the arguments; everything else is pytest's.
REM
REM A shift loop with `call set`, NOT a `for` over %* with delayed expansion: the
REM latter is the idiom everyone reaches for and it silently passed the literal
REM text "!ARGS!" through to pytest here. Verified by running it.
set "WANT_BATCH="
set "ARGS="
:parse_args
if "%~1"=="" goto args_done
if /i "%~1"=="--batch" (
    set "WANT_BATCH=1"
) else (
    call set "ARGS=%%ARGS%% %~1"
)
shift
goto parse_args
:args_done

if not exist "%PY_TEST%" (
    echo [!] The repo interpreter was not found:
    echo     %PY_TEST%
    echo     If Python moved, update this file, start_desk.bat, start.bat,
    echo     .claude\launch.json and every tools\*.bat together.
    exit /b 9
)

"%PY_TEST%" -c "import pytest" 2>nul
if errorlevel 1 (
    echo [!] pytest is not installed in the repo interpreter.
    echo     Install it with:
    echo         "%PY_TEST%" -m pip install -r tools\requirements_dev.txt
    exit /b 9
)

echo === suite: %PY_TEST%
"%PY_TEST%" -m pytest%ARGS%
set "RC=%ERRORLEVEL%"

if defined WANT_BATCH call :batch_report

echo.
if "%RC%"=="0" (echo PASS) else (echo FAIL ^(exit %RC%^))
exit /b %RC%


:batch_report
echo.
echo === --batch: single interpreter since x0b, running the same suite again
echo     %PY_BATCH%
"%PY_BATCH%" -m pytest%ARGS%
goto :eof
