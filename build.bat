@echo off
chcp 65001 >nul
cd /d "%~dp0"

if exist ".venv\Scripts\python.exe" (
    set "PY=.venv\Scripts\python.exe"
) else (
    set "PY=python"
)

if not exist "data\movies.db" (
    echo [!] Не найден data\movies.db.
    echo     Сначала соберите базу данных скриптами из папки scripts,
    echo     иначе .exe соберётся без каталога фильмов.
    echo.
)

"%PY%" -m PyInstaller --noconfirm --clean movie_top500.spec
if errorlevel 1 (
    echo.
    echo Ошибка сборки.
    pause
    exit /b 1
)

echo.
echo Готово: dist\MovieTop500.exe
pause
