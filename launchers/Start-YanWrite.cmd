@echo off
chcp 65001 >nul
title 研写 YanWrite
setlocal
if not exist "%~dp0app\runtime\python\python.exe" (
  echo 请先将整个压缩包完整解压到电脑文件夹，再双击本文件。
  pause
  exit /b 1
)
pushd "%~dp0app" || exit /b 1
"runtime\python\python.exe" -B -X utf8 setup_resources.py
set "YANWRITE_EXIT=%ERRORLEVEL%"
if not "%YANWRITE_EXIT%"=="0" goto finish
set "YANWRITE_BACKEND=auto"
"runtime\python\python.exe" -B -X utf8 offline_entry.py workbench --open-browser --reuse-existing %*
set "YANWRITE_EXIT=%ERRORLEVEL%"
:finish
popd
if not "%YANWRITE_EXIT%"=="0" pause
exit /b %YANWRITE_EXIT%
