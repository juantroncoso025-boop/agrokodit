@echo off
cd /d "%~dp0"
".venv\Scripts\python.exe" manage.py migrate --noinput --settings=config.settings_demo
if errorlevel 1 goto error
".venv\Scripts\python.exe" manage.py cuentas_prueba crear --settings=config.settings_demo
if errorlevel 1 goto error
echo.
echo AgroKODIT de pruebas: http://127.0.0.1:8001/
echo Esta ventana debe permanecer abierta mientras uses las cuentas de prueba.
".venv\Scripts\python.exe" manage.py runserver 127.0.0.1:8001 --settings=config.settings_demo
exit /b %errorlevel%
:error
echo No se pudo preparar el entorno. Revisa el mensaje anterior; no se sobrescribieron cuentas existentes.
pause
exit /b 1
