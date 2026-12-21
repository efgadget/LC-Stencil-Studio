@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    py -3.11 -m venv .venv
    if errorlevel 1 goto failed
)
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto failed
echo Installazione completata. Avvia il programma con run.bat.
pause
exit /b 0
:failed
echo Installazione non riuscita. Controlla Python 3.11 e la connessione.
pause
exit /b 1
