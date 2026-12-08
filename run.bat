@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo [1/3] Criando ambiente virtual...
    py -3 -m venv .venv
    if errorlevel 1 (
        echo ERRO: Python 3 nao encontrado. Instale em https://www.python.org/downloads/
        pause
        exit /b 1
    )
)

echo [2/3] Verificando dependencias...
".venv\Scripts\python.exe" -m pip install -q -r requirements.txt
if errorlevel 1 (
    echo ERRO ao instalar dependencias.
    pause
    exit /b 1
)

if not exist ".venv\.chromium_ok" (
    echo [3/3] Baixando Chromium do Playwright - so na primeira vez...
    ".venv\Scripts\python.exe" -m playwright install chromium
    if errorlevel 1 (
        echo ERRO ao instalar o Chromium.
        pause
        exit /b 1
    )
    echo ok> ".venv\.chromium_ok"
)

".venv\Scripts\python.exe" visual-tester.py %*
if errorlevel 1 pause
endlocal
