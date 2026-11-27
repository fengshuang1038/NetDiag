@echo off
chcp 65001 >nul
cd /d "%~dp0"
title NetDiag 网络诊断工具
echo.
echo ============================================
echo   NetDiag 网络诊断工具（原生桌面版）
echo ============================================
echo.
echo 正在启动应用窗口，请稍候...
pythonw native_app.py
