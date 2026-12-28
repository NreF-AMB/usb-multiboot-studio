@echo off
chcp 65001 >nul
title USB MultiBoot Studio - Desktop GUI

echo ==================================================
echo   USB MultiBoot Studio (桌面图形界面启动器)
echo ==================================================

where python >nul 2>nul
if errorlevel 1 (
    echo [错误] 未检测到 Python 3，请先从 https://www.python.org/downloads/ 安装 Python 3.10+。
    pause
    exit /b 1
)

net session >nul 2>&1
if errorlevel 1 (
    echo [提示] 当前不是管理员权限。
    echo        浏览/下载/演练模式可直接使用；真实写入 U 盘时建议右键“以管理员身份运行”。
    echo.
)

python "%~dp0main.py" %*
if errorlevel 1 pause
