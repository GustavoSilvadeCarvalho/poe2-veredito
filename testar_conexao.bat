@echo off
cd /d "%~dp0"
echo Copie um item no jogo (Ctrl+C) antes de rodar isto.
py -m veredito.cli 2>nul || python -m veredito.cli
pause
