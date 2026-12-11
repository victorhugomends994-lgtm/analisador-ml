@echo off
chcp 65001 >nul
cd /d "%~dp0"
python -c "import requests, anthropic" >nul 2>&1
if errorlevel 1 (
  echo Instalando dependencias, aguarde...
  python -m pip install -r requirements.txt
)
python ml_analyzer.py %*
