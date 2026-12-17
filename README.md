# Photo Culler

**English** · [한국어](#한국어)

A Windows desktop tool for tidying up photos from digital cameras and phones. It handles three chores that come back after every shoot, in one window: removing the JPGs left over from RAW+JPG shooting, sorting files into folders by capture date, and deleting folders of rejects in one go.

![Duplicate culling tab](docs/screenshots/cull-en.png)

## What it does

- **Duplicate culling (RAW + JPG).** Finds JPG/HEIC files that have a RAW file of the same name next to them, shows them as thumbnails, and sends the ones you tick to the Recycle Bin. **RAW files are never offered for deletion.**
- **Delete whole folders.** Collect your rejects in folders with a fixed name (`D` by default, changeable). The program finds every such folder, shows what is inside and how much space it takes, and sends the folders you tick to the Recycle Bin.
- **Sort by capture date.** Moves photos and videos into date folders, using the EXIF capture date (for videos, the creation time stored in the file).
  - Folder name formats: `YY_MMDD`, `YYYY-MM-DD`, `YYYY/MM`, `YYYY/MM/DD`
  - RAW, JPG and edit files (`.xmp` and so on) of one photo move together
  - **Undo**: one button puts the last move back; press it again for earlier ones
  - If a file of the same name already exists: overwrite, rename, or skip
  - Files without a capture date are marked, and the modified date is used instead

| Delete whole folders | Sort by capture date |
|---|---|
| ![Folder delete tab](docs/screenshots/folders-en.png) | ![Capture date tab](docs/screenshots/date-en.png) |

The screenshots use made-up sample images.

### Safety

- Deletion goes to the **Recycle Bin**. Network folders, USB sticks and SD cards have none; there the program says so and asks before deleting permanently. The optional `.bat` export in the folder tab writes `rd` commands that delete permanently when you run them.
- Scanning, moving and deleting run in the background with a progress bar, and can be **cancelled**.
- Online-only cloud files (OneDrive and the like) are detected and not downloaded.
- Errors are logged to `%APPDATA%\PhotoCuller\error.log`.

### Supported formats

- **RAW**: Canon (CR2/CR3), Nikon (NEF), Sony (ARW), Fujifilm (RAF), DNG and more, over 25 in all
- **Images**: JPG, HEIC/HEIF, PNG, TIFF, WEBP and others
- **Video**: MP4, MOV, AVCHD (MTS), AVI and others

## Download

Get `PhotoCuller.exe` from the [Releases](../../releases) page and run it. No installation is needed.

- Requires **Windows**.
- The exe is not code-signed, so Windows SmartScreen may warn on first run ("More info" → "Run anyway").
- **English and Korean interface** (from v1.2.0). On first start it follows the Windows display language; switch any time in **⚙ Settings → 언어 / Language**. The manual behind the **? Help** button comes in both languages too ([User_Manual.md](User_Manual.md)).
- It is a personal tool. Try it on a copy of your photos first.

To run from source:

```bash
pip install PySide6 rawpy pillow pillow-heif send2trash exifread imageio-ffmpeg
python photo_culler.py
```

To build the exe yourself (creates `dist\PhotoCuller.exe`):

```bash
pip install pyinstaller markdown
build.bat
```

To run the tests: `python -m unittest discover -s tests`

## Changes

### v1.2.2 (2026-12-17)

A safety release. **Please update if you use any earlier version.**

Cases where photos could be lost:

- **Permanent deletion on network folders.** Network folders, USB sticks and SD cards have no Recycle Bin, and Windows deleted the files for good while the program said "sent to the Recycle Bin". The program now says so and asks first. Files that do not fit in the Recycle Bin (bin turned off, too large, path too long) are no longer deleted.
- **False RAW+JPG pairs.** Sorting by date could bring different photos of the same name together, so that the only copy of a photo was offered for deletion. Such photos are now numbered as a set when they are sorted.
- **Folder changed during a scan.** The screen showed the new folder while the ticked files were in the old one. The scan is now cancelled, and the confirmation shows the location.
- **Overwrite** could send the existing file to the Recycle Bin although the new one was missing, or put a photo into the wrong date folder.
- A JPG is kept if its RAW file disappeared after the scan.

Other fixes:

- Edit files (`.xmp` and so on) now move together with the photo.
- A file in use no longer leaves a duplicate behind; a set that cannot be moved completely stays where it was.
- One file that cannot be put back no longer blocks earlier undos.
- Closing the window during a move asks first and no longer crashes.
- Capture dates are read from Canon CR3, Fujifilm RAF and more HEIF files.
- Online-only cloud files are no longer downloaded by a scan.
- The table of contents in the Korean manual works, and the FFmpeg license is stated correctly (GPLv3).

### v1.2.1 (2026-12-07)

- New program icon: a gold frame on a transparent background with a landscape pictogram, and five dots for a photo rating.

### v1.2.0 (2026-12-04)

- **English interface.** Menus, messages and the manual are available in English and Korean. The language follows Windows on first start and can be switched in ⚙ Settings without restarting.

### v1.1.1 (2026-11-30)

A bug-fix release that makes moving and deleting files safer. If you use v1.1.0, please update.

- Sort by capture date: after an analysis, changing the folder in another tab could move the old folder's files under the new one. Files are now always moved within the folder that was analysed.
- Sort by capture date: when files of the same name from different subfolders were moved together, choosing "overwrite" sent the file that had just been moved to the Recycle Bin. Both are now kept, with a number added.
- `.bat` export: a `%` in a path could turn into a different path inside the batch file.
- Video capture date: MP4/MOV times were read as UTC without conversion, so clips shot between midnight and morning went into the previous day's folder. They are now converted to the PC's local time.
- Several smaller fixes: files failing as "in use" while thumbnails were loading, nested reject folders (`D\D`) counted twice, the status line changing after a cancel, one vanished file ending the whole analysis, and closing the window without waiting for a move in progress.

The full list is in the [Korean section](#변경-내역) and on the Releases page.

### v1.1.0 (2026-08-10)

First public release.

## Bugs and suggestions

Please use [Issues](../../issues). If an error occurred, attaching `%APPDATA%\PhotoCuller\error.log` helps.

## License

[MIT License](LICENSE)

| Library | License |
|-----------|---------|
| Qt / PySide6 | LGPLv3 |
| Pillow | MIT-CMU |
| rawpy / LibRaw | MIT / LGPL-2.1·CDDL-1.0 |
| pillow-heif / libheif | BSD-3 / LGPLv3 |
| send2trash | BSD-2 |
| ExifRead | BSD-3 |
| imageio-ffmpeg / FFmpeg | BSD-2 / GPLv3 |

FFmpeg is bundled in the exe as a separate program. See [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md).

---

# 한국어

디지털 카메라 · 스마트폰 사진을 빠르게 정리하는 Windows 데스크톱 도구입니다.

> RAW+JPG 동시 촬영 후 남는 JPG 정리, 촬영일별 폴더 분류, 버릴 사진 일괄 삭제 — 사진 정리의 반복 작업 세 가지를 한 창에서 처리합니다.

![중복 컬링](docs/screenshots/cull.png)

## 주요 기능

### 🗂 중복 컬링 (RAW + JPG)
같은 이름의 RAW 짝이 있는 JPG/HEIC를 찾아 썸네일로 확인한 뒤 휴지통으로 보냅니다. **RAW 파일은 절대 삭제 대상이 되지 않습니다.**

### 📁 폴더 통째 삭제
버릴 사진을 특정 이름의 폴더(기본 `D`, 변경 가능)에 모아두고, 그런 폴더들을 내부 미리보기·용량 확인 후 한 번에 휴지통으로 보냅니다.

![폴더 통째 삭제](docs/screenshots/folders.png)

### 🗓 촬영일 정리
EXIF 촬영일(동영상은 컨테이너 생성 시각) 기준으로 날짜 폴더에 자동 분류합니다.

- 폴더 형식 선택: `YY_MMDD` / `YYYY-MM-DD` / `YYYY/MM` / `YYYY/MM/DD`
- 한 사진의 RAW·JPG·보정 정보(`.xmp` 등)를 함께 이동
- **실행 취소** — 버튼을 누를 때마다 최근 이동부터 차례로 원위치
- 같은 이름 충돌 시 덮어쓰기 / 이름 바꿔 이동 / 건너뛰기 선택
- 촬영일이 없는 파일은 별도 표시 (수정일 기준임을 알려줌)

![촬영일 정리](docs/screenshots/date.png)

화면 그림의 사진은 예시로 만든 그림입니다.

### 안전 장치
- 삭제는 **휴지통**으로 보냅니다. 휴지통이 없는 네트워크 폴더·USB·SD 카드에서는 영구 삭제임을 알리고 먼저 묻습니다. 폴더 통째 삭제 탭의 `.bat` 내보내기는 실행하면 영구 삭제하는 `rd` 명령을 만듭니다.
- 이동·삭제·스캔 모두 백그라운드 실행 + 진행률 바 + **취소 가능**
- OneDrive 등 온라인 전용(클라우드) 파일을 감지해 내려받지 않음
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

### 화면 언어

화면은 **한국어와 영어** 두 가지입니다(v1.2.0부터). 처음 켤 때는 Windows 표시 언어를 따르고, **[⚙ 설정] → 언어 / Language** 에서 언제든 바꿀 수 있습니다. 다시 켤 필요 없이 바로 바뀝니다.

## 변경 내역

### v1.2.2 (2026-12-17)

안전성 수정 버전입니다. **이전 버전을 쓰고 있다면 꼭 업데이트하세요.**

**사진을 잃을 수 있던 문제**

- **네트워크 폴더에서 영구 삭제**: 네트워크 폴더·USB·SD 카드에는 휴지통이 없어 Windows가 파일을 완전히 지우는데, 프로그램은 "휴지통으로 보냈습니다"라고 했습니다. 이제 영구 삭제임을 알리고 먼저 묻습니다. 휴지통에 못 들어가는 파일(휴지통 꺼짐·용량 초과·너무 긴 경로)은 지우지 않습니다.
- **가짜 RAW+JPG 짝**: 촬영일 정리로 이름만 같은 다른 사진이 한곳에 모이면, 하나뿐인 사진이 삭제 후보가 됐습니다. 이제 정리할 때 묶음째 번호를 붙여 구분합니다.
- **스캔 중 폴더 변경**: 화면에는 새 폴더가 보이는데 체크된 파일은 이전 폴더의 것이었습니다. 이제 스캔을 취소하고, 확인 창에 위치를 표시합니다.
- **덮어쓰기**: 옮길 파일이 없어졌는데도 기존 파일을 휴지통으로 보내거나, 사진을 틀린 날짜 폴더에 넣던 문제
- 스캔 뒤 RAW가 없어졌으면 남은 JPG를 지우지 않습니다.

**그 밖의 수정**

- 보정 정보 파일(`.xmp` 등)을 사진과 함께 옮깁니다.
- 사용 중인 파일을 옮길 때 복사본이 남던 문제. 묶음 전체를 옮길 수 없으면 원래 자리에 둡니다.
- 되돌리지 못하는 파일 하나 때문에 그 이전 이동을 되돌릴 수 없던 문제
- 이동 중에 창을 닫으면 비정상 종료되던 문제. 이제 중단할지 먼저 묻습니다.
- Canon CR3, Fujifilm RAF, 일부 HEIF의 촬영일을 읽습니다.
- 온라인 전용(클라우드) 파일을 스캔할 때 내려받지 않습니다.
- 한국어 메뉴얼의 목차 링크, FFmpeg 라이선스 표기(GPLv3)를 바로잡았습니다.

### v1.2.1 (2026-12-07)

- 프로그램 아이콘을 바꿨습니다. 투명 배경의 금색 테두리 안에 풍경 픽토그램과, 사진 별점을 뜻하는 점 5개를 넣었습니다.

### v1.2.0 (2026-12-04)

- **영문 화면 추가.** 메뉴·안내 문구·메뉴얼을 한국어와 영어로 볼 수 있습니다. 처음 켤 때는 Windows 언어를 따르고, ⚙ 설정에서 다시 켜지 않고 바꿀 수 있습니다.

### v1.1.1 (2026-11-30)

파일 이동·삭제의 안전성을 높인 버그 수정 버전입니다. v1.1.0 사용자는 업데이트를 권장합니다.

**파일이 잘못 옮겨지거나 지워질 수 있던 문제**

- 촬영일 정리: 분석 뒤 다른 탭에서 폴더를 바꾸면 예전 폴더의 파일이 새 폴더 아래로 옮겨지던 문제 — 항상 분석한 폴더 기준으로 옮기고, 폴더가 바뀌면 지난 결과를 비웁니다.
- 촬영일 정리: 서로 다른 하위 폴더의 같은 이름 파일을 함께 옮길 때 "덮어쓰기"를 고르면 방금 옮긴 파일이 휴지통으로 가던 문제 — 묻지 않고 번호를 붙여 둘 다 보존합니다.
- .bat 내보내기: 경로에 `%`가 있으면 배치 파일에서 다른 경로로 바뀔 수 있던 문제
- 동영상 촬영일: mp4/mov의 시각을 세계 표준시 그대로 써서, 자정~아침에 찍은 영상이 전날 폴더로 가던 문제 — PC의 현지 시각으로 바꿉니다.

**동작이 어긋나던 문제**

- 썸네일을 읽는 중에 이동·삭제하면 일부 파일이 "사용 중"으로 실패하던 문제
- 폴더 통째 삭제에서 대상 폴더 안의 같은 이름 폴더(`D\D`)를 따로 세어 용량이 중복되고 삭제가 실패하던 문제
- 취소한 뒤 상태줄이 다시 "검색 중…"으로 바뀌던 문제
- 분석 도중 파일 하나가 사라지면 분석 전체가 오류로 끝나던 문제
- 작업 중 창을 닫으면 옮기던 파일을 기다리지 않고 종료하던 문제

**달라진 동작**

- 폴더를 다른 곳으로 바꾸면 세 탭 모두 지난 스캔·분석 결과가 비워집니다.
- 일부 구형 캠코더는 동영상에 현지 시각을 기록합니다. 그런 파일은 촬영일이 시차만큼 어긋날 수 있으니 이동 전에 확인하세요.

### v1.1.0 (2026-08-10)

첫 공개 버전입니다.

## 버그 신고 · 제안

[Issues](../../issues)에 남겨 주세요. 오류 발생 시 `%APPDATA%\PhotoCuller\error.log` 파일을 첨부하면 해결이 빨라집니다.

## 라이선스

[MIT License](LICENSE) — 사용한 오픈소스는 [위 표](#license)를 보세요.
