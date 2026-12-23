@echo off
rem Gera o executavel e o instalador no seu PC (alternativa ao GitHub Actions).
rem Precisa: Python 3.12 e Inno Setup 6 (winget install JRSoftware.InnoSetup).
cd /d "%~dp0"
py -m pip install --upgrade pyinstaller || goto :erro
for /f %%v in ('py installer\make_version_info.py') do set VER=%%v
pushd installer
py -m PyInstaller --noconfirm --distpath ..\dist --workpath ..\build veredito.spec || goto :erro
popd
"%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" /DAppVersion=%VER% installer\setup.iss || goto :erro
echo.
echo Pronto: dist\PoE2-Veredito-%VER%-Setup.exe
pause
exit /b
:erro
echo Falhou. Veja a mensagem acima.
pause
