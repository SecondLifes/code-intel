@echo off
setlocal

set "SCRIPT_DIR=%~dp0"
set "PS1=%SCRIPT_DIR%install.ps1"

if not exist "%PS1%" (
  echo install.ps1 bulunamadi:
  echo %PS1%
  exit /b 1
)

rem Cift tiklamada pencere kapanmasin diye sonda pause var; pause %errorlevel%'i
rem sifirladigi icin kurulumun cikis kodu once RC'ye alinir.
set "PSEXE=powershell"
where pwsh >nul 2>nul
if %errorlevel%==0 set "PSEXE=pwsh"

%PSEXE% -NoProfile -ExecutionPolicy Bypass -File "%PS1%" %*
set "RC=%errorlevel%"
pause
exit /b %RC%
