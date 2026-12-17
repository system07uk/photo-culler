# Third-party notices / 외부 구성 요소

`PhotoCuller.exe` bundles the components below. Each keeps its own license.
`PhotoCuller.exe` 에는 아래 구성 요소가 들어 있으며, 각각 자체 라이선스를 따릅니다.

| Component | License | Source |
|---|---|---|
| Qt / PySide6 6.11.1 | LGPLv3 | https://code.qt.io/cgit/pyside/pyside-setup.git/ |
| Pillow 12.2.0 | MIT-CMU | https://github.com/python-pillow/Pillow |
| rawpy 0.27.0 / LibRaw | MIT / LGPL-2.1 or CDDL-1.0 | https://github.com/letmaik/rawpy |
| pillow-heif 1.4.0 / libheif | BSD-3 / LGPLv3 | https://github.com/bigcat88/pillow_heif |
| Send2Trash 2.1.0 | BSD-2 | https://github.com/arsenetar/send2trash |
| ExifRead 3.5.1 | BSD-3 | https://github.com/ianare/exif-py |
| imageio-ffmpeg 0.6.0 | BSD-2 | https://github.com/imageio/imageio-ffmpeg |
| **FFmpeg 7.1** (essentials build, gyan.dev) | **GPLv3** | https://github.com/FFmpeg/FFmpeg/tree/n7.1 · https://www.gyan.dev/ffmpeg/builds/ |

FFmpeg is an unmodified program that Photo Culler starts as a separate process to
make video thumbnails. It is licensed under the GNU General Public License,
version 3: https://www.gnu.org/licenses/gpl-3.0.html

FFmpeg는 수정하지 않은 별도 프로그램으로, 동영상 썸네일을 만들 때 따로 실행됩니다.
GNU GPL 버전 3을 따릅니다.
