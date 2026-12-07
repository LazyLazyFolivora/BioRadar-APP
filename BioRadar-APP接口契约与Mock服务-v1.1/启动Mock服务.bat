@echo off
chcp 65001 >nul
echo ====================================================
echo   BioRadar 药研雷达 Mobile APP — 本地 Mock Server
echo   地址: http://127.0.0.1:8787  (全接口 CORS 已放行)
echo ====================================================
echo.
python "%~dp0mock_server.py"
pause
