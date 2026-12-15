@echo off
chcp 65001 >nul
title Build DD Controller
cd /d "%~dp0"

cls
echo NOTE : Initialisation du build...
echo [........................]   0%%

set "ICON_ARG="
if exist "data\logo.ico" (
    set "ICON_ARG=--icon=data\logo.ico"
) else if exist "data\icon.ico" (
    set "ICON_ARG=--icon=data\icon.ico"
) else if exist "data\logo.jpg" (
    set "ICON_ARG=--icon=data\logo.jpg"
) else if exist "data\logo.png" (
    set "ICON_ARG=--icon=data\logo.png"
)

set "DATA_ARG="
if exist "data" (
    set "DATA_ARG=--add-data data;data"
)

if exist "build" rmdir /s /q "build" >nul 2>&1
if exist "dist\DD Controller" rmdir /s /q "dist\DD Controller" >nul 2>&1
if exist "dist\Console DD Controller" rmdir /s /q "dist\Console DD Controller" >nul 2>&1

cls
echo NOTE : Compilation de DD Controller...
echo [######..................]  25%%

python -m PyInstaller --noconfirm --clean --onedir --windowed --name "DD Controller" --collect-all customtkinter --collect-all discord --collect-all pystray %ICON_ARG% %DATA_ARG% --add-data "bot_runner.py;." app.py
if errorlevel 1 (
    echo.
    echo NOTE : Echec de la compilation de DD Controller.
    echo [########################] 100%%
    pause
    exit /b 1
)

cls
echo NOTE : DD Controller compile...
echo [############............]  50%%

python -m PyInstaller --noconfirm --clean --onedir --console --name "Console DD Controller" --collect-all customtkinter --collect-all discord --collect-all pystray %ICON_ARG% %DATA_ARG% --add-data "bot_runner.py;." app.py
if errorlevel 1 (
    echo.
    echo NOTE : Echec de la compilation de Console DD Controller.
    echo [########################] 100%%
    pause
    exit /b 1
)

cls
echo NOTE : Finalisation des paquets...
echo [##################......]  75%%
timeout /t 1 /nobreak >nul

cls
echo NOTE : Build termine.
echo [########################] 100%%
start "" "%~dp0dist"
pause