@echo off
chcp 65001 >nul
title Build Portable Package - multibooter

echo ========================================================
echo   正在打包绿色免安装版 multibooter (依赖归拢到 runtime\)
echo ========================================================

where python >nul 2>nul
if errorlevel 1 (
    echo [错误] 未检测到 Python 3.10+，请先安装 Python。
    pause
    exit /b 1
)

python -m pip install --upgrade pip "pyinstaller>=6.10"
if errorlevel 1 (
    echo [错误] 安装 PyInstaller 失败。
    pause
    exit /b 1
)

python -m PyInstaller --clean --noconfirm usb_multiboot_studio.spec
if errorlevel 1 (
    echo [错误] 打包失败。
    pause
    exit /b 1
)

echo.
echo [完成] 已生成整洁的绿色免安装目录：dist\multibooter\
echo        顶层仅包含 multibooter.exe 与 runtime\ 依赖目录！
pause
