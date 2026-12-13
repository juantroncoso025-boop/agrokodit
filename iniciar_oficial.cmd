@echo off
cd /d "%~dp0"
".venv\Scripts\python.exe" manage.py check
if errorlevel 1 goto error
".venv\Scripts\python.exe" manage.py atlas_comprobar
if errorlevel 1 goto error
echo.
echo AgroKODIT oficial: http://127.0.0.1:8000/
echo Mantiene esta ventana abierta mientras usas AgroKODIT.
".venv\Scripts\python.exe" manage.py runserver 127.0.0.1:8000
exit /b %errorlevel%
:error
echo No se pudo iniciar AgroKODIT. Revisa el mensaje anterior.
pause
exit /b 1
