@echo off
setlocal
set "runtime=%USERPROFILE%\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"
if not exist "%runtime%" set "runtime=python"
echo Perfil nicolas de Manus para este usuario de Windows.
echo La clave se guarda cifrada. La entrada permanece oculta.
echo Si completas este paso, se comprobara la cuenta sin generar videos.
"%runtime%" -B "%~dp0manus_api.py" setup --profile nicolas
if errorlevel 1 goto failure
"%runtime%" -B "%~dp0manus_api.py" verify --profile nicolas
if errorlevel 1 goto failure
echo Cuenta verificada. Ya podes cerrar esta ventana.
pause
exit /b 0
:failure
echo No se pudo completar la configuracion. Revisa el mensaje anterior.
pause
exit /b 1
