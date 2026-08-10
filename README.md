# Photo Culler

디지털 카메라 · 스마트폰 사진을 빠르게 정리하는 Windows 데스크톱 도구입니다.

> RAW+JPG 동시 촬영 후 남는 JPG 정리, 촬영일별 폴더 분류, 버릴 사진 일괄 삭제 — 사진 정리의 반복 작업 세 가지를 한 창에서 처리합니다.

## 스크린샷

<!-- docs/screenshots/ 폴더에 스크린샷을 넣고 아래 주석을 해제하세요 -->
<!-- ![중복 컬링](docs/screenshots/cull.png) -->
<!-- ![촬영일 정리](docs/screenshots/date.png) -->

## 주요 기능

### 🗂 중복 컬링 (RAW + JPG)
같은 이름의 RAW 짝이 있는 JPG/HEIC를 찾아 썸네일로 확인한 뒤 휴지통으로 보냅니다. **RAW 파일은 절대 삭제 대상이 되지 않습니다.**

### 📁 폴더 통째 삭제
버릴 사진을 특정 이름의 폴더(기본 `D`, 변경 가능)에 모아두고, 그런 폴더들을 내부 미리보기·용량 확인 후 한 번에 휴지통으로 보냅니다.

### 🗓 촬영일 정리
EXIF 촬영일(동영상은 컨테이너 생성 시각) 기준으로 날짜 폴더에 자동 분류합니다.

- 폴더 형식 선택: `YY_MMDD` / `YYYY-MM-DD` / `YYYY/MM` / `YYYY/MM/DD`
- **실행 취소** — 잘못 이동해도 버튼 한 번으로 원위치
- 같은 이름 충돌 시 덮어쓰기 / 이름 바꿔 이동 / 건너뛰기 선택
- 촬영일이 없는 파일은 별도 표시 (수정일 기준임을 알려줌)

### 안전 장치
- 모든 삭제는 **휴지통**으로 — 영구 삭제 없음
- 이동·삭제·스캔 모두 백그라운드 실행 + 진행률 바 + **취소 가능**
- OneDrive 등 온라인 전용(클라우드) 파일 감지
- 오류 자동 로깅 (`%APPDATA%\PhotoCuller\error.log`)

### 지원 형식
- **RAW**: Canon(CR2/CR3), Nikon(NEF), Sony(ARW), Fujifilm(RAF), DNG 등 25종+
- **이미지**: JPG, HEIC/HEIF, PNG, TIFF, WEBP 등
- **동영상**: MP4, MOV, AVCHD(MTS), AVI 등

## 설치 및 실행

### 실행 파일 (권장)

[Releases](../../releases)에서 `PhotoCuller.exe`를 내려받아 실행합니다. 별도 설치가 필요 없습니다.

> 처음 실행 시 Windows SmartScreen 경고가 뜨면 **[추가 정보] → [실행]** 을 누르세요. 서명 인증서가 없는 개인 개발 프로그램에 나타나는 일반적인 안내입니다.

### 소스로 실행

```bash
pip install PySide6 rawpy pillow pillow-heif send2trash exifread imageio-ffmpeg
python photo_culler.py
```

### 직접 빌드

```bash
pip install pyinstaller markdown
build.bat
```

`dist\PhotoCuller.exe` 가 생성됩니다.

## 사용법

프로그램 우측 상단 **[? 도움말]** 버튼을 누르면 상세 메뉴얼이 열립니다. ([사용자_메뉴얼.md](사용자_메뉴얼.md)와 동일 내용)

## 버그 신고 · 제안

[Issues](../../issues)에 남겨 주세요. 오류 발생 시 `%APPDATA%\PhotoCuller\error.log` 파일을 첨부하면 해결이 빨라집니다.

## 라이선스

[MIT License](LICENSE)

### 사용한 오픈소스

| 라이브러리 | 라이선스 |
|-----------|---------|
| Qt / PySide6 | LGPLv3 |
| Pillow | MIT-CMU |
| rawpy / LibRaw | MIT / LGPL-2.1·CDDL-1.0 |
| pillow-heif / libheif | BSD-3 / LGPLv3 |
| send2trash | BSD-2 |
| ExifRead | BSD-3 |
| imageio-ffmpeg / FFmpeg | BSD-2 / LGPL-2.1+ |
