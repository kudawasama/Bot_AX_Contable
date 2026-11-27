@echo off
title Bot AX Contable - Lanzador
:: Lanza la GUI del bot (registro de diarios en Microsoft Dynamics AX).
::
:: Uso:
::   Lanzar_Bot.bat            -> GUI clasica (por defecto, la de uso diario)
::   Lanzar_Bot.bat pro        -> UI Pro (rediseno: sidebar, KPIs, grafico)
::   Lanzar_Bot.bat classic    -> fuerza la GUI clasica
::
:: La raiz del proyecto es la carpeta de este .bat, asi que funciona en cualquier
:: unidad (H:, C:, ...) sin depender de que Google Drive este montado.
cd /d "%~dp0"

:: --- Seleccion de interfaz (un solo lanzador para las dos) ----------------
set "MODO=%~1"
set "MODULO=src.ui.gui_classic"
if /i "%MODO%"=="pro" set "MODULO=src.ui.pro"
if /i "%MODO%"=="" set "MODULO=src.ui.gui_classic"
if /i "%MODO%"=="classic" set "MODULO=src.ui.gui_classic"
if /i not "%MODO%"=="" if /i not "%MODO%"=="pro" if /i not "%MODO%"=="classic" (
    echo AVISO: opcion "%MODO%" no reconocida. Uso: Lanzar_Bot.bat [pro^|classic]
    echo         Se abrira la GUI clasica.
)

if not exist "src\ui\gui_classic.py" (
    echo ERROR: no se encontro src\ui\gui_classic.py en %~dp0
    pause
    exit /b 1
)

:: Resolver pythonw.exe (sin consola visible): instalacion local primero, luego PATH
:: descartando el stub de WindowsApps, que abre la Microsoft Store en vez de Python.
set "PYW="
for %%v in (313 312 311) do (
    if not defined PYW if exist "%LOCALAPPDATA%\Programs\Python\Python%%v\pythonw.exe" set "PYW=%LOCALAPPDATA%\Programs\Python\Python%%v\pythonw.exe"
)
if not defined PYW for /f "delims=" %%i in ('where pythonw 2^>nul') do (
    if not defined PYW (
        echo %%i | findstr /i /c:"WindowsApps" >nul || set "PYW=%%i"
    )
)
if not defined PYW (
    echo ERROR: no se encontro pythonw.exe. Instala Python 3.11+ o agregalo al PATH.
    pause
    exit /b 1
)

:: --- Red de seguridad: si se pide la UI Pro y no puede importar, cae a la clasica
if /i "%MODULO%"=="src.ui.pro" (
    if not exist "src\ui\pro\app.py" (
        echo AVISO: no se encontro src\ui\pro. Se abrira la GUI clasica.
        set "MODULO=src.ui.gui_classic"
    ) else (
        start /wait "" "%PYW%" -c "import customtkinter" >nul 2>&1
        if errorlevel 1 (
            echo AVISO: falta customtkinter ^(pip install -r requirements.txt^).
            echo         Se abrira la GUI clasica.
            set "MODULO=src.ui.gui_classic"
        )
    )
)

set PYTHONPATH=%cd%
start "" "%PYW%" -m %MODULO%
exit
