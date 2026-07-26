@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"

echo Spustam cistu instalaciu receptara...
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0install.ps1"
set "EXIT_CODE=%ERRORLEVEL%"

echo.
if not "%EXIT_CODE%"=="0" (
  echo Instalacia skoncila s chybou.
  echo Podrobnosti su v subore install-log.txt.
) else (
  echo Instalacia je dokoncena.
)

echo.
pause
exit /b %EXIT_CODE%
