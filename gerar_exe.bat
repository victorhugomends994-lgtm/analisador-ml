@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo Instalando dependencias e o PyInstaller...
python -m pip install -r requirements.txt pyinstaller
if errorlevel 1 goto erro
echo Gerando o executavel...
python -m PyInstaller --onefile --console --name AnalisadorML --collect-all anthropic ml_analyzer.py
if errorlevel 1 goto erro
copy /y dist\AnalisadorML.exe AnalisadorML.exe >nul
echo.
echo Pronto! O arquivo AnalisadorML.exe foi criado nesta pasta.
echo De duplo clique nele. As chaves ficam salvas em config.json ao lado do .exe.
pause
exit /b 0
:erro
echo.
echo Algo deu errado. Confira se o Python esta no PATH ("python --version").
pause
exit /b 1
