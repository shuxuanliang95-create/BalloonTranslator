@echo off
setlocal
cd /d "%~dp0"
chcp 65001 >nul
echo ========================================
echo JP Manga Translator v12.6 dependencies
echo ========================================
py -3.11 -m pip install -r requirements.txt
if errorlevel 1 (
  echo.
  echo 安装失败，请检查 Python 3.11 / pip。
  pause
  exit /b 1
)
echo.
echo 基础依赖安装完成。
py -3.11 -c "import torch; print('PyTorch', torch.__version__)"
if errorlevel 1 (
  echo PyTorch 不可用，LaMa 擦字将回退到 OpenCV。
  echo 请参照 INSTALL.md 第 4 节安装与你的电脑匹配的 PyTorch。
)
echo 首次使用仍需确保 PP-OCRv6_manga 和 Anime/Manga LaMa 模型已经准备好。
pause
