@echo off
setlocal
cd /d "%~dp0"
rem Generacia - launcher. First start installs everything automatically
rem (libraries + desktop icon); the program checks this itself (app\installer.py).

call :findpy
if defined PYW goto run

echo.
echo  Python is not installed. Installing it now, please wait (a few minutes)...
echo.
where winget >nul 2>nul
if errorlevel 1 goto nopy
winget install -e --id Python.Python.3.12 --scope user --silent --accept-package-agreements --accept-source-agreements
call :findpy
if defined PYW goto run

:nopy
echo.
echo  Python could not be installed automatically.
echo  Install it from the page that opens now, then start start.bat again.
start "" "https://www.python.org/downloads/"
pause
exit /b 1

:run
start "" "%PYW%" "%~dp0app\app.py"
exit /b 0

rem ---- find pythonw.exe (the Microsoft Store "python" stub is skipped: it fails on -c)
:findpy
set "PYW="
set "PYC=import sys,os;print(os.path.join(os.path.dirname(sys.executable),'pythonw.exe'))"
for /f "usebackq delims=" %%P in (`py -3 -c "%PYC%" 2^>nul`) do set "PYW=%%P"
if defined PYW if exist "%PYW%" goto :eof
set "PYW="
for /f "usebackq delims=" %%P in (`python -c "%PYC%" 2^>nul`) do set "PYW=%%P"
if defined PYW if exist "%PYW%" goto :eof
set "PYW="
for /d %%D in ("%LOCALAPPDATA%\Programs\Python\Python3*") do if exist "%%D\pythonw.exe" set "PYW=%%D\pythonw.exe"
if defined PYW goto :eof
for /d %%D in ("%ProgramFiles%\Python3*") do if exist "%%D\pythonw.exe" set "PYW=%%D\pythonw.exe"
goto :eof
