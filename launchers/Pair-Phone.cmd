@echo off
chcp 65001 >nul
title 研写 YanWrite 手机连接
setlocal
if not exist "%~dp0app\runtime\python\python.exe" (
  echo 请先将整个压缩包完整解压到电脑文件夹，再双击本文件。
  pause
  exit /b 1
)
pushd "%~dp0app" || exit /b 1
"runtime\python\python.exe" -B -X utf8 offline_entry.py phone %*
set "YANWRITE_EXIT=%ERRORLEVEL%"
popd
if not "%YANWRITE_EXIT%"=="0" pause
exit /b %YANWRITE_EXIT%
