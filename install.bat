@echo off
chcp 65001 >nul
title Installation des dependances - DD Controller

echo ==================================================
echo   DD CONTROLLER - INSTALLATION DES DEPENDANCES
echo ==================================================
echo.

where python >nul 2>&1
if %errorlevel% neq 0 (
    echo [ERREUR] Python n'est pas installe ou n'est pas dans le PATH.
    echo Installe Python 3.10+ depuis https://www.python.org/downloads/
    pause
    exit /b 1
)

echo [1/2] Mise a jour de pip...
python -m pip install --upgrade pip
if %errorlevel% neq 0 (
    echo [ERREUR] Echec de la mise a jour de pip.
    pause
    exit /b 1
)

echo.
echo [2/2] Installation des paquets Python + ffmpeg embarque (imageio)...
python -m pip install --upgrade customtkinter pillow pystray "imageio[ffmpeg]"
if %errorlevel% neq 0 (
    echo [ERREUR] Echec de l'installation des dependances.
    pause
    exit /b 1
)

echo.
echo ==================================================
echo   INSTALLATION TERMINEE AVEC SUCCES !
echo   Tu peux maintenant lancer app.py ou Build.bat.
echo ==================================================
pause