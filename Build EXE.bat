@echo off
rem Builds MasterDuelDeckTool.exe into this folder. Needs Python 3 (py launcher).
cd /d "%~dp0"
py -3 -m pip install --upgrade pyinstaller || goto :fail
py -3 -m PyInstaller --noconfirm --clean --onefile --name MasterDuelDeckTool ^
  --distpath . --workpath build --specpath build ^
  --paths app --paths reader --hidden-import md_reader ^
  --icon "%~dp0app\icon.ico" --add-data "%~dp0app\index.html;." app\app.py || goto :fail
echo.
echo Done: MasterDuelDeckTool.exe
pause
exit /b 0
:fail
echo Build failed.
pause
exit /b 1
