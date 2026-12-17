@echo off
setlocal
chcp 65001 >nul
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8
cd /d "%~dp0"
title Studio 808 Bot

rem --- Cerco Python sul PC (serve la versione 3.10 o piu' recente) ---
set "PY="
for %%V in (3.13 3.12 3.14 3.11 3.10 3.15) do (
  if not defined PY (
    py -%%V -c "import sys" >nul 2>nul && set "PY=py -%%V"
  )
)
if not defined PY (
  py -3 -c "import sys" >nul 2>nul && set "PY=py -3"
)
if not defined PY (
  python -c "import sys" >nul 2>nul && set "PY=python"
)
if not defined PY goto :senza_python

rem --- Prima volta: preparo una cartella .venv con tutto il necessario ---
if not exist ".venv\Scripts\python.exe" (
  echo.
  echo  Preparo il bot per la prima volta: ci vuole circa un minuto...
  %PY% -m venv .venv
  if errorlevel 1 goto :errore
)

echo.
echo  Controllo i componenti del bot...
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q -r requirements.txt
if errorlevel 1 goto :errore

echo.
".venv\Scripts\python.exe" bot.py
echo.
echo  Il bot si e' fermato. Se non l'hai fermato tu, copia il testo qui sopra e mandamelo.
pause
exit /b 0

:senza_python
echo.
echo  Python non e' installato su questo PC (serve una volta sola).
echo.
echo   1. Vai su https://www.python.org/downloads/ e premi il pulsante Download.
echo   2. Apri il file scaricato e SPUNTA la casella "Add python.exe to PATH".
echo   3. Premi "Install Now" e aspetta la fine.
echo   4. Poi fai di nuovo doppio clic su avvia.bat.
echo.
pause
exit /b 1

:errore
echo.
echo  Qualcosa e' andato storto durante la preparazione del bot.
echo  Copia il testo qui sopra e mandamelo: lo sistemiamo.
echo  (Se hai spostato la cartella, cancella la cartella .venv e riprova.)
echo.
pause
exit /b 1
