@echo off
setlocal
cd /d "%~dp0"

echo === Initialisation Systeme de Videosurveillance (6GEI311) ===

set PYTHON_CMD=python
where python >nul 2>nul
if errorlevel 1 (
    where py >nul 2>nul
    if errorlevel 1 (
        echo [ERREUR] Python 3 n'est pas installe ou absent du PATH.
        exit /b 1
    )
    set PYTHON_CMD=py -3
)

%PYTHON_CMD% --version

if not exist venv (
    echo Creation de l'environnement virtuel venv...
    %PYTHON_CMD% -m venv venv
    if errorlevel 1 (
        echo [ERREUR] Impossible de creer le dossier venv.
        exit /b 1
    )
)

echo Mise a jour de pip et installation des dependances...
venv\Scripts\python.exe -m pip install --upgrade pip
if errorlevel 1 exit /b 1

venv\Scripts\python.exe -m pip install -r requirements.txt
if errorlevel 1 exit /b 1

if not exist .env (
    if exist .env.example (
        copy .env.example .env >nul
        echo Fichier .env cree depuis .env.example.
    )
)

echo Verification des imports...
venv\Scripts\python.exe -c "import numpy, numba, PIL, requests, twilio, dotenv, tkinter, pytest; print('Modules OK')"
if errorlevel 1 exit /b 1

echo.
echo Installation terminee.
echo Pour lancer les tests : venv\Scripts\python.exe -m pytest -v

if /i "%~1"=="--no-run" (
    echo Mode --no-run actif : l'application n'est pas lancee.
    exit /b 0
)

echo Lancement de l'application...
venv\Scripts\python.exe main.py
exit /b %errorlevel%
