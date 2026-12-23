@echo off
setlocal
..\tiger2_mod\.venv\Scripts\python.exe tools\gen_bfx_textures.py
if errorlevel 1 exit /b 1
..\tiger2_mod\.venv\Scripts\python.exe tools\build_battlefield_fx.py --pack-only
if errorlevel 1 exit /b 1
..\tiger2_mod\.venv\Scripts\python.exe tools\verify_battlefield_fx.py
if errorlevel 1 exit /b 1
echo [OK] Battlefield FX built, verified, and packaged!
