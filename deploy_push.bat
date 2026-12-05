@echo off
chcp 65001 >nul
cd /d "%~dp0"

echo ==================================================
echo   GitHub Push va Deploy (Dekanga_murojaat_bot)
echo ==================================================
echo.

echo [1/4] Python kodini tekshirish...
python -m compileall -q main.py app
if errorlevel 1 (
    echo [XATO] Kodda sintaksis xatosi bor! Push bekor qilindi.
    pause
    exit /b 1
)
echo [OK] Kod toza.
echo.

echo [2/4] O'zgarishlarni tayyorlash (git add -A)...
git add -A

git diff --cached --quiet
if errorlevel 1 (
    set /p COMMIT_MSG="Commit xabarini kiriting (bo'sh qoldirsangiz avtomatik yoziladi): "
    if "%COMMIT_MSG%"=="" set COMMIT_MSG=chore: yangilanish va deploy
    git commit -m "%COMMIT_MSG%"
) else (
    echo O'zgarish topilmadi — majburiy qayta deploy uchun bo'sh commit yaratilsinmi?
    choice /C YN /M "Davom etish (Y=Ha, N=Yo'q)"
    if errorlevel 2 (
        echo Bekor qilindi.
        pause
        exit /b 0
    )
    git commit --allow-empty -m "chore: Railway qayta deploy"
)

echo.
echo [3/4] GitHub (origin/main) ga yuborilmoqda...
git push origin main
if errorlevel 1 (
    echo.
    echo [XATO] git push bajarilmadi! Internetni tekshiring.
    pause
    exit /b 1
)

echo.
echo [4/4] Muvaffaqiyatli! GitHub Actions va Railway deploy jarayoni boshlandi.
echo GitHub Actions: https://github.com/Sarbarbek/Dekanga_murojaat_bot/actions
echo.
pause
