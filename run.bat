@echo off
cd /d D:\Karan\blood_bank_project\blood_bank_complete\blood_bank_complete
echo Starting Rakta Setu Blood Bank System...
echo.
echo Default Credentials:
echo   Admin   : admin / admin123
echo   Doctor  : doctor / doctor123
echo   Staff   : staff / staff123
echo.
timeout /t 2 /nobreak >nul
start http://localhost:5000
C:\Users\SS\AppData\Local\Programs\Python\Python311\python.exe app.py
pause
