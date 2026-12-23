@echo off
cd /d "%~dp0"
where pyw >nul 2>nul && (start "" pyw veredito.pyw & exit /b)
where pythonw >nul 2>nul && (start "" pythonw veredito.pyw & exit /b)
echo Python nao encontrado. Instale com:  winget install Python.Python.3.12
pause
