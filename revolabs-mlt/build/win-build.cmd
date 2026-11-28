@echo off
setlocal
rem Compila RevoLabs MLT para Windows: genera el .exe portable en dist\
rem Se puede abrir con doble clic: primero se cambia a la carpeta del proyecto.
cd /d "%~dp0.."

echo === RevoLabs MLT - compilar para Windows ===
echo.

where node >nul 2>nul
if errorlevel 1 (
  echo [ERROR] Node.js no esta instalado. Instala Node 20 LTS o mas nuevo desde https://nodejs.org
  pause
  exit /b 1
)

if not exist package.json (
  echo [ERROR] No se encontro package.json. Este archivo debe estar en la carpeta build del proyecto.
  pause
  exit /b 1
)

echo [1/3] Instalando dependencias...
call npm install
if errorlevel 1 goto :fail

echo.
echo [2/3] Compilando .exe portable...
call npm run dist:win
if errorlevel 1 goto :fail

echo.
echo [3/3] Listo. Archivo generado en dist\:
dir /b dist\*.exe
echo.
pause
exit /b 0

:fail
echo.
echo [ERROR] La compilacion fallo. Revisa los mensajes de arriba.
pause
exit /b 1
