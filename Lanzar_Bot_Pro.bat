@echo off
title Bot AX Contable - UI Pro
:: Lanza la interfaz profesional (src/ui/pro) del bot de registro de diarios.
:: Convive con Lanzar_Bot.bat: la GUI clasica sigue intacta y disponible; este
:: lanzador solo cambia la capa visual, no la automatizacion.
cd /d "%~dp0"
if not exist "src\ui\pro\app.py" (
    echo ERROR: no se encontro src\ui\pro\app.py en %~dp0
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
set PYTHONPATH=%cd%
start "" "%PYW%" -m src.ui.pro
exit
