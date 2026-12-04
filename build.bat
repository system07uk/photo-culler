@echo off
chcp 65001 >nul
REM ============================================================
REM  Photo Culler - 단일 EXE 빌드 스크립트 (PyInstaller --onefile)
REM  사용법: 이 build.bat 파일을 더블클릭하면 됩니다.
REM
REM  ※ VENV_PY 경로는 제작자 PC 기준입니다. 자기 환경의 venv 경로로
REM     수정하거나, venv가 없으면 시스템 PATH의 python을 자동 사용합니다.
REM     필요 패키지: pip install -r requirements.txt pyinstaller markdown
REM ============================================================
setlocal
cd /d "%~dp0"

set "VENV_PY=C:\PY_venvs\RAW_JPG\venv\Scripts\python.exe"
set "APPNAME=PhotoCuller"
set "SCRIPT=photo_culler.py"
REM 빌드 작업 폴더는 OneDrive 밖 로컬 경로 사용 (동기화 잠금으로 인한 삭제 실패 방지)
set "WORKDIR=%LOCALAPPDATA%\Temp\PhotoCuller_build"

echo.
echo ====== Photo Culler EXE 빌드 시작 ======
echo.

REM --- 파이썬 선택: venv가 있으면 venv, 없으면 시스템 python ---
set "PY=%VENV_PY%"
if not exist "%PY%" (
    echo [정보] venv가 없어 시스템 python을 사용합니다.
    set "PY=python"
)
"%PY%" --version >nul 2>&1
if errorlevel 1 (
    echo [오류] Python을 찾을 수 없습니다.
    echo        Python을 설치하거나 VENV_PY 경로를 수정하세요.
    goto :END
)

REM --- PyInstaller 설치 확인 (없으면 설치) ---
"%PY%" -m PyInstaller --version >nul 2>&1
if errorlevel 1 (
    echo [정보] PyInstaller가 없어 설치합니다...
    "%PY%" -m pip install pyinstaller
    if errorlevel 1 (
        echo [오류] PyInstaller 설치에 실패했습니다.
        goto :END
    )
)

REM --- 예전 빌드 폴더가 프로젝트 안에 남아 있으면 정리 (실패해도 무시) ---
if exist "build" rd /s /q "build" 2>nul

REM --- 아이콘 옵션 (파일이 있을 때만 적용) ---
REM   icon.ico : exe 파일 자체 아이콘 (탐색기에서 보임)
REM   icon.png : 실행 중 창/작업표시줄 아이콘 (exe 안에 포함)
set "ICON_OPTS="
if exist "icon.ico" (
    set "ICON_OPTS=--icon=icon.ico"
) else (
    echo [경고] icon.ico 가 없어 exe 아이콘 없이 빌드합니다.
)
if exist "icon.png" (
    set "ICON_OPTS=%ICON_OPTS% --add-data icon.png;."
) else (
    echo [경고] icon.png 가 없어 창 아이콘 없이 빌드합니다.
)

REM --- 버전 정보 리소스 (백신/SmartScreen 오탐 완화) ---
set "VER_OPTS="
if exist "version_info.txt" (
    set "VER_OPTS=--version-file version_info.txt"
) else (
    echo [경고] version_info.txt 가 없어 버전 정보 없이 빌드합니다.
)

REM --- 사용자 메뉴얼 HTML 재생성 후 exe에 동봉 (도움말 버튼용) ---
set "HELP_OPTS="
if exist "make_manual.py" "%PY%" make_manual.py
if exist "사용자_메뉴얼.html" (
    set "HELP_OPTS=--add-data 사용자_메뉴얼.html;."
) else (
    echo [경고] 사용자_메뉴얼.html 이 없어 한국어 도움말 없이 빌드합니다.
)
REM   영문 메뉴얼 (화면 언어가 English 일 때 열림)
if exist "User_Manual.html" set "HELP_OPTS=%HELP_OPTS% --add-data User_Manual.html;."
if not exist "User_Manual.html" echo [경고] User_Manual.html 이 없어 영문 도움말 없이 빌드합니다.

REM --- 빌드 실행 ---
echo [정보] 빌드 중... (수 분 걸릴 수 있습니다)
echo.
"%PY%" -m PyInstaller ^
    --noconfirm ^
    --clean ^
    --onefile ^
    --noconsole ^
    --name "%APPNAME%" ^
    --workpath "%WORKDIR%" ^
    --collect-all pillow_heif ^
    --collect-all rawpy ^
    %ICON_OPTS% ^
    %VER_OPTS% ^
    %HELP_OPTS% ^
    "%SCRIPT%"

if errorlevel 1 (
    echo.
    echo [오류] 빌드에 실패했습니다. 위 로그를 확인하세요.
    goto :END
)

echo.
echo ====== 빌드 완료 ======
echo  결과 파일: %~dp0dist\%APPNAME%.exe
echo.

:END
echo.
pause
endlocal