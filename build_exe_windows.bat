@echo off
chcp 65001 >nul
title Build Portable EXE - USB MultiBoot Studio

echo ========================================================
echo   正在打包免安装单文件版 USB-MultiBoot-Studio.exe
echo ========================================================

where python >nul 2>nul
if errorlevel 1 (
    echo [错误] 未检测到 Python 3.10+，请先安装 Python。
    pause
    exit /b 1
)

python -m pip install --upgrade pip pyinstaller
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
echo [完成] 免安装单文件版已生成：dist\USB-MultiBoot-Studio.exe
echo        直接复制到任意文件夹即可双击运行，无需安装！
pause
