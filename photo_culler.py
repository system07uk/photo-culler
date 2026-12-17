# -*- coding: utf-8 -*-
"""
Photo Culler - 디지털 카메라 / 스마트폰 사진 정리 도구
  1) 중복 컬링 : 같은 이름의 RAW 짝이 있는 JPG/HEIC를 썸네일로 확인 후 휴지통으로 보냄
  2) 촬영일 정리 : EXIF 촬영일(DateTimeOriginal) 기준 YY_MMDD 폴더로 이동

필요 패키지:
  pip install PySide6 rawpy pillow pillow-heif send2trash exifread
실행:
  python photo_culler.py
exe 빌드:
  pip install pyinstaller
  pyinstaller --onefile --noconsole --icon=icon.ico --add-data "icon.png;." photo_culler.py
  (--icon 은 exe 파일 자체 아이콘, --add-data 는 실행 중 창 아이콘용)
"""

import sys
import errno
import os
import shutil
import struct
import subprocess
import traceback
from io import BytesIO
from datetime import datetime, timedelta, timezone
from collections import defaultdict

APP_VERSION = "1.2.2"

# 오류 로그 파일 (예기치 않은 오류를 기록 — 버그 신고에 활용)
LOG_DIR = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"),
                       "PhotoCuller")
LOG_FILE = os.path.join(LOG_DIR, "error.log")

# ---- 확장자 정의 (필요하면 여기만 수정하세요) -------------------------------
RAW_EXTS = {
    "cr2", "cr3", "crw",            # Canon
    "nef", "nrw",                   # Nikon
    "arw", "srf", "sr2",            # Sony
    "raf",                          # Fujifilm
    "orf", "ori",                   # Olympus / OM System
    "rw2",                          # Panasonic
    "pef", "ptx",                   # Pentax
    "dng",                          # Adobe / iPhone ProRAW / Leica 등
    "rwl", "raw",                   # Leica
    "3fr", "fff",                   # Hasselblad
    "iiq",                          # Phase One
    "x3f",                          # Sigma
    "gpr",                          # GoPro
    "srw",                          # Samsung
    "kdc", "dcr",                   # Kodak
    "mrw",                          # Minolta
    "mef",                          # Mamiya
}
JPG_EXTS = {"jpg", "jpeg"}
HEIC_EXTS = {"heic", "heif"}
# RAW가 아닌 '일반 이미지' 전반 (RAW의 짝으로 발견되면 삭제 후보가 됨)
REG_IMG_EXTS = {
    "jpg", "jpeg", "jpe", "jfif",   # JPEG 계열
    "heic", "heif", "hif",          # HEIF 계열 (아이폰 등)
    "png", "bmp", "gif", "webp",    # 기타 래스터
    "tif", "tiff",                  # TIFF (일부 카메라가 RAW와 함께 출력)
}
VIDEO_EXTS = {
    "mp4", "mov", "m4v",            # iPhone / 일반 디카 (ISO BMFF)
    "3gp", "3g2",                   # 구형 폰
    "mts", "m2ts", "ts",           # AVCHD 캠코더 (Sony/Panasonic/Canon)
    "avi", "mpg", "mpeg", "wmv",    # 구형 / 기타
    "mkv", "webm", "insv",          # 기타 / Insta360
}
# 사진 옆에 같은 이름으로 생기는 보정 정보·부속 파일 — 사진과 함께 옮긴다
SIDECAR_EXTS = {"xmp", "aae", "thm", "wav", "dop", "pp3"}
MP4_LIKE = {"mp4", "mov", "m4v", "3gp", "3g2"}  # 생성시각(mvhd) 파싱 가능 컨테이너
THUMB_PX = 200  # 썸네일 한 변 크기
MAX_THUMBS = 2000        # 한 번에 표시할 썸네일 상한 (메모리/속도 보호)
PREVIEW_PER_FOLDER = 200  # 폴더 통째 삭제 탭: 폴더당 미리보기 상한
MARKER_FOLDER = "D"  # 통째로 삭제할 "쓰레기통" 폴더 이름의 기본값 (UI에서 변경 가능, 대소문자 무시)
IMG_EXTS = RAW_EXTS | REG_IMG_EXTS
MEDIA_EXTS = IMG_EXTS | VIDEO_EXTS  # 촬영일 정리 대상 (사진 + 동영상)

# ---- 선택적 의존성 -----------------------------------------------------------
try:
    from PIL import Image, ImageOps, ImageDraw
except ImportError:
    Image = None

try:
    import cv2  # 있으면 동영상 첫 프레임으로 실제 썸네일 (선택)
except ImportError:
    cv2 = None

try:
    import rawpy
except ImportError:
    rawpy = None

HEIF_OK = False
try:
    from pillow_heif import register_heif_opener
    register_heif_opener()
    HEIF_OK = True
except Exception:
    pass

try:
    from send2trash import send2trash
except ImportError:
    send2trash = None

try:
    import exifread
except ImportError:
    exifread = None

from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QTabWidget, QVBoxLayout, QHBoxLayout,
    QPushButton, QLabel, QCheckBox, QFileDialog, QLineEdit, QComboBox,
    QMessageBox, QProgressBar, QDialog, QSpinBox, QDialogButtonBox,
    QFormLayout,
    QScrollArea, QFrame, QLayout, QSizePolicy, QMenu,
)
from PySide6.QtCore import (Qt, QThread, Signal, QSize, QRect, QPoint, QSettings,
                            QLocale, QTimer)
from PySide6.QtGui import QPixmap, QColor, QFont, QPalette, QIcon


def resource_path(name):
    """스크립트/exe 어느 쪽에서 실행해도 리소스 파일 경로를 찾는다.

    PyInstaller onefile로 빌드하면 리소스가 임시 폴더(_MEIPASS)에 풀린다.
    """
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, name)


# ============================================================================
#  화면 언어 (한국어 / English)
# ============================================================================
LANGUAGES = [("ko", "한국어"), ("en", "English")]
LANG = "ko"     # 현재 화면 언어. main()에서 load_language()로 정한다.


def L(ko, en):
    """현재 화면 언어에 맞는 문구를 고른다. 문구는 쓰는 자리에 두 언어를 나란히 적는다."""
    return en if LANG == "en" else ko


def load_language():
    """저장된 언어. 없으면 Windows 표시 언어가 한국어일 때만 한국어, 그 밖에는 영어."""
    try:
        v = QSettings().value("language", "", str)
    except Exception:
        v = ""
    if v in ("ko", "en"):
        return v
    try:
        if QLocale.system().language() == QLocale.Language.Korean:
            return "ko"
    except Exception:
        pass
    return "en"


def set_language(code, save=True):
    global LANG
    LANG = "en" if code == "en" else "ko"
    if save:
        try:
            QSettings().setValue("language", LANG)
        except Exception:
            pass


def manual_file():
    """현재 언어의 메뉴얼 HTML 경로. 없으면 다른 언어 것, 그것도 없으면 None."""
    names = ["User_Manual.html", "사용자_메뉴얼.html"]
    if LANG != "en":
        names.reverse()
    for name in names:
        p = resource_path(name)
        if os.path.exists(p):
            return p
    return None


def log_exception(exc_type, exc, tb):
    """예외를 error.log에 기록. 성공 시 로그 경로, 실패 시 None."""
    try:
        os.makedirs(LOG_DIR, exist_ok=True)
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(f"\n[{datetime.now():%Y-%m-%d %H:%M:%S}] "
                    f"Photo Culler v{APP_VERSION}\n")
            traceback.print_exception(exc_type, exc, tb, file=f)
        return LOG_FILE
    except Exception:
        return None


def install_excepthook():
    """처리되지 않은 오류를 로그로 남기고 사용자에게 알린다.

    --noconsole exe에서는 오류가 아무 흔적 없이 사라지므로 필수.
    """
    def hook(exc_type, exc, tb):
        path = log_exception(exc_type, exc, tb)
        traceback.print_exception(exc_type, exc, tb)  # 콘솔이 있으면 표시
        try:
            msg = (L(f"예기치 않은 오류가 발생했습니다.\n\n"
                   f"{exc_type.__name__}: {exc}\n",
                f"An unexpected error occurred.\n\n{exc_type.__name__}: {exc}\n"))
            if path:
                msg += L(f"\n자세한 내용이 기록되었습니다:\n{path}",
                    f"\nDetails were written to:\n{path}")
            QMessageBox.critical(None, L("오류", "Error"), msg)
        except Exception:
            pass
    sys.excepthook = hook


def load_last_folder():
    """마지막으로 선택한 폴더 경로(없으면 빈 문자열)."""
    try:
        return QSettings().value("last_folder", "", str) or ""
    except Exception:
        return ""


def save_last_folder(path):
    if path:
        try:
            QSettings().setValue("last_folder", path)
        except Exception:
            pass


def load_marker():
    """마지막으로 사용한 삭제 대상 폴더 이름(없으면 기본값)."""
    try:
        return QSettings().value("marker_folder", MARKER_FOLDER, str) or MARKER_FOLDER
    except Exception:
        return MARKER_FOLDER


def save_marker(name):
    if name:
        try:
            QSettings().setValue("marker_folder", name)
        except Exception:
            pass


def get_max_thumbs():
    """썸네일 표시 상한 (설정에서 변경 가능, 기본 MAX_THUMBS)."""
    try:
        return max(100, int(QSettings().value("max_thumbs", MAX_THUMBS)))
    except Exception:
        return MAX_THUMBS


def get_preview_per_folder():
    """폴더 통째 삭제 탭의 폴더당 미리보기 상한."""
    try:
        return max(20, int(QSettings().value("preview_per_folder",
                                             PREVIEW_PER_FOLDER)))
    except Exception:
        return PREVIEW_PER_FOLDER


def load_date_format_key():
    """마지막으로 선택한 날짜 폴더 형식 키(없으면 첫 번째 형식)."""
    try:
        return QSettings().value("date_format", "yy_mmdd", str) or "yy_mmdd"
    except Exception:
        return "yy_mmdd"


def save_date_format_key(key):
    try:
        QSettings().setValue("date_format", key)
    except Exception:
        pass


# ============================================================================
#  순수 로직 (UI와 분리 - 테스트 용이)
# ============================================================================
def scan_groups(root, recursive=True, progress=None, should_stop=None):
    """폴더를 훑어 (폴더, 파일이름) 기준으로 같은 이름 파일들을 묶는다.

    progress(msg): 진행 상황 문자열 콜백(선택). should_stop(): 중단 여부 콜백(선택).
    """
    groups = defaultdict(lambda: {"raw": [], "reg": [], "other": []})
    seen = 0
    for dirpath, dirnames, filenames in os.walk(root):
        if should_stop and should_stop():
            return groups
        for fn in filenames:
            stem, ext = os.path.splitext(fn)
            ext = ext.lower().lstrip(".")
            full = os.path.join(dirpath, fn)
            key = (dirpath, stem.lower())
            if ext in RAW_EXTS:
                groups[key]["raw"].append(full)
            elif ext in REG_IMG_EXTS:        # 일반(비-RAW) 이미지
                groups[key]["reg"].append(full)
            else:
                groups[key]["other"].append(full)
            seen += 1
            if progress and seen % 200 == 0:
                progress(L(f"파일 검색 중…  {seen}개", f"Searching files…  {seen}"))
        if not recursive:
            break
    if progress:
        progress(L(f"파일 {seen}개 검색 완료 · 짝 분석 중…",
            f"{seen} files found · matching pairs…"))
    return groups


def cull_candidates(groups):
    """RAW 짝이 있는 '일반 이미지'를 삭제 후보로. [(삭제대상경로, [짝RAW들])]

    같은 폴더·같은 이름이면 짝이다. 촬영 시각은 일부러 비교하지 않는다 —
    보정 프로그램에서 나중에 만든 JPG도 그 RAW에서 다시 만들 수 있기 때문.
    """
    cands = []
    for key, g in groups.items():
        if not g["raw"]:
            continue
        for img in g["reg"]:
            cands.append((img, g["raw"]))
    cands.sort(key=lambda x: x[0].lower())
    return cands


def _iter_boxes(f, start, end):
    """ISO BMFF(mp4/mov) 박스 순회: (type, payload_start, box_end) yield."""
    pos = start
    while pos + 8 <= end:
        f.seek(pos)
        hdr = f.read(8)
        if len(hdr) < 8:
            break
        size = struct.unpack(">I", hdr[:4])[0]
        typ = hdr[4:8]
        payload = pos + 8
        if size == 1:                       # 64-bit largesize
            big = f.read(8)
            if len(big) < 8:
                break
            size = struct.unpack(">Q", big)[0]
            payload = pos + 16
        elif size == 0:                     # 끝까지
            size = end - pos
        if size <= 0:
            break
        yield typ, payload, pos + size
        pos += size


def _mp4_creation_date(path):
    """mp4/mov의 moov/mvhd 생성시각(1904 기준)을 datetime으로. 실패 시 None."""
    try:
        total = os.path.getsize(path)
        with open(path, "rb") as f:
            moov = None
            for typ, ps, pe in _iter_boxes(f, 0, total):
                if typ == b"moov":
                    moov = (ps, pe)
                    break
            if not moov:
                return None
            mvhd = None
            for typ, ps, pe in _iter_boxes(f, moov[0], moov[1]):
                if typ == b"mvhd":
                    mvhd = (ps, pe)
                    break
            if not mvhd:
                return None
            f.seek(mvhd[0])
            ver = f.read(1)[0]
            f.read(3)  # flags
            if ver == 1:
                ct = struct.unpack(">Q", f.read(8))[0]
            else:
                ct = struct.unpack(">I", f.read(4))[0]
        if not ct:
            return None
        dt = datetime(1904, 1, 1) + timedelta(seconds=ct)
        if dt.year < 1990 or dt.year > 2100:   # 이상값 방어
            return None
        # mvhd 생성시각은 UTC — PC의 현지 시각으로 바꿔야 날짜 폴더가 맞는다
        # (그대로 쓰면 한국 기준 00~09시에 찍은 영상이 전날 폴더로 간다)
        return dt.replace(tzinfo=timezone.utc).astimezone().replace(tzinfo=None)
    except Exception:
        return None


class CloudFileError(OSError):
    """아직 내려받지 않은 온라인 전용 파일 — 열면 통째로 내려받아지므로 열지 않는다."""


def _parse_exif_date(value):
    """'2025:06:30 10:20:30' → datetime. 비었거나 말이 안 되는 값이면 None."""
    if isinstance(value, bytes):
        value = value.decode("ascii", "ignore")
    try:
        dt = datetime.strptime(str(value).strip(" \0")[:19], "%Y:%m:%d %H:%M:%S")
    except ValueError:
        return None
    return dt if 1900 <= dt.year <= 2100 else None


def _exif_dates(f):
    """(촬영 시각, 파일 기록 시각) — 각각 없으면 None."""
    if exifread is None:
        return None, None
    try:
        tags = exifread.process_file(f, stop_tag="EXIF DateTimeOriginal",
                                     details=False)
    except Exception:
        return None, None
    return (_parse_exif_date(tags.get("EXIF DateTimeOriginal", "")),
            _parse_exif_date(tags.get("Image DateTime", "")))


def _tiff_ascii(data, want):
    """TIFF 형식 조각의 첫 목록에서 문자열 태그 하나를 읽는다 (CR3의 CMT 상자용)."""
    end = {b"II": "<", b"MM": ">"}.get(data[:2])
    if not end or len(data) < 8:
        return None
    off = struct.unpack(end + "I", data[4:8])[0]
    count = struct.unpack(end + "H", data[off:off + 2])[0]
    for i in range(count):
        e = data[off + 2 + 12 * i:off + 14 + 12 * i]
        tag, typ, n, val = struct.unpack(end + "HHII", e)
        if tag == want and typ == 2 and n > 4:
            return data[val:val + n]
    return None


def _cr3_date(path):
    """Canon CR3: moov/uuid/CMT2 상자에 EXIF 촬영 시각이 있다."""
    total = os.path.getsize(path)
    with open(path, "rb") as f:
        for typ, ps, pe in _iter_boxes(f, 0, total):
            if typ != b"moov":
                continue
            for typ2, ps2, pe2 in _iter_boxes(f, ps, pe):
                if typ2 != b"uuid":
                    continue
                for typ3, ps3, pe3 in _iter_boxes(f, ps2 + 16, pe2):
                    if typ3 == b"CMT2":
                        f.seek(ps3)
                        return _parse_exif_date(
                            _tiff_ascii(f.read(min(pe3 - ps3, 1 << 20)), 0x9003) or "")
            return None
    return None


def _raf_date(path):
    """Fujifilm RAF: 머리말이 가리키는 내장 JPEG의 EXIF를 읽는다."""
    with open(path, "rb") as f:
        head = f.read(92)
        if not head.startswith(b"FUJIFILMCCD-RAW") or len(head) < 92:
            return None
        off, size = struct.unpack(">II", head[84:92])
        f.seek(off)
        return _exif_dates(BytesIO(f.read(min(size, 1 << 20))))[0]


def _pillow_date(path):
    """HEIF 등 ExifRead가 못 여는 일반 이미지."""
    if Image is None:
        return None
    with Image.open(path) as im:
        return _parse_exif_date(im.getexif().get_ifd(0x8769).get(0x9003, ""))


def _rawpy_date(path):
    """그 밖의 RAW: 내장 미리보기 JPEG의 EXIF."""
    if rawpy is None:
        return None
    with open(path, "rb") as fh, rawpy.imread(fh) as raw:
        thumb = raw.extract_thumb()
        if thumb.format != rawpy.ThumbFormat.JPEG:
            return None
        return _exif_dates(BytesIO(thumb.data))[0]


def capture_date_ex(path):
    """(촬영일, 신뢰여부). 사진은 EXIF, 동영상은 컨테이너 생성시각.

    신뢰여부 False = 촬영일 정보가 없어 '수정 시각'으로 대체된 것
    (다른 드라이브에서 복사한 파일은 수정시각이 복사한 날일 수 있음).
    온라인 전용 파일이면 열지 않고 CloudFileError.
    """
    if is_cloud_placeholder(path):
        raise CloudFileError(CLOUD_ERRS[0] if LANG != "en" else CLOUD_ERRS[1])
    ext = os.path.splitext(path)[1].lower().lstrip(".")
    if ext in VIDEO_EXTS:
        if ext in MP4_LIKE:
            d = _mp4_creation_date(path)
            if d:
                return d, True
        return datetime.fromtimestamp(os.path.getmtime(path)), False
    with open(path, "rb") as f:
        shot, written = _exif_dates(f)
    if shot is None:
        readers = ([_cr3_date] if ext == "cr3" else [_raf_date] if ext == "raf"
                   else [])
        readers.append(_rawpy_date if ext in RAW_EXTS else _pillow_date)
        for reader in readers:
            try:
                shot = reader(path)
            except Exception:
                shot = None
            if shot:
                break
    if shot:
        return shot, True
    # 'Image DateTime'은 편집·저장한 시각일 때가 많아 촬영일로 믿지 않는다
    return written or datetime.fromtimestamp(os.path.getmtime(path)), False


def capture_date(path):
    """촬영일만 필요할 때의 축약형."""
    return capture_date_ex(path)[0]


# 촬영일 폴더 형식 (설정 키, 콤보박스 표시 이름, strftime 형식)
# 형식에 '/'가 들어가면 중첩 폴더로 만들어진다 (예: 2025/06/30 → 2025\06\30)
DATE_FORMATS = [
    ("yy_mmdd", "YY_MMDD  (25_0630)", "%y_%m%d"),
    ("ymd", "YYYY-MM-DD  (2025-06-30)", "%Y-%m-%d"),
    ("yyyy_mm", "YYYY/MM  (2025/06)", "%Y/%m"),
    ("yyyy_mm_dd", "YYYY/MM/DD  (2025/06/30)", "%Y/%m/%d"),
]


def date_format_by_key(key):
    for k, label, fmt in DATE_FORMATS:
        if k == key:
            return fmt
    return DATE_FORMATS[0][2]


def date_folder_name(dt, fmt="%y_%m%d"):
    """촬영일 → 폴더 이름. '/'가 들어가면 중첩 폴더 (예: 2025/06)."""
    return dt.strftime(fmt)


# 빈 폴더 정리 시 '날짜 폴더'로 인정하는 패턴 ("%Y"는 중첩 형식의 연도 폴더)
DATE_DIR_PATTERNS = [fmt for _k, _l, fmt in DATE_FORMATS] + ["%Y"]


def _is_date_rel(rel):
    """root 기준 상대 경로가 날짜 폴더 형식 중 하나와 일치하는가."""
    rel = rel.replace(os.sep, "/")
    for fmt in DATE_DIR_PATTERNS:
        try:
            datetime.strptime(rel, fmt)
            return True
        except ValueError:
            continue
    return False


def remove_empty_date_dirs(dirs, root):
    """비어 있는 '날짜 이름' 폴더만 위로 올라가며 삭제. 삭제한 개수 반환.

    사용자가 만든 일반 폴더(여행, 가족 등)는 이름이 날짜 형식이 아니므로
    비어 있어도 절대 건드리지 않는다.
    """
    root_abs = os.path.abspath(root)
    removed = 0
    for d in sorted({os.path.abspath(x) for x in dirs}, key=len, reverse=True):
        p = d
        while p != root_abs and p.startswith(root_abs + os.sep):
            if not _is_date_rel(os.path.relpath(p, root_abs)):
                break
            try:
                os.rmdir(p)   # 비어 있을 때만 성공
            except OSError:
                break
            removed += 1
            p = os.path.dirname(p)
    return removed


def _raw_to_pil(path):
    """RAW를 PIL 이미지로. 한글 경로 문제를 피하려 파일 객체로 전달."""
    with open(path, "rb") as fh:
        with rawpy.imread(fh) as raw:
            thumb = None
            try:
                thumb = raw.extract_thumb()
            except (rawpy.LibRawNoThumbnailError,
                    rawpy.LibRawUnsupportedThumbnailError):
                thumb = None
            if thumb is not None and thumb.format == rawpy.ThumbFormat.JPEG:
                return Image.open(BytesIO(thumb.data)).convert("RGB").copy()
            if thumb is not None:  # BITMAP (ndarray)
                return Image.fromarray(thumb.data).convert("RGB").copy()
            # 내장 미리보기가 없으면 절반 크기로 직접 디코드 (느리지만 확실)
            rgb = raw.postprocess(half_size=True, use_camera_wb=True,
                                  no_auto_bright=True)
            return Image.fromarray(rgb).convert("RGB").copy()


def _video_placeholder_bytes(ext, target=THUMB_PX):
    """동영상용 타일: 재생 아이콘 + 확장자 라벨."""
    im = Image.new("RGB", (target, target), (43, 47, 51))   # #2b2f33
    d = ImageDraw.Draw(im)
    cx, cy, r = target // 2, target // 2 - 6, target // 8
    d.ellipse([cx - r * 2, cy - r * 2, cx + r * 2, cy + r * 2],
              outline=(110, 141, 176), width=3)
    d.polygon([(cx - r // 1.5, cy - r), (cx - r // 1.5, cy + r),
               (cx + r, cy)], fill=(110, 141, 176))
    d.text((target // 2 - 16, target - 24), ext.upper(), fill=(148, 153, 160))
    buf = BytesIO()
    im.save(buf, "JPEG", quality=85)
    return buf.getvalue()


_FFMPEG = "?"  # 미탐색 상태 표시


def _ffmpeg_exe():
    """imageio-ffmpeg가 제공하는 정적 ffmpeg 경로(없으면 시스템 ffmpeg). 캐시."""
    global _FFMPEG
    if _FFMPEG == "?":
        exe = None
        try:
            import imageio_ffmpeg
            exe = imageio_ffmpeg.get_ffmpeg_exe()
        except Exception:
            exe = shutil.which("ffmpeg")
        _FFMPEG = exe
    return _FFMPEG


_NO_WINDOW = (subprocess.CREATE_NO_WINDOW
              if os.name == "nt" and hasattr(subprocess, "CREATE_NO_WINDOW") else 0)


def _video_thumb_ffmpeg(path, target=THUMB_PX, on_proc=None):
    """ffmpeg로 동영상 한 프레임을 추출(한글 경로 안전). 실패 시 None."""
    exe = _ffmpeg_exe()
    if not exe:
        return None

    def grab(seek):
        cmd = [exe, "-v", "error", "-ss", str(seek), "-i", path,
               "-frames:v", "1", "-vf", f"scale='min({target},iw)':-2",
               "-f", "image2pipe", "-vcodec", "mjpeg", "-"]
        try:
            proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL,
                                    stdout=subprocess.PIPE,
                                    stderr=subprocess.DEVNULL,
                                    creationflags=_NO_WINDOW)
        except OSError:
            return b""
        if on_proc:
            on_proc(proc)
        try:
            return proc.communicate(timeout=20)[0]
        except Exception:
            proc.kill()
            proc.communicate()
            return b""

    try:
        out = grab(1) or grab(0)   # 1초 지점 → 없으면 맨 앞 프레임
        if not out:
            return None
        im = Image.open(BytesIO(out)).convert("RGB")
        im.thumbnail((target, target))
        buf = BytesIO()
        im.save(buf, "JPEG", quality=85)
        return buf.getvalue()
    except Exception:
        return None


def video_backend_ok():
    return _ffmpeg_exe() is not None or cv2 is not None


def _video_thumb_cv2(path, target=THUMB_PX):
    """cv2가 있으면 동영상 첫 프레임을 썸네일로. 실패 시 None."""
    if cv2 is None:
        return None
    try:
        cap = cv2.VideoCapture(path)
        ok, frame = cap.read()
        cap.release()
        if not ok or frame is None:
            return None
        frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        im = Image.fromarray(frame)
        im.thumbnail((target, target))
        buf = BytesIO()
        im.save(buf, "JPEG", quality=85)
        return buf.getvalue()
    except Exception:
        return None


CLOUD_ERRS = ("온라인 전용(클라우드) 파일", "Online-only (cloud) file")


def is_cloud_placeholder(path):
    """Windows에서 아직 내려받지 않은 클라우드(온라인 전용) 파일인지 확인."""
    if os.name != "nt":
        return False
    try:
        attrs = os.stat(path).st_file_attributes
    except OSError:
        return False
    # FILE_ATTRIBUTE_OFFLINE | RECALL_ON_OPEN | RECALL_ON_DATA_ACCESS
    return bool(attrs & (0x1000 | 0x40000 | 0x400000))


def _cloud_message():
    return L(f"{CLOUD_ERRS[0]} — 내려받은 뒤 다시 분석하세요",
             f"{CLOUD_ERRS[1]} — download it, then analyze again")


def load_thumb_bytes(path, target=THUMB_PX, on_proc=None):
    """(jpeg_bytes, None) 또는 실패 시 (None, 오류문자열)을 반환.

    on_proc(프로세스): 동영상용 ffmpeg를 시작할 때 불린다 (중단할 수 있도록).
    """
    if is_cloud_placeholder(path):      # 열면 통째로 내려받아지므로 먼저 확인
        return None, _cloud_message()
    if Image is None:
        return None, L("Pillow 미설치", "Pillow is not installed")
    ext = os.path.splitext(path)[1].lower().lstrip(".")
    try:
        if ext in VIDEO_EXTS:
            data = _video_thumb_ffmpeg(path, on_proc=on_proc) or _video_thumb_cv2(path)
            if data:
                return data, None
            return _video_placeholder_bytes(ext), None   # 백엔드 없으면 재생 타일
        if ext in RAW_EXTS:
            if rawpy is None:
                return None, L("rawpy 미설치 (RAW)", "rawpy is not installed (RAW)")
            im = _raw_to_pil(path)
        elif ext in HEIC_EXTS:
            if not HEIF_OK:
                return None, L("pillow-heif 미설치 (HEIC)",
                    "pillow-heif is not installed (HEIC)")
            im = Image.open(path)
            try:
                im = ImageOps.exif_transpose(im)
            except Exception:
                pass
        else:
            im = Image.open(path)
            try:
                im = ImageOps.exif_transpose(im)
            except Exception:
                pass
        im = im.convert("RGB")
        im.thumbnail((target, target))
        buf = BytesIO()
        im.save(buf, "JPEG", quality=85)
        return buf.getvalue(), None
    except Exception as e:
        return None, f"{type(e).__name__}: {e}"


# ============================================================================
#  폴더 통째 삭제 로직
# ============================================================================
def find_marker_folders(root, marker=MARKER_FOLDER, progress=None, should_stop=None):
    """이름이 marker(기본 'D')인 하위 폴더들을 찾는다."""
    found = []
    want = marker.lower()
    visited = 0
    for dirpath, dirnames, filenames in os.walk(root):
        if should_stop and should_stop():
            return found
        keep = []
        for d in dirnames:
            if d.lower() == want:
                found.append(os.path.join(dirpath, d))
            else:
                keep.append(d)
        # 찾은 폴더 안쪽은 더 내려가지 않는다 — 통째로 지울 폴더이므로
        # 그 안의 같은 이름 폴더(D\\D)를 따로 세면 용량이 중복되고 삭제도 실패한다
        dirnames[:] = keep
        visited += 1
        if progress and visited % 50 == 0:
            progress(L(f"'{marker}' 폴더 검색 중…  {len(found)}개 발견",
                f"Searching for '{marker}' folders…  {len(found)} found"))
    found.sort(key=str.lower)
    return found


def folder_stats(path):
    """폴더 안 파일 개수, 총 용량, 첫 이미지 경로를 구한다."""
    count, size, first_img = 0, 0, None
    for dp, dn, fns in os.walk(path):
        for fn in fns:
            full = os.path.join(dp, fn)
            count += 1
            try:
                size += os.path.getsize(full)
            except OSError:
                pass
            if first_img is None:
                ext = os.path.splitext(fn)[1].lower().lstrip(".")
                if ext in IMG_EXTS:
                    first_img = full
    return count, size, first_img


def human_size(n):
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:.0f}{unit}" if unit == "B" else f"{n:.1f}{unit}"
        n /= 1024


# ============================================================================
#  삭제 — 휴지통이 있는 곳인지 확인하고 보낸다
# ============================================================================
def can_recycle(path):
    """이 경로의 파일을 휴지통으로 보낼 수 있는가.

    네트워크 폴더·USB 메모리·SD 카드에는 휴지통이 없어서, 휴지통으로 보내라고
    해도 Windows가 경고 없이 영구 삭제한다. 내장/외장 하드(고정 디스크)만 True.
    """
    if os.name != "nt":
        return send2trash is not None
    import ctypes
    try:    # 정션·네트워크 드라이브 문자는 실제 위치로 풀어서 판단
        real = os.path.realpath(os.path.dirname(os.path.abspath(path)))
    except OSError:
        real = os.path.abspath(path)
    if real.startswith("\\\\?\\") and not real.startswith("\\\\?\\UNC\\"):
        real = real[4:]
    if real.startswith("\\\\"):
        return False
    drive = os.path.splitdrive(real)[0]
    if not drive:
        return False
    return ctypes.windll.kernel32.GetDriveTypeW(drive + "\\") == 3   # DRIVE_FIXED


def _shell_recycle(path):
    """Windows 휴지통으로 보낸다. 휴지통에 넣을 수 없으면 지우지 않고 OSError.

    휴지통이 꺼져 있거나, 용량을 넘거나, 경로가 너무 길면 Windows는 묻지 않고
    영구 삭제한다 (Send2Trash도 같다). IFileOperation은 지우기 직전에 휴지통으로
    가는지를 알려주므로, 아니라면 그 자리에서 중단시킨다.
    """
    if os.name != "nt":
        send2trash(path)
        return
    import ctypes
    from ctypes import POINTER, WINFUNCTYPE, byref, c_long, c_void_p, c_wchar_p
    U = ctypes.c_uint32
    E_ABORT, E_NOINTERFACE = (c_long(x).value for x in (0x80004004, 0x80004002))
    path = os.path.abspath(path)
    if not os.path.lexists(path):
        raise FileNotFoundError(2, L("파일이 없습니다", "File not found"), path)
    ole32, shell32 = ctypes.oledll.ole32, ctypes.oledll.shell32

    def guid(text):
        g = (ctypes.c_ubyte * 16)()
        ole32.CLSIDFromString(c_wchar_p(text), byref(g))
        return g

    def call(obj, index, *args, types=()):
        table = ctypes.cast(obj, POINTER(POINTER(c_void_p)))[0]
        return WINFUNCTYPE(c_long, c_void_p, *types)(table[index])(obj, *args)

    # 진행 상황을 전달받는 객체 (IFileOperationProgressSink)
    known = [bytes(guid("{00000000-0000-0000-C000-000000000046}")),
             bytes(guid("{04b0f1a7-9490-44bc-96e1-4296a31252e2}"))]

    def handler(index):
        def run(this, *a):
            if index == 0:                              # QueryInterface
                ok = ctypes.string_at(a[0], 16) in known
                ctypes.cast(a[1], POINTER(c_void_p))[0] = this if ok else None
                return 0 if ok else E_NOINTERFACE
            if index in (1, 2):                         # AddRef / Release
                return 1
            if index == 11 and not a[0] & 0x80:         # PreDeleteItem
                return E_ABORT                          # 휴지통으로 가지 않음
            return 0
        return run

    P, S = c_void_p, c_wchar_p
    args = [(P, P), (), (), (), (c_long,), (U, P, S), (U, P, S, c_long, P),
            (U, P, P, S), (U, P, P, S, c_long, P), (U, P, P, S),
            (U, P, P, S, c_long, P), (U, P), (U, P, c_long, P), (U, P, S),
            (U, P, S, S, U, c_long, P), (U, U), (), (), ()]
    funcs = [WINFUNCTYPE(c_long, P, *t)(handler(i)) for i, t in enumerate(args)]
    table = (P * len(funcs))(*[ctypes.cast(f, P) for f in funcs])
    sink = P(ctypes.addressof(table))

    started = ctypes.windll.ole32.CoInitializeEx(None, 2) in (0, 1)
    op, item, rc = P(), P(), 0
    try:
        ole32.CoCreateInstance(
            byref(guid("{3ad05575-8857-4850-9277-11b85bdb8e09}")), None, 1,
            byref(guid("{947aab5f-0a5c-4c13-b4d6-4bf7836fc9f8}")), byref(op))
        # SILENT | NOCONFIRMATION | ALLOWUNDO | NOERRORUI
        # | FOFX_RECYCLEONDELETE | FOFX_EARLYFAILURE
        call(op, 5, 0x0004 | 0x0010 | 0x0040 | 0x0400 | 0x80000 | 0x100000,
             types=(U,))
        shell32.SHCreateItemFromParsingName(
            S(path), None, byref(guid("{43826d1e-e718-42ee-bc55-a1e261c37bfe}")),
            byref(item))
        rc = call(op, 18, item, byref(sink), types=(P, P))      # DeleteItem
        if rc >= 0:
            rc = call(op, 21)                                   # PerformOperations
    finally:
        for obj in (item, op):
            if obj:
                call(obj, 2)
        if started:
            ctypes.windll.ole32.CoUninitialize()
    if rc == E_ABORT:
        raise OSError(L("휴지통에 넣을 수 없어 지우지 않았습니다 (휴지통 꺼짐·용량 초과·너무 긴 경로)",
                        "Not deleted: it does not fit in the Recycle Bin "
                        "(bin turned off, too large, or path too long)"))
    if rc < 0 or os.path.lexists(path):
        raise OSError(L(f"휴지통으로 보내지 못했습니다 (코드 {rc & 0xffffffff:#x})",
                        f"Could not be sent to the Recycle Bin (code {rc & 0xffffffff:#x})"))


def recycle(path):
    """휴지통으로 보낸다. 휴지통이 없는 곳이면 지우지 않고 OSError."""
    if not can_recycle(path):
        raise OSError(L("휴지통이 없는 위치라 지우지 않았습니다",
                        "Not deleted: this location has no Recycle Bin"))
    _shell_recycle(os.path.abspath(path))


def delete_item(path, permanent=False):
    """휴지통으로 보내거나, 사용자가 따로 동의한 경우에만 영구 삭제."""
    if not permanent:
        recycle(path)
    elif os.path.isdir(path) and not os.path.islink(path):
        try:
            shutil.rmtree(path)
        except OSError as e:
            raise OSError(L(f"{e} — 폴더 안의 일부 파일은 이미 지워졌을 수 있습니다",
                            f"{e} — some files in the folder may already be deleted")) from e
    else:
        os.remove(path)


# ============================================================================
#  촬영일 폴더로 이동 — 짝(RAW+JPG+보정 정보)을 한 묶음으로 다룬다
# ============================================================================
def _norm(path):
    return os.path.normcase(os.path.abspath(path))


def _ext(path):
    return os.path.splitext(path)[1].lower().lstrip(".")


def safe_move(src, dst):
    """파일 하나를 옮긴다. 실패하면 원래 상태 그대로 두고 예외를 낸다.

    shutil.move는 사용 중인 파일을 만나면 복사본을 남긴 채 실패한다.
    """
    if os.path.lexists(dst):
        raise FileExistsError(17, L("같은 이름의 파일이 있습니다",
                                    "A file with the same name exists"), dst)
    try:
        os.rename(src, dst)
    except OSError as e:
        if getattr(e, "winerror", None) != 17 and e.errno != errno.EXDEV:
            raise
        # 정션 등으로 실제 드라이브가 다른 경우에만 복사 후 원본 삭제
        try:
            shutil.copy2(src, dst)
            os.remove(src)
        except BaseException:
            if os.path.exists(src) and os.path.exists(dst):
                os.remove(dst)
            raise


class MoveGroup:
    """같은 폴더의 같은 이름 파일 묶음 (예: IMG_1.CR3 + IMG_1.JPG + IMG_1.xmp)."""

    def __init__(self, src_dir, stem, dst_dir):
        self.src_dir, self.stem, self.dst_dir = src_dir, stem, dst_dir
        self.media = []         # 사진·동영상 경로
        self.sidecars = []      # 함께 옮길 보정 정보 파일 경로
        self.dt = None          # 믿을 수 있는 촬영일 (없으면 None)
        self.action = "move"    # move | rename | overwrite | skip
        self.overwrite = []     # 휴지통으로 보내기로 사용자가 허락한 기존 파일

    @property
    def files(self):
        return self.media + self.sidecars

    def target(self, path, n=0):
        return os.path.join(self.dst_dir, numbered_name(path, self.stem, n))


def pair_dates(plan, fmt):
    """같은 폴더의 같은 이름 파일(한 번 찍은 RAW+JPG+동영상)을 같은 날짜로 맞춘다.

    둘 다 믿을 수 있는 촬영일이 서로 다른 사진은 다른 사진이므로 그대로 둔다.
    """
    sets = defaultdict(list)
    for e in plan:
        sets[os.path.splitext(e[0])[0].lower()].append(e)
    out = []
    for full, folder, dt, reliable in plan:
        same = sets[os.path.splitext(full)[0].lower()]
        if len(same) > 1:
            photos = [d for p, _f, d, ok in same if ok and _ext(p) in IMG_EXTS]
            new = None
            if not reliable:
                new = (photos or [d for _p, _f, d, ok in same if ok]
                       or [min(d for _p, _f, d, _ok in same)])[0]
                reliable = any(ok for _p, _f, _d, ok in same)
            elif photos and _ext(full) in VIDEO_EXTS:
                # 라이브 포토: 사진은 찍은 곳의 시각, 동영상은 세계 표준시라
                # 해외에서 찍으면 최대 하루 어긋난다
                if abs((photos[0] - dt).total_seconds()) <= 86400:
                    new = photos[0]
            if new is not None:
                dt, folder = new, date_folder_name(new, fmt)
        out.append((full, folder, dt, reliable))
    return out


def build_move_groups(plan, root):
    """이동 계획을 묶음 목록으로. 이미 제자리에 있는 파일은 뺀다."""
    groups = {}
    owner = {}      # (폴더, 이름) → (우선순위, 묶음 키): 보정 정보가 따라갈 파일
    by_name = {}    # (폴더, 전체 파일명) → 묶음 키: IMG_1.CR3.xmp 형식용
    dirs = {}
    for src, folder, dt, reliable in plan:
        d, name = os.path.split(os.path.abspath(src))
        stem = os.path.splitext(name)[0]
        dst_dir = os.path.join(root, *folder.split("/"))
        nd = _norm(d)
        dirs[nd] = d
        key = (nd, stem.lower(), _norm(dst_dir))
        ext = _ext(name)
        rank = 0 if ext in RAW_EXTS else 1 if ext in REG_IMG_EXTS else 2
        if rank < owner.get(key[:2], (9, None))[0]:
            owner[key[:2]] = (rank, key)
        by_name[(nd, name.lower())] = key
        if key[2] == nd:
            continue
        g = groups.get(key)
        if g is None:
            g = groups[key] = MoveGroup(d, stem, dst_dir)
        g.media.append(src)
        if reliable and g.dt is None:
            g.dt = dt
    for nd, d in dirs.items():
        try:
            names = os.listdir(d)
        except OSError:
            continue
        for name in names:
            if _ext(name) not in SIDECAR_EXTS:
                continue
            base = os.path.splitext(name)[0].lower()
            key = by_name.get((nd, base)) or owner.get((nd, base), (9, None))[1]
            if key in groups:
                groups[key].sidecars.append(os.path.join(d, name))
    return list(groups.values())


def is_same_shot(dt, folder, names, known=()):
    """folder에 있는 names가 dt에 찍은 그 사진인가 (RAW와 JPG를 따로 모아 둔
    경우 등). 확실할 때만 True. known = {경로: 이미 아는 촬영일}."""
    imgs = [n for n in names if _ext(n) in IMG_EXTS]
    if dt is None or not imgs:
        return False
    for n in imgs:
        p = os.path.join(folder, n)
        other = known[_norm(p)] if _norm(p) in known else None
        if other is None:
            try:
                other, ok = capture_date_ex(p)
            except (OSError, ValueError, OverflowError):
                return False
            if not ok:
                return False
        if abs((other - dt).total_seconds()) > 2:
            return False
    return True


def numbered_name(path, stem, n):
    """IMG_1.CR3.xmp, 'IMG_1', 2 → 'IMG_1 (2).CR3.xmp' (n이 0이면 그대로)."""
    name = os.path.basename(path)
    k = len(stem)
    return name[:k] + (f" ({n})" if n else "") + name[k:]


def move_set(pairs):
    """여러 파일을 한꺼번에 옮긴다. 하나라도 실패하면 모두 제자리로 되돌린다.

    (옮겨진 목록, 실패한 파일, 오류)를 돌려준다. 성공하면 오류는 None.
    """
    done, cur = [], None
    try:
        for cur, dst in pairs:
            safe_move(cur, dst)
            done.append((cur, dst))
        return done, None, None
    except Exception as e:
        for src, dst in reversed(done[:]):
            try:
                safe_move(dst, src)
                done.remove((src, dst))
            except OSError:
                pass                    # 못 되돌린 것은 이동 기록에 남긴다
        return done, cur, e


def resolve_move_conflicts(groups, ask):
    """목적지에 같은 이름 파일이 이미 있으면 ask(src, dst, 개수, 덮어쓰기가능)로 묻는다.

    덮어쓰면 남의 RAW·보정 정보와 짝이 되어 버리는 경우에는 덮어쓰기를 권하지
    않고, '모두 적용'으로 덮어쓰기를 골랐더라도 번호를 붙인다. ask는 (선택, 모두적용여부)를 돌려준다. 사용자가 취소하면 None, 아니면 groups.
    """
    pending = {_norm(p) for g in groups for p in g.files}   # 곧 자리를 비울 파일
    claimed = set()
    policy = None
    listing = {}

    def can_overwrite(g, hits):
        if not any(_ext(p) in IMG_EXTS for p in g.files):
            return True
        nd = _norm(g.dst_dir)
        if nd not in listing:
            by_stem = listing[nd] = defaultdict(list)
            for fn in os.listdir(g.dst_dir):
                if _ext(fn) in IMG_EXTS or _ext(fn) in SIDECAR_EXTS:
                    by_stem[os.path.splitext(fn)[0].lower()].append(fn)
        names = listing[nd][g.stem.lower()]
        gone = {os.path.basename(t).lower() for _p, t in hits}
        return (all(n.lower() in gone for n in names)
                or is_same_shot(g.dt, g.dst_dir, names))

    for g in groups:
        targets = [(p, g.target(p)) for p in g.files]
        keys = {_norm(t) for _p, t in targets}
        if not keys & claimed:      # 함께 옮기는 다른 묶음과 겹치면 묻지 않고 번호
            hits = [(p, t) for p, t in targets
                    if os.path.exists(t) and _norm(t) not in pending]
            if hits:
                choice = policy
                if choice in (None, "overwrite") and not can_overwrite(g, hits):
                    choice = None if policy is None else "rename"
                    over_ok = False
                else:
                    over_ok = True
                if choice is None:
                    choice, apply_all = ask(hits[0][0], hits[0][1],
                                            len(g.files), over_ok)
                    if choice == "cancel":
                        return None
                    if apply_all:
                        policy = choice
                    if choice == "overwrite" and not over_ok:
                        choice = "rename"
                g.action = choice
                if choice == "overwrite":
                    g.overwrite = [t for _p, t in hits]
        if g.action != "skip":
            claimed |= keys
    return groups


def run_move_groups(groups, progress, should_stop, fraction):
    """묶음 단위로 옮긴다. 한 파일이라도 실패하면 그 묶음은 제자리로 되돌린다."""
    res = {"moved": 0, "sidecars": 0, "skipped": 0, "failed": [], "moves": [],
           "stopped": False,
           # 되돌릴 때 쓰는 기록: 파일별 묶음 이름, 원래 자리에 남은 같은 이름 파일
           "stems": {}, "stayed": set()}
    last_n = {}     # (목적지, 이름) → 마지막에 붙인 번호 (처음부터 다시 세지 않게)
    index = {}      # 목적지 폴더 → {이름(확장자 제외): {파일명}}
    known = {}      # 이번에 옮긴 파일 → 촬영일
    made = set()    # 이번에 옮겨 놓은 파일 (덮어쓰기 대상에서 제외)

    def names_in(d):
        nd = _norm(d)
        if nd not in index:
            idx = index[nd] = defaultdict(set)
            try:
                for fn in os.listdir(d):
                    idx[os.path.splitext(fn)[0].lower()].add(fn)
            except OSError:
                pass
        return index[nd]

    def note(path, add):
        nd = _norm(os.path.dirname(path))
        if nd in index:
            fn = os.path.basename(path)
            s = index[nd][os.path.splitext(fn)[0].lower()]
            (s.add if add else s.discard)(fn)

    def is_free(g, files, n):
        if any(os.path.lexists(g.target(p, n)) for p in files):
            return False
        if g.action == "overwrite" and n == 0:
            return True         # 이름을 그대로 쓰기로 사용자가 골랐다
        if not any(_ext(p) in IMG_EXTS for p in files):
            return True
        # 다른 사진과 이름이 같아지면 가짜 RAW+JPG 짝이 생긴다 → 번호를 붙인다
        stem = g.stem.lower() + (f" ({n})" if n else "")
        others = [x for x in names_in(g.dst_dir).get(stem, ())
                  if _ext(x) in IMG_EXTS or _ext(x) in SIDECAR_EXTS]
        return not others or is_same_shot(g.dt, g.dst_dir, others, known)

    def move_group(g):
        media = set(g.media)
        files = []
        for p in g.files:
            if os.path.exists(p):
                files.append(p)
            elif p in media:
                res["failed"].append(f"{os.path.basename(p)}: " + L(
                    "파일이 없어졌습니다", "the file is no longer there"))
        if not any(p in media for p in files):
            return
        if g.action == "skip":
            res["skipped"] += sum(p in media for p in files)
            return
        cur = files[0]
        try:
            for cur in files:
                os.rename(cur, cur)     # 사용 중이면 여기서 실패 (아직 바뀐 것 없음)
            os.makedirs(g.dst_dir, exist_ok=True)
            for cur in g.overwrite:
                if os.path.exists(cur) and _norm(cur) not in made:
                    recycle(cur)
                    note(cur, False)
        except Exception as e:
            res["failed"].append(f"{os.path.basename(cur)}: {e}")
            return
        key = (_norm(g.dst_dir), g.stem.lower())
        n = 0
        if g.action == "rename" or not is_free(g, files, 0):
            n = last_n.get(key, 1) + 1
            while not is_free(g, files, n):
                n += 1
            last_n[key] = n
        done, cur, err = move_set([(p, g.target(p, n)) for p in files])
        if err is not None:
            res["failed"].append(f"{os.path.basename(cur)}: {err}")
        for src, dst in done:
            note(src, False)
            note(dst, True)
            made.add(_norm(dst))
            if g.dt is not None:
                known[_norm(dst)] = g.dt
            res["moves"].append((src, dst))
            res["moved" if src in media else "sidecars"] += 1
            res["stems"][src] = g.stem
        if done:
            res["stayed"].update(
                _norm(os.path.join(g.src_dir, x))
                for x in names_in(g.src_dir).get(g.stem.lower(), ()))

    # 옮길 자리에 있는 파일도 곧 다른 곳으로 갈 예정이면 그 파일을 먼저 옮긴다
    waiting = defaultdict(int)
    for g in groups:
        if g.action != "skip":
            waiting[(_norm(g.src_dir), g.stem.lower())] += 1
    todo, total, count = list(groups), len(groups), 0
    force = False
    while todo:
        later = []
        for g in todo:
            if should_stop():
                res["stopped"] = True
                return res
            here = (_norm(g.src_dir), g.stem.lower())
            there = (_norm(g.dst_dir), g.stem.lower())
            if g.action != "skip" and waiting[there] and not force:
                later.append(g)
                continue
            force = False       # 서로 자리를 바꾸는 경우 하나만 먼저(번호 붙여) 푼다
            move_group(g)
            if g.action != "skip":
                waiting[here] -= 1
            count += 1
            if count % 10 == 0 or count == total:
                progress(L(f"이동 중…  {count}/{total}", f"Moving…  {count}/{total}"))
                fraction(count, total)
        force = len(later) == len(todo)
        todo = later
    return res


def run_undo(root, moves, info, progress, should_stop, fraction):
    """이동 기록을 거꾸로 되돌린다. 짝은 한 묶음으로 같은 번호를 쓴다."""
    res = {"root": root, "restored": 0, "failed": [], "renamed": [], "left": [],
           "stopped": False, "dirs": set(), "info": info}
    if not os.path.isdir(root):     # 드라이브가 빠졌을 때 기록까지 잃지 않게
        res["failed"].append(L(f"폴더를 찾을 수 없습니다: {root}",
                               f"The folder was not found: {root}"))
        res["left"], res["stopped"] = list(moves), True
        return res
    stems, home = info["stems"], info["stayed"]   # home = 원래부터 거기 있던 짝
    sets = {}
    for src, dst in reversed(moves):
        stem = stems.get(src) or os.path.splitext(os.path.basename(src))[0]
        sets.setdefault((_norm(os.path.dirname(src)), stem.lower()),
                        (stem, []))[1].append((src, dst))

    def is_free(folder, stem, items, n):
        if any(os.path.lexists(os.path.join(folder, numbered_name(s, stem, n)))
               for s, _d in items):
            return False
        if not any(_ext(s) in IMG_EXTS for s, _d in items):
            return True
        want = (stem + (f" ({n})" if n else "")).lower()
        try:
            names = os.listdir(folder)
        except OSError:
            return True
        return not any(
            os.path.splitext(x)[0].lower() == want
            and (_ext(x) in IMG_EXTS or _ext(x) in SIDECAR_EXTS)
            and _norm(os.path.join(folder, x)) not in home for x in names)

    left = []       # 되돌리지 못한 (src, dst) — 재시도용
    todo = list(sets.values())
    total = len(todo)
    for i, (stem, items) in enumerate(todo, 1):
        if should_stop():
            res["stopped"] = True
            for _stem, rest in todo[i - 1:]:
                left.extend(rest)
            break
        here = [(s, d) for s, d in items if os.path.exists(d)]
        for _s, d in items:
            if not os.path.exists(d):       # 복구 불가 — 기록에서 제외
                res["failed"].append(f"{os.path.basename(d)}: " + L(
                    "파일이 그 위치에 없음", "the file is no longer there"))
        if here:
            folder = os.path.dirname(here[0][0])
            cur = here[0][1]
            try:
                for _s, cur in here:
                    os.rename(cur, cur)     # 사용 중이면 여기서 실패
                os.makedirs(folder, exist_ok=True)
                n = 0
                while not is_free(folder, stem, here, n):
                    n = n + 1 if n else 2
                done, cur, err = move_set(
                    [(d, os.path.join(folder, numbered_name(s, stem, n)))
                     for s, d in here])
            except Exception as e:
                done, err = [], e
            if err is not None:
                res["failed"].append(f"{os.path.basename(cur)}: {err}")
            ok = dict(done)
            for s, d in here:
                if d not in ok:
                    left.append((s, d))
                    continue
                res["restored"] += 1
                res["dirs"].add(os.path.dirname(d))
                if n:
                    res["renamed"].append(os.path.basename(ok[d]))
                else:       # 번호가 붙은 것은 제 이름이 아니므로 짝으로 치지 않는다
                    home.add(_norm(ok[d]))
        if i % 10 == 0 or i == total:
            progress(L(f"되돌리는 중…  {i}/{total}", f"Putting back…  {i}/{total}"))
            fraction(i, total)
    res["left"] = list(reversed(left))
    return res


# ============================================================================
#  썸네일 백그라운드 로더
# ============================================================================
class ThumbWorker(QThread):
    thumb_ready = Signal(int, object)   # (row, jpeg_bytes)
    thumb_failed = Signal(int, str)     # (row, 오류문자열)
    progress = Signal(int, int)         # (done, total)

    def __init__(self, items):
        super().__init__()
        self.items = items              # [(row, path)]
        self._stop = False
        self._proc = None               # 실행 중인 ffmpeg

    def stop(self):
        self._stop = True
        self._kill_proc()

    def _kill_proc(self):
        proc = self._proc
        if proc is not None and proc.poll() is None:
            try:
                proc.kill()
            except OSError:
                pass

    def _on_proc(self, proc):
        self._proc = proc
        if self._stop:
            self._kill_proc()

    def run(self):
        total = len(self.items)
        for i, (row, path) in enumerate(self.items, 1):
            if self._stop:
                return
            data, err = load_thumb_bytes(path, on_proc=self._on_proc)
            if data:
                self.thumb_ready.emit(row, data)
            else:
                self.thumb_failed.emit(row, err or L("알 수 없는 오류", "Unknown error"))
            self.progress.emit(i, total)


class ScanWorker(QThread):
    """무거운 폴더 스캔/분석을 백그라운드에서 실행 (UI 멈춤 방지).

    fn(progress, should_stop, fraction) 형태의 함수를 받아 실행한다.
      - progress(msg): 진행 상황 문자열을 UI로 전달
      - should_stop(): True면 중단 요청됨
      - fraction(done, total): 수치 진행률 (총량을 알 때만 호출)
    작업 결과는 done(result) 시그널로, 오류는 failed(msg)로 전달.
    """
    progress = Signal(str)
    fraction = Signal(int, int)   # (done, total)
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, fn):
        super().__init__()
        self._fn = fn
        self._stop = False

    def stop(self):
        self._stop = True

    def run(self):
        try:
            result = self._fn(self.progress.emit, lambda: self._stop,
                              self.fraction.emit)
            if not self._stop:
                self.done.emit(result)
        except Exception as e:
            if not self._stop:
                self.failed.emit(f"{type(e).__name__}: {e}")


class OpWorker(ScanWorker):
    """실행(이동/휴지통) 전용 워커.

    ScanWorker와 달리 중단(stop)되어도 부분 결과를 done으로 전달한다 —
    이미 이동/삭제된 파일 기록(실행 취소용)을 잃으면 안 되기 때문.
    """

    def run(self):
        try:
            result = self._fn(self.progress.emit, lambda: self._stop,
                              self.fraction.emit)
            self.done.emit(result)
        except Exception as e:
            self.failed.emit(f"{type(e).__name__}: {e}")


def make_progress_bar():
    """탭 하단에 놓는 진행률 바 (평소에는 숨김)."""
    bar = QProgressBar()
    bar.setFixedWidth(180)
    bar.setFixedHeight(14)
    bar.setTextVisible(True)
    bar.setFormat("%p%")
    bar.hide()
    return bar


def make_placeholder(text="?"):
    pm = QPixmap(THUMB_PX, THUMB_PX)
    pm.fill(QColor("#2b2f33"))
    return pm


def reveal_in_explorer(path):
    """파일이면 탐색기에서 위치를 열고 선택, 폴더면 그 폴더를 연다."""
    path = os.path.abspath(path)
    try:
        if sys.platform.startswith("win"):
            if os.path.isdir(path):
                os.startfile(path)  # noqa: 폴더 열기
            else:
                subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])
        elif sys.platform == "darwin":
            subprocess.Popen(["open", path] if os.path.isdir(path)
                             else ["open", "-R", path])
        else:  # Linux 등
            target = path if os.path.isdir(path) else os.path.dirname(path)
            subprocess.Popen(["xdg-open", target])
    except Exception:
        pass


def show_path_menu(widget, global_pos, path):
    """우클릭 메뉴: 탐색기에서 열기 + 경로 복사."""
    menu = QMenu(widget)
    is_dir = os.path.isdir(path)
    act_open = menu.addAction(L("탐색기에서 폴더 열기", "Open folder in Explorer") if is_dir else L("탐색기에서 위치 열기", "Show in Explorer"))
    act_open.triggered.connect(lambda: reveal_in_explorer(path))
    act_copy = menu.addAction(L("경로 복사", "Copy path"))
    act_copy.triggered.connect(
        lambda: QApplication.clipboard().setText(os.path.abspath(path)))
    menu.exec(global_pos)


class PathLabel(QLabel):
    """우클릭 시 경로 메뉴를 여는 라벨 (폴더 구역 헤더용)."""

    def __init__(self, path, text):
        super().__init__(text)
        self.path = path

    def contextMenuEvent(self, e):
        show_path_menu(self, e.globalPos(), self.path)


class PathCheckBox(QCheckBox):
    """우클릭 시 경로 메뉴를 여는 체크박스 (D 폴더 헤더용)."""

    def __init__(self, text, path):
        super().__init__(text)
        self.path = path

    def contextMenuEvent(self, e):
        show_path_menu(self, e.globalPos(), self.path)


# ============================================================================
#  썸네일 자동 줄바꿈 레이아웃 + 썸네일 위젯
# ============================================================================
class FlowLayout(QLayout):
    """폭에 맞춰 위젯을 좌->우, 줄바꿈하며 배치하는 레이아웃."""

    def __init__(self, parent=None, margin=0, spacing=8):
        super().__init__(parent)
        if parent is not None:
            self.setContentsMargins(margin, margin, margin, margin)
        self.setSpacing(spacing)
        self._items = []

    def addItem(self, item):
        self._items.append(item)

    def count(self):
        return len(self._items)

    def itemAt(self, i):
        return self._items[i] if 0 <= i < len(self._items) else None

    def takeAt(self, i):
        return self._items.pop(i) if 0 <= i < len(self._items) else None

    def expandingDirections(self):
        return Qt.Orientation(0)

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width):
        return self._do_layout(QRect(0, 0, width, 0), True)

    def setGeometry(self, rect):
        super().setGeometry(rect)
        self._do_layout(rect, False)

    def sizeHint(self):
        return self.minimumSize()

    def minimumSize(self):
        size = QSize()
        for item in self._items:
            size = size.expandedTo(item.minimumSize())
        m = self.contentsMargins()
        size += QSize(m.left() + m.right(), m.top() + m.bottom())
        return size

    def _do_layout(self, rect, test_only):
        x, y, line_height = rect.x(), rect.y(), 0
        sp = self.spacing()
        for item in self._items:
            w = item.sizeHint().width()
            h = item.sizeHint().height()
            next_x = x + w + sp
            if next_x - sp > rect.right() and line_height > 0:
                x = rect.x()
                y = y + line_height + sp
                next_x = x + w + sp
                line_height = 0
            if not test_only:
                item.setGeometry(QRect(QPoint(x, y), item.sizeHint()))
            x = next_x
            line_height = max(line_height, h)
        return y + line_height - rect.y()


def set_thumb_error_icon(lbl, msg):
    """실패 원인에 맞는 아이콘: 온라인 전용(클라우드) 파일은 ☁, 그 외 오류는 ⚠."""
    if msg.startswith(CLOUD_ERRS):
        lbl.setText("☁")
        lbl.setStyleSheet("border:0; color:#5b9bd5; font-size:30px;")
    else:
        lbl.setText("⚠")
        lbl.setStyleSheet("border:0; color:#c66; font-size:28px;")


class ThumbWidget(QFrame):
    """이미지 + 체크박스(파일명) 한 칸."""

    def __init__(self, path):
        super().__init__()
        self.path = path
        self.setObjectName("card")
        self.setFixedSize(THUMB_PX + 16, THUMB_PX + 46)
        v = QVBoxLayout(self)
        v.setContentsMargins(6, 6, 6, 4)
        v.setSpacing(3)
        self.img = QLabel()
        self.img.setFixedSize(THUMB_PX, THUMB_PX)
        self.img.setAlignment(Qt.AlignCenter)
        self.img.setPixmap(make_placeholder())
        name = os.path.basename(path)
        disp = name if len(name) <= 22 else name[:10] + "…" + name[-10:]
        self.chk = QCheckBox(disp)
        self.chk.setChecked(True)
        self.chk.setToolTip(path)
        v.addWidget(self.img, 0, Qt.AlignHCenter)
        v.addWidget(self.chk)

    def set_pixmap(self, pm):
        self.img.setPixmap(pm)

    def set_error(self, msg):
        set_thumb_error_icon(self.img, msg)
        self.setToolTip(L(f"썸네일 실패: {msg}", f"Thumbnail failed: {msg}"))

    def contextMenuEvent(self, e):
        show_path_menu(self, e.globalPos(), self.path)

    def is_checked(self):
        return self.chk.isChecked()

    def set_checked(self, b):
        self.chk.setChecked(b)


class PreviewThumb(QFrame):
    """미리보기 전용 칸: 이미지 + 파일명 (체크박스 없음)."""

    def __init__(self, path):
        super().__init__()
        self.path = path
        self.setObjectName("preview")
        self.setFixedSize(THUMB_PX + 16, THUMB_PX + 30)
        v = QVBoxLayout(self)
        v.setContentsMargins(6, 6, 6, 3)
        v.setSpacing(2)
        self.img = QLabel()
        self.img.setFixedSize(THUMB_PX, THUMB_PX)
        self.img.setAlignment(Qt.AlignCenter)
        self.img.setPixmap(make_placeholder())
        name = os.path.basename(path)
        disp = name if len(name) <= 22 else name[:10] + "…" + name[-10:]
        self.lbl = QLabel(disp)
        self.lbl.setObjectName("caption")
        self.lbl.setAlignment(Qt.AlignHCenter)
        self.lbl.setToolTip(path)
        v.addWidget(self.img, 0, Qt.AlignHCenter)
        v.addWidget(self.lbl)

    def set_pixmap(self, pm):
        self.img.setPixmap(pm)

    def set_error(self, msg):
        set_thumb_error_icon(self.img, msg)
        self.setToolTip(L(f"썸네일 실패: {msg}\n{self.path}",
            f"Thumbnail failed: {msg}\n{self.path}"))

    def contextMenuEvent(self, e):
        show_path_menu(self, e.globalPos(), self.path)


class DatedThumb(QFrame):
    """미리보기 + 파일명 + 촬영일 캡션. reliable=False면 수정일 대체 표시."""

    def __init__(self, path, date_str, reliable=True):
        super().__init__()
        self.path = path
        self.setObjectName("preview")
        self.setFixedSize(THUMB_PX + 16, THUMB_PX + 48)
        v = QVBoxLayout(self)
        v.setContentsMargins(6, 6, 6, 4)
        v.setSpacing(1)
        self.img = QLabel()
        self.img.setFixedSize(THUMB_PX, THUMB_PX)
        self.img.setAlignment(Qt.AlignCenter)
        self.img.setPixmap(make_placeholder())
        name = os.path.basename(path)
        disp = name if len(name) <= 24 else name[:11] + "…" + name[-11:]
        self.lbl = QLabel(disp)
        self.lbl.setObjectName("caption")
        self.lbl.setAlignment(Qt.AlignHCenter)
        self.lbl.setToolTip(path)
        self.date = QLabel(date_str if reliable else L(f"{date_str} (수정일)", f"{date_str} (modified)"))
        self.date.setObjectName("captionDate" if reliable else "captionDateWarn")
        if not reliable:
            self.date.setToolTip(
                L("촬영일 정보가 없어 파일 수정시각을 사용했습니다.\n"
                "다른 곳에서 복사한 파일은 실제 촬영일과 다를 수 있습니다.",
                    "No capture date was found, so the file\'s modified time is used.\n"
                "For files copied from elsewhere it may differ from the real capture date."))
        self.date.setAlignment(Qt.AlignHCenter)
        v.addWidget(self.img, 0, Qt.AlignHCenter)
        v.addWidget(self.lbl)
        v.addWidget(self.date)

    def set_pixmap(self, pm):
        self.img.setPixmap(pm)

    def set_error(self, msg):
        set_thumb_error_icon(self.img, msg)
        self.setToolTip(L(f"썸네일 실패: {msg}\n{self.path}",
            f"Thumbnail failed: {msg}\n{self.path}"))

    def contextMenuEvent(self, e):
        show_path_menu(self, e.globalPos(), self.path)


def clear_layout(layout):
    while layout.count():
        item = layout.takeAt(0)
        w = item.widget()
        if w is not None:
            w.setParent(None)
            w.deleteLater()


def list_files(folder):
    """폴더 안(하위 포함) 모든 파일 경로를 정렬해 반환."""
    out = []
    for dp, dn, fns in os.walk(folder):
        for fn in sorted(fns, key=str.lower):
            out.append(os.path.join(dp, fn))
    return out


class WorkerSlotsMixin:
    """탭 공통: 백그라운드 워커 신호를 받을 때 '지난 워커'의 신호를 걸러낸다.

    신호는 대기열을 거쳐 늦게 도착하므로, 취소했거나 새 작업으로 바뀐 뒤에도
    예전 워커의 신호가 들어올 수 있다 (상태줄이 '취소됨'에서 다시 '검색 중'으로
    바뀌거나, 엉뚱한 칸에 썸네일이 들어가는 원인).
    """

    def _on_worker_msg(self, msg):
        wk = self.sender()
        if not getattr(self, "_busy", False) or getattr(wk, "_stop", False):
            return
        self.lbl_status.setText(msg)

    def _is_current_thumb_signal(self):
        return self.worker is not None and self.sender() is self.worker

    def _is_stale_result(self):
        """취소했거나 새 스캔으로 바뀐 뒤 늦게 도착한 결과인가."""
        wk = self.sender()
        if wk is None or wk is self.op_worker:
            return False
        return wk is not self.scan_worker or wk._stop

    def _stop_thumbs(self):
        """썸네일 로딩을 멈춘다 — 읽는 중인 파일은 이동/삭제가 실패하므로
        파일을 건드리는 작업 전에 반드시 호출."""
        if self.worker:
            self.worker.stop()
            self.worker.wait()
            self.worker = None      # 대기열에 남은 예전 신호는 무시된다
        self.bar.hide()

    def _cancel_scan(self):
        """진행 중인 스캔/분석을 버린다 (파일 작업 중이면 아무것도 안 함)."""
        if (not getattr(self, "_busy", False)
                or (self.op_worker and self.op_worker.isRunning())):
            return False
        if self.scan_worker:
            self.scan_worker.stop()
        self._set_busy(False)
        return True

    def _other_tabs(self):
        tabs = getattr(self.window(), "tabs", None)
        if tabs is None:
            return []
        return [tabs.widget(i) for i in range(tabs.count())
                if tabs.widget(i) is not self]

    def _blocked_by_other_tab(self, ops_only=False):
        """다른 탭이 작업 중이면 알리고 True. 같은 파일을 동시에 건드리지 않게."""
        for t in self._other_tabs():
            busy = getattr(t, "_busy", False)
            if ops_only:
                busy = busy and t.op_worker and t.op_worker.isRunning()
            if busy:
                QMessageBox.information(
                    self, L("안내", "Notice"),
                    L("다른 탭의 작업이 끝난 뒤에 실행하세요.",
                      "Please wait until the task in the other tab has finished."))
                return True
        return False

    def _stop_all_thumbs(self):
        for t in [self] + self._other_tabs():
            t._stop_thumbs()
            # 취소한 스캔도 읽던 파일 하나는 마저 읽는다 — 놓을 때까지 기다린다
            if t.scan_worker and t.scan_worker.isRunning():
                t.scan_worker.stop()
                t.scan_worker.wait()

    def _confirm_delete(self, paths, root, text):
        """삭제 확인. "bin"(휴지통) | "permanent"(영구 삭제 동의) | None(취소)."""
        where = L(f"위치: {root}", f"Location: {root}")
        if all(can_recycle(os.path.join(d, "x"))
               for d in {os.path.dirname(os.path.abspath(p)) for p in paths}):
            r = QMessageBox.question(
                self, L("확인", "Confirm"),
                text + "\n" + where + "\n\n"
                + L("휴지통으로 보냅니다. 계속할까요?",
                    "They will be sent to the Recycle Bin. Continue?"),
                QMessageBox.Yes | QMessageBox.No)
            return "bin" if r == QMessageBox.Yes else None
        r = QMessageBox.warning(
            self, L("영구 삭제 확인", "Confirm permanent deletion"),
            text + "\n" + where + "\n\n"
            + L("⚠ 이 위치(네트워크 폴더·USB·SD 카드 등)에는 휴지통이 없습니다.\n"
                "지우면 되살릴 수 없습니다. 영구 삭제할까요?",
                "⚠ This location (network folder, USB stick, SD card…) has no Recycle Bin.\n"
                "Deleted files cannot be restored. Delete permanently?"),
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        return "permanent" if r == QMessageBox.Yes else None


def deleted_message(res, what):
    """삭제 결과 문구 — 휴지통인지 영구 삭제인지 실제로 한 일을 말한다."""
    n = res["done"]
    if res["permanent"]:
        msg = L(f"{what} {n}개를 영구 삭제했습니다.", f"Permanently deleted {n} {what}.")
    else:
        msg = L(f"{what} {n}개를 휴지통으로 보냈습니다.",
                f"Sent {n} {what} to the Recycle Bin.")
    if res["stopped"]:
        msg = L("중단됨 — ", "Stopped — ") + msg
    return msg


# ============================================================================
#  탭 1 : 중복 컬링
# ============================================================================
class CullTab(WorkerSlotsMixin, QWidget):
    def __init__(self):
        super().__init__()
        self.folder = ""
        self.worker = None
        self.scan_worker = None
        self.op_worker = None       # 휴지통 작업 (백그라운드)
        self.on_folder_changed = None   # 탭 간 폴더 동기화 콜백

        top = QHBoxLayout()
        top.setSpacing(8)
        self.btn_pick = QPushButton(L("폴더 선택", "Choose folder"))
        self.lbl_path = QLabel(L("(폴더 미선택)", "(no folder selected)"))
        self.lbl_path.setObjectName("pathLabel")
        self.chk_recursive = QCheckBox(L("하위 폴더 포함", "Include subfolders"))
        self.chk_recursive.setChecked(True)
        self.btn_scan = QPushButton(L("스캔", "Scan"))
        self.btn_scan.setObjectName("primary")
        top.addWidget(self.btn_pick)
        top.addWidget(self.lbl_path, 1)
        top.addWidget(self.chk_recursive)
        top.addWidget(self.btn_scan)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.container = QWidget()
        self.container.setObjectName("canvas")
        self.vbox = QVBoxLayout(self.container)
        self.vbox.setContentsMargins(8, 8, 8, 8)
        self.vbox.setSpacing(6)
        self.vbox.addStretch(1)
        self.scroll.setWidget(self.container)
        self.thumb_widgets = []   # 모든 ThumbWidget (평면 목록)

        bottom = QHBoxLayout()
        bottom.setSpacing(8)
        self.btn_all = QPushButton(L("전체 선택", "Select all"))
        self.btn_none = QPushButton(L("전체 해제", "Select none"))
        self.bar = make_progress_bar()
        self.lbl_status = QLabel("")
        self.lbl_status.setObjectName("muted")
        self.btn_trash = QPushButton(L("선택 항목 휴지통으로", "Send selected to Recycle Bin"))
        self.btn_trash.setObjectName("danger")
        bottom.addWidget(self.btn_all)
        bottom.addWidget(self.btn_none)
        bottom.addWidget(self.bar)
        bottom.addWidget(self.lbl_status, 1)
        bottom.addWidget(self.btn_trash)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 12)
        layout.setSpacing(10)
        layout.addLayout(top)
        layout.addWidget(self.scroll, 1)
        layout.addLayout(bottom)

        self.btn_pick.clicked.connect(self.pick_folder)
        self.btn_scan.clicked.connect(self.scan)
        self.btn_all.clicked.connect(lambda: self.set_all(Qt.Checked))
        self.btn_none.clicked.connect(lambda: self.set_all(Qt.Unchecked))
        self.btn_trash.clicked.connect(self.send_trash)

        last = load_last_folder()
        if last and os.path.isdir(last):
            self.folder = last
            self.lbl_path.setText(last)

    def pick_folder(self):
        d = QFileDialog.getExistingDirectory(
            self, L("사진 폴더 선택", "Choose photo folder"), self.folder or load_last_folder())
        if d:
            self.set_folder(d)
            save_last_folder(d)
            if self.on_folder_changed:
                self.on_folder_changed(d, self)

    def set_folder(self, path):
        """폴더 경로 갱신 (다른 탭에서 선택 시 동기화용).

        다른 폴더로 바뀌면 지난 스캔 결과는 비우고, 진행 중인 스캔은 버린다 —
        남겨 두면 화면에 보이는 폴더와 실제로 지워지는 폴더가 달라진다.
        """
        changed = (os.path.normcase(os.path.abspath(path))
                   != os.path.normcase(os.path.abspath(self.folder or ".")))
        self.folder = path
        self.lbl_path.setText(path)
        if changed and self._cancel_scan():
            self.lbl_status.setText(L("폴더가 바뀌어 취소했습니다. 다시 스캔하세요.",
                                      "The folder has changed, so the scan was cancelled. Scan again."))
        elif changed and not getattr(self, "_busy", False) and self.thumb_widgets:
            self._clear_results()
            self.lbl_status.setText("")

    def _clear_results(self):
        self._stop_thumbs()
        while self.vbox.count() > 1:   # 마지막 stretch 제외
            item = self.vbox.takeAt(0)
            w = item.widget()
            if w is not None:
                w.setParent(None)
                w.deleteLater()
        self.thumb_widgets = []

    def _set_busy(self, busy):
        """스캔 중에는 스캔 버튼이 '취소' 버튼으로 바뀐다."""
        self._busy = busy
        self.btn_scan.setText(L("취소", "Cancel") if busy else L("스캔", "Scan"))
        self.btn_pick.setEnabled(not busy)
        self.btn_trash.setEnabled(not busy)
        if busy:
            self.bar.setRange(0, 0)   # 총량을 모를 땐 좌우로 움직이는 표시
            self.bar.show()
        else:
            self.bar.hide()

    def _on_fraction(self, done, total):
        if total > 0:
            self.bar.setRange(0, total)
            self.bar.setValue(done)

    def scan(self):
        if getattr(self, "_busy", False):   # 작업 중 → 취소
            if self.op_worker and self.op_worker.isRunning():
                self.op_worker.stop()       # 부분 결과는 done으로 도착
                self.lbl_status.setText(L("중단 중…", "Stopping…"))
            else:
                if self.scan_worker:
                    self.scan_worker.stop()
                self._set_busy(False)
                self.lbl_status.setText(L("취소됨", "Cancelled"))
            return
        if not self.folder:
            QMessageBox.warning(self, L("안내", "Notice"), L("폴더를 먼저 선택하세요.", "Choose a folder first."))
            return
        if self._blocked_by_other_tab(ops_only=True):
            return
        if self.scan_worker:
            self.scan_worker.stop()
            self.scan_worker.wait()
        self._clear_results()   # 썸네일 로딩 중지 + 기존 구역 제거

        # 무거운 폴더 순회는 백그라운드에서 (UI 멈춤 방지)
        self._set_busy(True)
        self.lbl_status.setText(L("스캔 준비 중…", "Preparing scan…"))
        folder = self.folder
        self._scan_root = folder   # 스캔 도중 폴더가 바뀌어도 표시는 이 기준
        self._status_suffix = ""
        recursive = self.chk_recursive.isChecked()

        def work(progress, should_stop, fraction):
            groups = scan_groups(folder, recursive, progress, should_stop)
            return cull_candidates(groups)

        self.scan_worker = ScanWorker(work)
        self.scan_worker.progress.connect(self._on_worker_msg)
        self.scan_worker.fraction.connect(self._on_fraction)
        self.scan_worker.done.connect(self._on_scan_done)
        self.scan_worker.failed.connect(self._on_scan_failed)
        self.scan_worker.start()

    def _on_scan_failed(self, msg):
        if self._is_stale_result():
            return
        self._set_busy(False)
        self.lbl_status.setText(L(f"스캔 오류: {msg}", f"Scan error: {msg}"))

    def _on_scan_done(self, cands):
        if self._is_stale_result():
            return
        self._set_busy(False)
        self._raws = dict(cands)    # 삭제 직전에 RAW가 아직 있는지 다시 본다
        self._status_suffix = ""
        if not cands:
            self.lbl_status.setText(L("삭제 후보가 없습니다.", "No files to delete were found.")
                                    + self._status_suffix)
            return

        # 표시 상한 (메모리/속도 보호 — ⚙ 설정에서 변경 가능)
        max_thumbs = get_max_thumbs()
        total_found = len(cands)
        if total_found > max_thumbs:
            cands = cands[:max_thumbs]
            self._status_suffix += (
                L(f" — 전체 {total_found}개 중 {max_thumbs}개만 표시",
                    f" — showing {max_thumbs} of {total_found}"))
            QMessageBox.information(
                self, L("안내", "Notice"),
                L(f"삭제 후보가 {total_found}개로 많아 앞의 {max_thumbs}개만 표시합니다.\n"
                f"표시된 항목을 처리한 뒤 다시 스캔하거나,\n"
                f"하위 폴더별로 나눠 스캔하세요.\n"
                f"(표시 상한은 ⚙ 설정에서 바꿀 수 있습니다)",
                    f"{total_found} candidates were found; only the first {max_thumbs} are shown.\n"
                f"Handle the ones shown and scan again,\n"
                f"or scan one subfolder at a time.\n"
                f"(The limit can be changed in ⚙ Settings)"))

        # 폴더별로 묶기
        by_folder = defaultdict(list)
        for path, raws in cands:
            by_folder[os.path.dirname(path)].append(path)

        worker_items = []
        insert_at = self.vbox.count() - 1  # stretch 앞에 삽입
        for folder in sorted(by_folder, key=str.lower):
            paths = sorted(by_folder[folder], key=str.lower)
            try:
                rel = os.path.relpath(folder, self._scan_root)
            except ValueError:
                rel = folder
            if rel == ".":
                rel = L("(최상위)", "(top level)")

            header = PathLabel(folder, L(f"📁  {rel}      {len(paths)}개",
                f"📁  {rel}      {len(paths)} files"))
            header.setObjectName("sectionHeader")
            self.vbox.insertWidget(insert_at, header)
            insert_at += 1

            section = QWidget()
            flow = FlowLayout(section, margin=4, spacing=8)
            for p in paths:
                tw = ThumbWidget(p)
                flow.addWidget(tw)
                worker_items.append((len(self.thumb_widgets), p))
                self.thumb_widgets.append(tw)
            self.vbox.insertWidget(insert_at, section)
            insert_at += 1

        self.lbl_status.setText(
            L(f"폴더 {len(by_folder)}곳 · 후보 {len(cands)}개 · 썸네일 로딩 중...",
                f"Folders: {len(by_folder)} · candidates: {len(cands)} · loading thumbnails..."))
        self.worker = ThumbWorker(worker_items)
        self.worker.thumb_ready.connect(self.on_thumb)
        self.worker.thumb_failed.connect(self.on_thumb_failed)
        self.worker.progress.connect(self.on_progress)
        self.worker.start()

    def on_thumb(self, idx, data):
        if not self._is_current_thumb_signal():
            return
        if 0 <= idx < len(self.thumb_widgets):
            pm = QPixmap()
            pm.loadFromData(data)
            self.thumb_widgets[idx].set_pixmap(pm)

    def on_thumb_failed(self, idx, msg):
        if not self._is_current_thumb_signal():
            return
        if 0 <= idx < len(self.thumb_widgets):
            self.thumb_widgets[idx].set_error(msg)

    def _show_ready_status(self):
        total = len(self.thumb_widgets)
        self.lbl_status.setText(
            L(f"후보 {total}개 (체크된 항목이 삭제 대상)",
                f"Candidates: {total} (ticked items will be deleted)")
            + getattr(self, "_status_suffix", ""))

    def _stop_thumbs(self):
        loading = self.worker is not None and self.worker.isRunning()
        super()._stop_thumbs()
        if loading and self.thumb_widgets:
            self._show_ready_status()

    def on_progress(self, done, total):
        if not self._is_current_thumb_signal():
            return
        if done >= total:
            self.bar.hide()
            self._show_ready_status()
        else:
            self.bar.setRange(0, total)
            self.bar.setValue(done)
            self.bar.show()
            self.lbl_status.setText(L(f"썸네일 로딩 {done}/{total}", f"Loading thumbnails {done}/{total}"))

    def set_all(self, state):
        checked = (state == Qt.Checked)
        for tw in self.thumb_widgets:
            tw.set_checked(checked)

    def checked_paths(self):
        return [tw.path for tw in self.thumb_widgets if tw.is_checked()]

    def send_trash(self):
        paths = self.checked_paths()
        if not paths:
            QMessageBox.information(self, L("안내", "Notice"), L("체크된 항목이 없습니다.", "Nothing is ticked."))
            return
        if send2trash is None:
            QMessageBox.critical(self, L("오류", "Error"),
                                 L("send2trash 가 설치되어 있지 않습니다.\n"
                                 "pip install send2trash",
                                     "send2trash is not installed.\npip install send2trash"))
            return
        if self._blocked_by_other_tab():
            return
        how = self._confirm_delete(paths, self._scan_root, L(
            f"{len(paths)}개 파일을 지웁니다.", f"{len(paths)} files will be deleted."))
        if how is None:
            return
        permanent = how == "permanent"
        raws = {p: self._raws.get(p, []) for p in paths}

        # 휴지통 보내기는 파일당 시간이 걸리므로 백그라운드에서 (취소 가능)
        self._stop_all_thumbs()
        self._set_busy(True)

        def work(progress, should_stop, fraction):
            done, failed = 0, []
            total = len(paths)
            for i, p in enumerate(paths, 1):
                if should_stop():
                    return {"done": done, "failed": failed, "stopped": True,
                            "permanent": permanent}
                try:
                    if not any(os.path.exists(r) for r in raws[p]):
                        raise OSError(L("RAW 짝이 없어져서 남겨 두었습니다",
                                        "kept, because its RAW file is gone"))
                    delete_item(p, permanent)
                    done += 1
                except Exception as e:
                    failed.append(f"{os.path.basename(p)}: {e}")
                if i % 5 == 0 or i == total:
                    progress(L(f"지우는 중…  {i}/{total}",
                        f"Deleting…  {i}/{total}"))
                    fraction(i, total)
            return {"done": done, "failed": failed, "stopped": False,
                    "permanent": permanent}

        self.op_worker = OpWorker(work)
        self.op_worker.progress.connect(self._on_worker_msg)
        self.op_worker.fraction.connect(self._on_fraction)
        self.op_worker.done.connect(self._on_trash_done)
        self.op_worker.failed.connect(self._on_scan_failed)
        self.op_worker.start()

    def _on_trash_done(self, res):
        self._set_busy(False)
        if getattr(self.window(), "_closing", False):
            return
        self.scan()  # 새로고침
        msg = deleted_message(res, L("파일", "files"))
        if res["failed"]:
            msg += L(f"\n실패 {len(res['failed'])}개:\n",
                f"\nFailed: {len(res['failed'])}\n") + "\n".join(res["failed"][:20])
        QMessageBox.information(self, L("완료", "Done"), msg)


# ============================================================================
#  탭 2 : 촬영일 정리
# ============================================================================
class DateTab(WorkerSlotsMixin, QWidget):
    def __init__(self):
        super().__init__()
        self.folder = ""
        self.worker = None
        self.scan_worker = None
        self.op_worker = None   # 이동/되돌리기 작업 (백그라운드)
        self.on_folder_changed = None   # 탭 간 폴더 동기화 콜백
        self.plan = []          # [(src_path, target_folder, datetime, reliable)]
        self.n_cloud = 0        # 온라인 전용이라 뺀 파일 수
        self.plan_root = ""     # plan을 분석한 폴더 — 이동은 항상 이 폴더 기준
        self.previews = []      # 모든 DatedThumb
        self.sort_mode = "name"  # "name" | "date"
        self.undo_stack = []    # [(root, [(src, dst), ...])] — 이동 기록 (실행 취소용)

        top = QHBoxLayout()
        top.setSpacing(8)
        self.btn_pick = QPushButton(L("폴더 선택", "Choose folder"))
        self.lbl_path = QLabel(L("(폴더 미선택)", "(no folder selected)"))
        self.lbl_path.setObjectName("pathLabel")
        self.chk_recursive = QCheckBox(L("하위 폴더 포함", "Include subfolders"))
        self.btn_scan = QPushButton(L("분석", "Analyze"))
        self.btn_scan.setObjectName("primary")
        top.addWidget(self.btn_pick)
        top.addWidget(self.lbl_path, 1)
        top.addWidget(self.chk_recursive)
        top.addWidget(self.btn_scan)

        # 정렬 토글 + 폴더 형식 선택
        sortbar = QHBoxLayout()
        sortbar.setSpacing(6)
        lbl_sort = QLabel(L("정렬", "Sort"))
        lbl_sort.setObjectName("muted")
        self.btn_sort_name = QPushButton(L("파일명순", "By name"))
        self.btn_sort_date = QPushButton(L("촬영일순", "By capture date"))
        lbl_fmt = QLabel(L("폴더 형식", "Folder format"))
        lbl_fmt.setObjectName("muted")
        self.cmb_format = QComboBox()
        for key, label, fmt in DATE_FORMATS:
            self.cmb_format.addItem(label, key)
        saved_key = load_date_format_key()
        idx = self.cmb_format.findData(saved_key)
        if idx >= 0:
            self.cmb_format.setCurrentIndex(idx)
        self.cmb_format.setToolTip(L("촬영일 폴더의 이름 형식을 선택합니다.\n"
                                   "YYYY/MM은 연도 폴더 아래 월 폴더로 중첩됩니다.",
            "Choose the name format of the date folders.\n"
                                   "YYYY/MM nests a month folder inside a year folder."))
        sortbar.addWidget(lbl_sort)
        sortbar.addWidget(self.btn_sort_name)
        sortbar.addWidget(self.btn_sort_date)
        sortbar.addSpacing(18)
        sortbar.addWidget(lbl_fmt)
        sortbar.addWidget(self.cmb_format)
        sortbar.addStretch(1)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.container = QWidget()
        self.container.setObjectName("canvas")
        self.vbox = QVBoxLayout(self.container)
        self.vbox.setContentsMargins(8, 8, 8, 8)
        self.vbox.setSpacing(6)
        self.vbox.addStretch(1)
        self.scroll.setWidget(self.container)

        bottom = QHBoxLayout()
        bottom.setSpacing(8)
        self.bar = make_progress_bar()
        bottom.addWidget(self.bar)
        self.lbl_status = QLabel("")
        self.lbl_status.setObjectName("muted")
        self.btn_undo = QPushButton(L("실행 취소 (되돌리기)", "Undo last move"))
        self.btn_undo.setEnabled(False)
        self.btn_undo.setToolTip(L("가장 최근 이동을 원래 위치로 되돌립니다.\n"
                                 "(프로그램을 켠 뒤 실행한 이동만 가능)",
            "Puts the most recent move back where it was.\n"
                                 "(Only moves made since the program was started)"))
        self.btn_run = QPushButton(L("실행 (날짜별 폴더로 이동)", "Run (move into date folders)"))
        self.btn_run.setObjectName("primary")
        bottom.addWidget(self.lbl_status, 1)
        bottom.addWidget(self.btn_undo)
        bottom.addWidget(self.btn_run)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 12)
        layout.setSpacing(10)
        layout.addLayout(top)
        layout.addLayout(sortbar)
        layout.addWidget(self.scroll, 1)
        layout.addLayout(bottom)

        self.btn_pick.clicked.connect(self.pick_folder)
        self.btn_scan.clicked.connect(self.analyze)
        self.btn_sort_name.clicked.connect(lambda: self.set_sort("name"))
        self.btn_sort_date.clicked.connect(lambda: self.set_sort("date"))
        self.cmb_format.currentIndexChanged.connect(self.on_format_changed)
        self.btn_run.clicked.connect(self.run_move)
        self.btn_undo.clicked.connect(self.undo_move)
        self._refresh_sort_buttons()

        last = load_last_folder()
        if last and os.path.isdir(last):
            self.folder = last
            self.lbl_path.setText(last)

    def pick_folder(self):
        d = QFileDialog.getExistingDirectory(
            self, L("정리할 폴더 선택", "Choose folder to sort"), self.folder or load_last_folder())
        if d:
            self.set_folder(d)
            save_last_folder(d)
            if self.on_folder_changed:
                self.on_folder_changed(d, self)

    def set_folder(self, path):
        """폴더 경로 갱신 (다른 탭에서 선택 시 동기화용).

        다른 폴더로 바뀌면 지난 분석 결과는 비운다 — 남겨 두면 예전 폴더의
        파일이 새 폴더 아래로 이동될 수 있다.
        """
        changed = _norm(path) != _norm(self.folder or ".")
        self.folder = path
        self.lbl_path.setText(path)
        if changed and self._cancel_scan():
            self.plan = []
            self.render_plan()
            self.lbl_status.setText(L("폴더가 바뀌어 취소했습니다. 다시 분석하세요.",
                "The folder has changed, so the analysis was cancelled. Analyze again."))
        elif (self.plan and not getattr(self, "_busy", False)
                and os.path.normcase(os.path.abspath(path))
                != os.path.normcase(os.path.abspath(self.plan_root))):
            self.plan = []
            self.render_plan()
            self.lbl_status.setText(L("폴더가 바뀌었습니다. 다시 분석하세요.",
                "The folder has changed. Analyze again."))

    def _refresh_sort_buttons(self):
        for btn, mode in ((self.btn_sort_name, "name"), (self.btn_sort_date, "date")):
            btn.setObjectName("primary" if self.sort_mode == mode else "")
            btn.style().unpolish(btn)
            btn.style().polish(btn)

    def set_sort(self, mode):
        if mode == self.sort_mode:
            return
        self.sort_mode = mode
        self._refresh_sort_buttons()
        if self.plan:
            self.render_plan()

    def current_format(self):
        """콤보박스에서 선택된 strftime 형식."""
        return date_format_by_key(self.cmb_format.currentData())

    def on_format_changed(self):
        """폴더 형식 변경 → 저장 후, 분석 결과가 있으면 폴더명만 다시 계산."""
        save_date_format_key(self.cmb_format.currentData())
        if self.plan:
            fmt = self.current_format()
            self.plan = [(src, date_folder_name(dt, fmt), dt, reliable)
                         for src, _f, dt, reliable in self.plan]
            self.render_plan()

    def _set_busy(self, busy):
        """분석 중에는 분석 버튼이 '취소' 버튼으로 바뀐다."""
        self._busy = busy
        self.btn_scan.setText(L("취소", "Cancel") if busy else L("분석", "Analyze"))
        self.btn_pick.setEnabled(not busy)
        self.btn_run.setEnabled(not busy)
        self.btn_sort_name.setEnabled(not busy)
        self.btn_sort_date.setEnabled(not busy)
        self.cmb_format.setEnabled(not busy)
        self.btn_undo.setEnabled(not busy and bool(self.undo_stack))
        if busy:
            self.bar.setRange(0, 0)
            self.bar.show()
        else:
            self.bar.hide()

    def _on_fraction(self, done, total):
        if total > 0:
            self.bar.setRange(0, total)
            self.bar.setValue(done)

    def analyze(self):
        if getattr(self, "_busy", False):   # 작업 중 → 취소
            if self.op_worker and self.op_worker.isRunning():
                self.op_worker.stop()       # 부분 결과는 done으로 도착
                self.lbl_status.setText(L("중단 중…", "Stopping…"))
            else:
                if self.scan_worker:
                    self.scan_worker.stop()
                self._set_busy(False)
                self.lbl_status.setText(L("취소됨", "Cancelled"))
            return
        if not self.folder:
            QMessageBox.warning(self, L("안내", "Notice"), L("폴더를 먼저 선택하세요.", "Choose a folder first."))
            return
        if self._blocked_by_other_tab(ops_only=True):
            return
        if self.scan_worker:
            self.scan_worker.stop()
            self.scan_worker.wait()
        self._stop_thumbs()

        # 촬영일 분석은 파일마다 EXIF를 읽어 느리므로 백그라운드에서 진행
        self._set_busy(True)
        self.lbl_status.setText(L("분석 준비 중…", "Preparing analysis…"))
        folder = self.folder
        recursive = self.chk_recursive.isChecked()
        fmt = self.current_format()

        def work(progress, should_stop, fraction):
            # 1) 대상 파일 목록 수집 (빠름) — 전체 개수를 먼저 파악
            files = []
            for dirpath, dirnames, filenames in os.walk(folder):
                if should_stop():
                    return None
                for fn in filenames:
                    ext = os.path.splitext(fn)[1].lower().lstrip(".")
                    if ext in MEDIA_EXTS:
                        files.append(os.path.join(dirpath, fn))
                if not recursive:
                    break
            total = len(files)
            # 2) 촬영일 읽기 (느림) — N/전체로 진행률 표시
            plan = []
            cloud = set()   # 온라인 전용 파일이 있는 (폴더, 이름) — 짝째 제외
            for i, full in enumerate(files, 1):
                if should_stop():
                    return None
                try:
                    dt, reliable = capture_date_ex(full)
                except CloudFileError:
                    dt = None
                    cloud.add(os.path.splitext(full)[0].lower())
                except (OSError, ValueError, OverflowError):
                    dt = None   # 분석 도중 사라졌거나 날짜를 읽을 수 없는 파일
                if dt is not None:
                    plan.append((full, date_folder_name(dt, fmt), dt, reliable))
                if i % 25 == 0 or i == total:
                    progress(L(f"촬영일 분석 중…  {i}/{total}",
                        f"Reading capture dates…  {i}/{total}"))
                    fraction(i, total)
            # 3) 같은 이름의 짝(RAW+JPG)은 한쪽 촬영일만 읽혀도 같은 날짜로
            n_cloud = sum(os.path.splitext(x)[0].lower() in cloud for x in files)
            fixed = pair_dates([e for e in plan
                                if os.path.splitext(e[0])[0].lower() not in cloud], fmt)
            return folder, fixed, n_cloud

        self.scan_worker = ScanWorker(work)
        self.scan_worker.progress.connect(self._on_worker_msg)
        self.scan_worker.fraction.connect(self._on_fraction)
        self.scan_worker.done.connect(self._on_analyze_done)
        self.scan_worker.failed.connect(self._on_analyze_failed)
        self.scan_worker.start()

    def _on_analyze_failed(self, msg):
        if self._is_stale_result():
            return
        self._set_busy(False)
        self.lbl_status.setText(L(f"분석 오류: {msg}", f"Analysis error: {msg}"))

    def _on_analyze_done(self, result):
        if self._is_stale_result():
            return
        self._set_busy(False)
        root, plan, self.n_cloud = result or (self.folder, [], 0)
        self.plan_root = root
        self.plan = plan or []
        self.render_plan()

    def render_plan(self):
        self._stop_thumbs()
        # 기존 구역 제거
        while self.vbox.count() > 1:
            item = self.vbox.takeAt(0)
            w = item.widget()
            if w is not None:
                w.setParent(None)
                w.deleteLater()
        self.previews = []

        n_cloud = L(f" · 온라인 전용 {self.n_cloud}개 제외 (내려받은 뒤 다시 분석)",
                        f" · {self.n_cloud} online-only files left out (download them, then analyze again)") if self.n_cloud else ""
        if not self.plan:
            self.lbl_status.setText(
                L("대상 파일이 없습니다.", "No files to sort were found.") + n_cloud)
            return

        # 대상 날짜 폴더별로 묶기
        by_folder = defaultdict(list)
        for src, folder, dt, reliable in self.plan:
            by_folder[folder].append((src, dt, reliable))

        # 정렬 키
        if self.sort_mode == "date":
            keyfn = lambda e: (e[1], os.path.basename(e[0]).lower())
        else:
            keyfn = lambda e: os.path.basename(e[0]).lower()

        worker_items = []
        max_thumbs = get_max_thumbs()   # 표시 상한 (⚙ 설정에서 변경 가능)
        shown = 0
        insert_at = self.vbox.count() - 1
        for folder in sorted(by_folder):           # 날짜 폴더 = 시간순
            if shown >= max_thumbs:
                break
            entries = sorted(by_folder[folder], key=keyfn)
            header = QLabel(L(f"🗓  {folder}      {len(entries)}개",
                f"🗓  {folder}      {len(entries)} files"))
            header.setObjectName("sectionHeader")
            self.vbox.insertWidget(insert_at, header)
            insert_at += 1

            section = QWidget()
            flow = FlowLayout(section, margin=4, spacing=8)
            for src, dt, reliable in entries[:max_thumbs - shown]:
                card = DatedThumb(src, dt.strftime("%Y-%m-%d %H:%M"), reliable)
                flow.addWidget(card)
                worker_items.append((len(self.previews), src))
                self.previews.append(card)
                shown += 1
            self.vbox.insertWidget(insert_at, section)
            insert_at += 1

        omitted = len(self.plan) - shown
        if omitted > 0:
            note = QLabel(L(f"⚠  미리보기는 {shown}개까지만 표시합니다 "
                          f"(나머지 {omitted}개 생략 — 이동은 전체 대상)",
                f"⚠  Only {shown} previews are shown "
                          f"({omitted} more omitted — all files will be moved)"))
            note.setObjectName("sectionHeader")
            self.vbox.insertWidget(insert_at, note)
            insert_at += 1

        n_mtime = sum(1 for _s, _f, _d, reliable in self.plan if not reliable)
        status = L(f"대상 {len(self.plan)}개 · 폴더 {len(by_folder)}곳",
            f"Files: {len(self.plan)} · folders: {len(by_folder)}")
        if n_mtime:
            status += L(f" · 촬영일 없음 {n_mtime}개 (수정일 기준)",
                f" · no capture date: {n_mtime} (modified date used)")
        if omitted > 0:
            status += L(f" · 미리보기 {shown}개만 표시", f" · showing {shown} previews only")
        self.lbl_status.setText(status + n_cloud)
        if worker_items:
            self.worker = ThumbWorker(worker_items)
            self.worker.thumb_ready.connect(self.on_thumb)
            self.worker.thumb_failed.connect(self.on_thumb_failed)
            self.worker.progress.connect(self.on_thumb_progress)
            self.worker.start()

    def on_thumb(self, idx, data):
        if not self._is_current_thumb_signal():
            return
        if 0 <= idx < len(self.previews):
            pm = QPixmap()
            pm.loadFromData(data)
            self.previews[idx].set_pixmap(pm)

    def on_thumb_failed(self, idx, msg):
        if not self._is_current_thumb_signal():
            return
        if 0 <= idx < len(self.previews):
            self.previews[idx].set_error(msg)

    def on_thumb_progress(self, done, total):
        if not self._is_current_thumb_signal():
            return
        if done >= total:
            self.bar.hide()
        else:
            self.bar.setRange(0, total)
            self.bar.setValue(done)
            self.bar.show()

    def _ask_conflict(self, src, dst, count=1, over_ok=True):
        """같은 이름 파일 충돌 시 처리 방법을 묻는다. (선택, 모두적용여부) 반환.

        선택: "overwrite" | "rename" | "skip" | "cancel"
        """
        def info(p):
            try:
                st = os.stat(p)
                mt = datetime.fromtimestamp(st.st_mtime)
                return f"{human_size(st.st_size)} · {mt:%Y-%m-%d %H:%M}"
            except OSError:
                return L("정보 없음", "no information")

        box = QMessageBox(self)
        box.setWindowTitle(L("같은 이름 파일 있음", "A file with the same name exists"))
        box.setIcon(QMessageBox.Question)
        box.setText(
            L(f"대상 폴더에 같은 이름의 파일이 이미 있습니다.\n\n"
            f"파일:  {os.path.basename(dst)}\n"
            f"  • 이동할 파일:  {info(src)}\n"
            f"  • 기존 파일:     {info(dst)}\n\n"
            f"어떻게 할까요?",
                f"A file with the same name already exists in the target folder.\n\n"
            f"File:  {os.path.basename(dst)}\n"
            f"  • File to move:  {info(src)}\n"
            f"  • Existing file:  {info(dst)}\n\n"
            f"What should be done?")
            + (L(f"\n\n(RAW·JPG·보정 정보 등 같은 이름의 파일 {count}개를 함께 처리합니다)",
                 f"\n\n(All {count} files of that name - RAW, JPG, edits - are handled together)")
               if count > 1 else "")
            + ("" if over_ok else
               L("\n\n그 자리에 다른 사진의 RAW나 보정 정보가 있어 덮어쓰기는 할 수 없습니다.",
                 "\n\nOverwriting is not offered: a RAW or edit file of another photo is there."))
            + ("" if can_recycle(dst) else
               L("\n\n이 위치에는 휴지통이 없어 덮어쓰기는 할 수 없습니다.",
                 "\n\nOverwriting is not offered: this location has no Recycle Bin.")))
        chk = QCheckBox(L("남은 충돌에 모두 적용", "Apply to all remaining conflicts"))
        box.setCheckBox(chk)
        b_over = (box.addButton(L("덮어쓰기", "Overwrite"), QMessageBox.DestructiveRole)
                  if over_ok and can_recycle(dst) else None)
        b_ren = box.addButton(L("이름 바꿔 이동", "Rename and move"), QMessageBox.AcceptRole)
        b_skip = box.addButton(L("건너뛰기", "Skip"), QMessageBox.ActionRole)
        box.addButton(L("취소 (중단)", "Cancel (stop)"), QMessageBox.RejectRole)
        box.setDefaultButton(b_ren)
        box.exec()
        clicked = box.clickedButton()
        if b_over is not None and clicked is b_over:
            choice = "overwrite"
        elif clicked is b_ren:
            choice = "rename"
        elif clicked is b_skip:
            choice = "skip"
        else:
            choice = "cancel"
        return choice, chk.isChecked()

    def run_move(self):
        if not self.plan:
            QMessageBox.information(self, L("안내", "Notice"), L("먼저 분석을 실행하세요.", "Run an analysis first."))
            return
        if self._blocked_by_other_tab():
            return
        root = self.plan_root
        groups = build_move_groups(self.plan, root)     # 이미 제자리인 파일은 빠진다
        n_media = sum(len(g.media) for g in groups)
        n_side = sum(len(g.sidecars) for g in groups)
        if not groups:
            QMessageBox.information(self, L("안내", "Notice"), L("이동할 파일이 없습니다.", "There are no files to move."))
            return
        side = L(f"함께 옮길 보정 정보 파일(.xmp 등): {n_side}개\n",
                 f"Edit files moved along (.xmp and so on): {n_side}\n") if n_side else ""
        r = QMessageBox.question(
            self, L("확인", "Confirm"),
            L(f"{n_media}개 파일을 촬영일 폴더로 이동합니다.\n{side}"
              f"위치: {root}\n계속할까요?",
              f"{n_media} files will be moved into capture-date folders.\n{side}"
              f"Location: {root}\nContinue?"),
            QMessageBox.Yes | QMessageBox.No)
        if r != QMessageBox.Yes:
            return
        # 충돌 질문은 이동 시작 전에 모두 처리
        if resolve_move_conflicts(groups, self._ask_conflict) is None:
            return

        # 실제 이동은 백그라운드에서 (창 멈춤 방지, 취소 가능)
        self._stop_all_thumbs()
        self._set_busy(True)

        def work(progress, should_stop, fraction):
            res = run_move_groups(groups, progress, should_stop, fraction)
            res["root"] = root
            return res

        self.op_worker = OpWorker(work)
        self.op_worker.progress.connect(self._on_worker_msg)
        self.op_worker.fraction.connect(self._on_fraction)
        self.op_worker.done.connect(self._on_move_done)
        self.op_worker.failed.connect(self._on_analyze_failed)
        self.op_worker.start()

    def _on_move_done(self, res):
        self._set_busy(False)
        moves = res["moves"]
        root = res["root"]
        if moves:
            self.undo_stack.append((root, moves, {"stems": res["stems"],
                                                  "stayed": res["stayed"]}))
            self.btn_undo.setEnabled(True)
        # 형식을 바꿔 재정리한 경우 등, 비게 된 '옛 날짜 폴더'를 정리
        cleaned = remove_empty_date_dirs(
            {os.path.dirname(s) for s, _d in moves}, root)
        if getattr(self.window(), "_closing", False):
            return
        self.plan = []      # 파일 위치가 바뀌었으니 지난 계획으로는 옮기지 않는다
        self.render_plan()
        self.analyze()
        if res["stopped"]:
            msg = L(f"중단됨 — {res['moved']}개만 이동했습니다.",
                f"Stopped — only {res['moved']} files were moved.")
        else:
            msg = L(f"{res['moved']}개 이동 완료.", f"Moved {res['moved']} files.")
        if res["sidecars"]:
            msg += L(f"\n보정 정보 파일(.xmp 등) {res['sidecars']}개도 함께 옮겼습니다.",
                f"\nEdit files moved along (.xmp and so on): {res['sidecars']}.")
        if res["skipped"]:
            msg += L(f"\n건너뜀 {res['skipped']}개.", f"\nSkipped: {res['skipped']}.")
        if cleaned:
            msg += L(f"\n비게 된 날짜 폴더 {cleaned}개 정리.",
                f"\nRemoved {cleaned} date folders that became empty.")
        if moves:
            msg += L("\n(잘못 이동했다면 [실행 취소] 버튼으로 되돌릴 수 있습니다)",
                "\n(If the move was a mistake, the [Undo last move] button puts the files back)")
        if res["failed"]:
            msg += (L(f"\n실패 {len(res['failed'])}개:\n",
                f"\nFailed: {len(res['failed'])}\n")
                    + "\n".join(res["failed"][:15]))
        QMessageBox.information(self, L("완료", "Done"), msg)

    def undo_move(self):
        """가장 최근 이동을 원래 위치로 되돌린다 (백그라운드, 취소 가능)."""
        if not self.undo_stack:
            QMessageBox.information(self, L("안내", "Notice"), L("되돌릴 이동 기록이 없습니다.", "There is no move to undo."))
            return
        if self._blocked_by_other_tab():
            return
        root, moves, info = self.undo_stack[-1]
        r = QMessageBox.question(
            self, L("실행 취소", "Undo"),
            L(f"가장 최근에 이동한 {len(moves)}개 파일을 원래 위치로 되돌립니다.\n계속할까요?",
                f"The {len(moves)} files moved most recently will be put back where they were.\nContinue?"),
            QMessageBox.Yes | QMessageBox.No)
        if r != QMessageBox.Yes:
            return
        self._stop_all_thumbs()
        self._set_busy(True)

        def work(progress, should_stop, fraction):
            return run_undo(root, moves, info, progress, should_stop, fraction)

        self.op_worker = OpWorker(work)
        self.op_worker.progress.connect(self._on_worker_msg)
        self.op_worker.fraction.connect(self._on_fraction)
        self.op_worker.done.connect(self._on_undo_done)
        self.op_worker.failed.connect(self._on_analyze_failed)
        self.op_worker.start()

    def _on_undo_done(self, res):
        self._set_busy(False)
        self.undo_stack.pop()
        if res["left"]:   # 못 되돌린 것들은 스택에 남겨 재시도 가능하게
            self.undo_stack.append((res["root"], res["left"], res["info"]))
        # 비게 된 날짜 폴더 정리 (날짜 이름 폴더만, root 안쪽에서만)
        remove_empty_date_dirs(res["dirs"], res["root"])
        if getattr(self.window(), "_closing", False):
            return
        self.plan = []      # 파일 위치가 바뀌었으니 지난 계획으로는 옮기지 않는다
        self.render_plan()
        self.analyze()
        msg = L(f"{res['restored']}개 파일을 원래 위치로 되돌렸습니다.",
            f"Put {res['restored']} files back where they were.")
        if res["renamed"]:
            msg += L(f"\n원래 자리에 같은 이름의 파일이 있어 번호를 붙인 것 {len(res['renamed'])}개:\n",
                f"\nNumbered, because a file of that name is in the original place: {len(res['renamed'])}\n") \
                + "\n".join(res["renamed"][:15])
        if res["left"]:
            msg += (L(f"\n남은 {len(res['left'])}개는 [실행 취소]를 다시 누르면 "
                    f"재시도합니다.",
                f"\nThe remaining {len(res['left'])} will be retried when you press "
                    f"[Undo last move] again."))
        if res["failed"]:
            msg += (L(f"\n실패 {len(res['failed'])}개:\n",
                f"\nFailed: {len(res['failed'])}\n")
                    + "\n".join(res["failed"][:15]))
        QMessageBox.information(self, L("실행 취소", "Undo"), msg)
        # 계속 실패하는 파일 때문에 그 이전 이동까지 못 되돌리는 일이 없게
        if res["left"] and not res["stopped"] and len(self.undo_stack) > 1:
            r = QMessageBox.question(
                self, L("실행 취소", "Undo"),
                L(f"되돌리지 못한 {len(res['left'])}개를 건너뛰고, 그 이전 이동을 되돌릴 수 있게 할까요?\n"
                  f"(건너뛴 파일은 지금 자리에 그대로 남습니다)",
                  f"Skip the {len(res['left'])} files that could not be put back, so that the earlier move can be undone?\n"
                  f"(Skipped files stay where they are now)"),
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            if r == QMessageBox.Yes:
                self.undo_stack.pop()


# ============================================================================
#  탭 3 : 폴더 통째 삭제 (D 폴더)
# ============================================================================
class FolderDeleteTab(WorkerSlotsMixin, QWidget):
    def __init__(self):
        super().__init__()
        self.root = ""
        self.worker = None
        self.scan_worker = None
        self.op_worker = None       # 휴지통 작업 (백그라운드)
        self.on_folder_changed = None   # 탭 간 폴더 동기화 콜백

        top = QHBoxLayout()
        top.setSpacing(8)
        self.btn_pick = QPushButton(L("폴더 선택", "Choose folder"))
        self.lbl_path = QLabel(L("(폴더 미선택)", "(no folder selected)"))
        self.lbl_path.setObjectName("pathLabel")
        lbl_marker_cap = QLabel(L("대상 폴더명:", "Folder name:"))
        lbl_marker_cap.setObjectName("muted")
        top.addWidget(lbl_marker_cap)
        self.ed_marker = QLineEdit(load_marker())
        self.ed_marker.setObjectName("markerEdit")
        self.ed_marker.setFixedWidth(90)
        self.ed_marker.setAlignment(Qt.AlignCenter)
        self.ed_marker.setPlaceholderText(MARKER_FOLDER)
        self.ed_marker.setToolTip(
            L("이 이름과 똑같은 하위 폴더를 찾아 삭제 대상으로 표시합니다.\n"
            "(대소문자 무시 · Enter 키로 바로 스캔)",
                "Finds subfolders with exactly this name and lists them for deletion.\n"
            "(Case is ignored · press Enter to scan)"))
        self.btn_scan = QPushButton(L("스캔", "Scan"))
        self.btn_scan.setObjectName("primary")
        top.addWidget(self.btn_pick)
        top.addWidget(self.lbl_path, 1)
        top.addWidget(self.ed_marker)
        top.addWidget(self.btn_scan)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.container = QWidget()
        self.container.setObjectName("canvas")
        self.vbox = QVBoxLayout(self.container)
        self.vbox.setContentsMargins(8, 8, 8, 8)
        self.vbox.setSpacing(6)
        self.vbox.addStretch(1)
        self.scroll.setWidget(self.container)
        self.folder_checks = []   # [(folder_path, checkbox, count, size)]
        self.previews = []        # 모든 PreviewThumb
        self._grand = (0, 0, 0)   # (폴더수, 전체파일수, 전체용량)

        bottom = QHBoxLayout()
        bottom.setSpacing(8)
        self.btn_all = QPushButton(L("전체 선택", "Select all"))
        self.btn_none = QPushButton(L("전체 해제", "Select none"))
        self.bar = make_progress_bar()
        self.lbl_status = QLabel("")
        self.lbl_status.setObjectName("muted")
        self.btn_bat = QPushButton(L("rd 명령 .bat 내보내기", "Export rd commands (.bat)"))
        self.btn_trash = QPushButton(L("선택 폴더 휴지통으로", "Send selected folders to Recycle Bin"))
        self.btn_trash.setObjectName("danger")
        bottom.addWidget(self.btn_all)
        bottom.addWidget(self.btn_none)
        bottom.addWidget(self.bar)
        bottom.addWidget(self.lbl_status, 1)
        bottom.addWidget(self.btn_bat)
        bottom.addWidget(self.btn_trash)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 12)
        layout.setSpacing(10)
        layout.addLayout(top)
        layout.addWidget(self.scroll, 1)
        layout.addLayout(bottom)

        self.btn_pick.clicked.connect(self.pick_folder)
        self.btn_scan.clicked.connect(self.scan)
        self.ed_marker.returnPressed.connect(self.scan)
        self.btn_all.clicked.connect(lambda: self.set_all(Qt.Checked))
        self.btn_none.clicked.connect(lambda: self.set_all(Qt.Unchecked))
        self.btn_bat.clicked.connect(self.export_bat)
        self.btn_trash.clicked.connect(self.send_trash)

        last = load_last_folder()
        if last and os.path.isdir(last):
            self.root = last
            self.lbl_path.setText(last)

    def pick_folder(self):
        d = QFileDialog.getExistingDirectory(
            self, L("최상위 폴더 선택", "Choose top folder"), self.root or load_last_folder())
        if d:
            self.set_folder(d)
            save_last_folder(d)
            if self.on_folder_changed:
                self.on_folder_changed(d, self)

    def set_folder(self, path):
        """폴더 경로 갱신 (다른 탭에서 선택 시 동기화용).

        다른 폴더로 바뀌면 지난 스캔 결과는 비우고, 진행 중인 스캔은 버린다 —
        남겨 두면 화면에 보이는 폴더와 실제로 지워지는 폴더가 달라진다.
        """
        changed = (os.path.normcase(os.path.abspath(path))
                   != os.path.normcase(os.path.abspath(self.root or ".")))
        self.root = path
        self.lbl_path.setText(path)
        if changed and self._cancel_scan():
            self.lbl_status.setText(L("폴더가 바뀌어 취소했습니다. 다시 스캔하세요.",
                                      "The folder has changed, so the scan was cancelled. Scan again."))
        elif changed and not getattr(self, "_busy", False) and self.folder_checks:
            self._clear_results()
            self.lbl_status.setText("")

    def _clear_results(self):
        self._stop_thumbs()
        while self.vbox.count() > 1:   # 마지막 stretch 제외
            item = self.vbox.takeAt(0)
            w = item.widget()
            if w is not None:
                w.setParent(None)
                w.deleteLater()
        self.folder_checks = []
        self.previews = []
        self._grand = (0, 0, 0)

    def _set_busy(self, busy):
        """스캔 중에는 스캔 버튼이 '취소' 버튼으로 바뀐다."""
        self._busy = busy
        self.btn_scan.setText(L("취소", "Cancel") if busy else L("스캔", "Scan"))
        self.btn_pick.setEnabled(not busy)
        self.btn_trash.setEnabled(not busy)
        self.btn_bat.setEnabled(not busy)
        self.ed_marker.setEnabled(not busy)
        if busy:
            self.bar.setRange(0, 0)
            self.bar.show()
        else:
            self.bar.hide()

    def _on_fraction(self, done, total):
        if total > 0:
            self.bar.setRange(0, total)
            self.bar.setValue(done)

    def current_marker(self):
        """입력창의 폴더 이름 (비어 있으면 기본값)."""
        return self.ed_marker.text().strip() or MARKER_FOLDER

    def scan(self):
        if getattr(self, "_busy", False):   # 작업 중 → 취소
            if self.op_worker and self.op_worker.isRunning():
                self.op_worker.stop()       # 부분 결과는 done으로 도착
                self.lbl_status.setText(L("중단 중…", "Stopping…"))
            else:
                if self.scan_worker:
                    self.scan_worker.stop()
                self._set_busy(False)
                self.lbl_status.setText(L("취소됨", "Cancelled"))
            return
        if not self.root:
            QMessageBox.warning(self, L("안내", "Notice"), L("폴더를 먼저 선택하세요.", "Choose a folder first."))
            return
        if self._blocked_by_other_tab(ops_only=True):
            return
        marker = self.current_marker()
        bad = set('\\/:*?"<>|') & set(marker)
        if bad:
            QMessageBox.warning(
                self, L("안내", "Notice"),
                L(f"폴더 이름에 쓸 수 없는 문자가 있습니다: {' '.join(sorted(bad))}",
                    f"The folder name contains characters that are not allowed: {' '.join(sorted(bad))}"))
            return
        save_marker(marker)
        if self.scan_worker:
            self.scan_worker.stop()
            self.scan_worker.wait()
        self._clear_results()   # 썸네일 로딩 중지 + 기존 구역 제거

        # 폴더 검색 + 용량 집계는 백그라운드에서 (UI 멈춤 방지)
        self._set_busy(True)
        self.lbl_status.setText(L("스캔 준비 중…", "Preparing scan…"))
        root = self.root
        self._scan_root = root   # 스캔 도중 폴더가 바뀌어도 표시는 이 기준
        self._last_marker = marker

        def work(progress, should_stop, fraction):
            folders = find_marker_folders(root, marker, progress, should_stop)
            result = []   # [(fpath, cnt, size, [files])]
            n = len(folders)
            for i, fpath in enumerate(folders, 1):
                if should_stop():
                    return None
                progress(L(f"폴더 용량 집계 중…  {i}/{n}", f"Measuring folder sizes…  {i}/{n}"))
                fraction(i, n)
                cnt, size, _ = folder_stats(fpath)
                result.append((fpath, cnt, size, list_files(fpath)))
            return result

        self.scan_worker = ScanWorker(work)
        self.scan_worker.progress.connect(self._on_worker_msg)
        self.scan_worker.fraction.connect(self._on_fraction)
        self.scan_worker.done.connect(self._on_scan_done)
        self.scan_worker.failed.connect(self._on_scan_failed)
        self.scan_worker.start()

    def _on_scan_failed(self, msg):
        if self._is_stale_result():
            return
        self._set_busy(False)
        self.lbl_status.setText(L(f"스캔 오류: {msg}", f"Scan error: {msg}"))

    def _on_scan_done(self, folders_data):
        if self._is_stale_result():
            return
        self._set_busy(False)
        if not folders_data:
            marker = getattr(self, "_last_marker", self.current_marker())
            self.lbl_status.setText(L(f"'{marker}' 폴더가 없습니다.", f"No '{marker}' folders were found."))
            return

        worker_items = []
        total_files = 0
        total_size = 0
        insert_at = self.vbox.count() - 1
        for fpath, cnt, size, files in folders_data:
            total_files += cnt
            total_size += size
            try:
                rel = os.path.relpath(fpath, self._scan_root)
            except ValueError:
                rel = fpath
            if rel == ".":
                rel = L("(최상위)", "(top level)")

            # 폴더 헤더 = 선택(삭제) 단위 체크박스
            chk = PathCheckBox(L(f"📁  {rel}      파일 {cnt}개 · {human_size(size)}",
                f"📁  {rel}      {cnt} files · {human_size(size)}"), fpath)
            chk.setObjectName("folderHeader")
            chk.setChecked(True)
            chk.setToolTip(fpath)
            chk.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            chk.toggled.connect(self.update_status)
            self.vbox.insertWidget(insert_at, chk)
            insert_at += 1
            self.folder_checks.append((fpath, chk, cnt, size))

            # 폴더 내부 파일 미리보기 (폴더당 상한 적용 — ⚙ 설정에서 변경 가능)
            per_folder = get_preview_per_folder()
            section = QWidget()
            flow = FlowLayout(section, margin=4, spacing=8)
            for f in files[:per_folder]:
                pv = PreviewThumb(f)
                flow.addWidget(pv)
                ext = os.path.splitext(f)[1].lower().lstrip(".")
                if ext in MEDIA_EXTS:
                    worker_items.append((len(self.previews), f))
                self.previews.append(pv)
            self.vbox.insertWidget(insert_at, section)
            insert_at += 1
            if len(files) > per_folder:
                more = QLabel(L(f"…외 {len(files) - per_folder}개 생략 "
                              f"(삭제 시에는 폴더 안 전체가 포함됩니다)",
                    f"…{len(files) - per_folder} more omitted "
                              f"(deleting includes everything in the folder)"))
                more.setObjectName("muted")
                self.vbox.insertWidget(insert_at, more)
                insert_at += 1

        self._grand = (len(folders_data), total_files, total_size)
        self.update_status()
        if worker_items:
            self.worker = ThumbWorker(worker_items)
            self.worker.thumb_ready.connect(self.on_thumb)
            self.worker.thumb_failed.connect(self.on_thumb_failed)
            self.worker.progress.connect(self.on_thumb_progress)
            self.worker.start()

    def on_thumb(self, idx, data):
        if not self._is_current_thumb_signal():
            return
        if 0 <= idx < len(self.previews):
            pm = QPixmap()
            pm.loadFromData(data)
            self.previews[idx].set_pixmap(pm)

    def on_thumb_failed(self, idx, msg):
        if not self._is_current_thumb_signal():
            return
        if 0 <= idx < len(self.previews):
            self.previews[idx].set_error(msg)

    def on_thumb_progress(self, done, total):
        if not self._is_current_thumb_signal():
            return
        if done >= total:
            self.bar.hide()
        else:
            self.bar.setRange(0, total)
            self.bar.setValue(done)
            self.bar.show()

    def set_all(self, state):
        checked = (state == Qt.Checked)
        for _, chk, _, _ in self.folder_checks:
            chk.setChecked(checked)

    def checked_paths(self):
        return [fp for fp, chk, _, _ in self.folder_checks if chk.isChecked()]

    def update_status(self):
        nf, tf, ts = getattr(self, "_grand", (0, 0, 0))
        if nf == 0:
            self.lbl_status.setText("")
            return
        sel_n = sum(1 for _, chk, _, _ in self.folder_checks if chk.isChecked())
        sel_f = sum(c for _, chk, c, _ in self.folder_checks if chk.isChecked())
        sel_s = sum(s for _, chk, _, s in self.folder_checks if chk.isChecked())
        txt = (L(f"전체 {nf}폴더 · {tf}개 · {human_size(ts)}",
            f"Total: {nf} folders · {tf} files · {human_size(ts)}"))
        if sel_n != nf:
            txt += L(f"      |      선택 {sel_n}폴더 · {sel_f}개 · {human_size(sel_s)}",
                f"      |      Selected: {sel_n} folders · {sel_f} files · {human_size(sel_s)}")
        self.lbl_status.setText(txt)

    def send_trash(self):
        paths = self.checked_paths()
        if not paths:
            QMessageBox.information(self, L("안내", "Notice"), L("체크된 폴더가 없습니다.", "No folder is ticked."))
            return
        if send2trash is None:
            QMessageBox.critical(self, L("오류", "Error"), L("send2trash 미설치\npip install send2trash",
                "send2trash is not installed\npip install send2trash"))
            return
        if self._blocked_by_other_tab():
            return
        how = self._confirm_delete(paths, self._scan_root, L(
            f"{len(paths)}개 폴더를 안의 모든 파일(RAW 포함)과 함께 지웁니다.",
            f"{len(paths)} folders and everything inside them (RAW files too) will be deleted."))
        if how is None:
            return
        permanent = how == "permanent"

        # 폴더가 크면 오래 걸리므로 백그라운드에서 (취소 가능)
        self._stop_all_thumbs()
        self._set_busy(True)

        def work(progress, should_stop, fraction):
            done, failed = 0, []
            total = len(paths)
            for i, p in enumerate(paths, 1):
                if should_stop():
                    return {"done": done, "failed": failed, "stopped": True,
                            "permanent": permanent}
                progress(L(f"지우는 중…  {i}/{total}",
                    f"Deleting…  {i}/{total}"))
                fraction(i, total)
                try:
                    delete_item(p, permanent)
                    done += 1
                except Exception as e:
                    failed.append(f"{os.path.basename(p)}: {e}")
            return {"done": done, "failed": failed, "stopped": False,
                    "permanent": permanent}

        self.op_worker = OpWorker(work)
        self.op_worker.progress.connect(self._on_worker_msg)
        self.op_worker.fraction.connect(self._on_fraction)
        self.op_worker.done.connect(self._on_trash_done)
        self.op_worker.failed.connect(self._on_scan_failed)
        self.op_worker.start()

    def _on_trash_done(self, res):
        self._set_busy(False)
        if getattr(self.window(), "_closing", False):
            return
        self.scan()
        msg = deleted_message(res, L("폴더", "folders"))
        if res["failed"]:
            msg += L(f"\n실패 {len(res['failed'])}개:\n",
                f"\nFailed: {len(res['failed'])}\n") + "\n".join(res["failed"][:20])
        QMessageBox.information(self, L("완료", "Done"), msg)

    def export_bat(self):
        """예전 방식 그대로: rd /s /q 명령을 .bat 파일로 저장 (직접 확인 후 실행)."""
        paths = self.checked_paths()
        if not paths:
            QMessageBox.information(self, L("안내", "Notice"), L("체크된 폴더가 없습니다.", "No folder is ticked."))
            return
        out, _ = QFileDialog.getSaveFileName(
            self, L("배치 파일 저장", "Save batch file"), os.path.join(self.root, "delete_folders.bat"),
            "Batch (*.bat)")
        if not out:
            return
        try:
            lines = ["@echo off", "chcp 949 > nul"]
            for p in paths:
                # 배치 파일에서 %는 변수 표시 — %%로 써야 경로 그대로 전달된다
                # (안 그러면 %TEMP% 같은 이름이 다른 경로로 바뀌어 삭제될 수 있음)
                safe = os.path.abspath(p).replace("%", "%%")
                lines.append(f'rd /s /q "{safe}"')
            lines += [L("echo 완료", "echo Done"), "pause", ""]
            try:
                data = "\r\n".join(lines).encode("cp949")
            except UnicodeEncodeError:
                QMessageBox.warning(
                    self, L("안내", "Notice"),
                    L("경로에 배치 파일(.bat)로 표현할 수 없는 문자가 있어 "
                    "저장하지 않았습니다.\n"
                    "[선택 폴더 휴지통으로]를 사용하세요.",
                        "A path contains characters that cannot be written in a batch file (.bat), "
                    "so nothing was saved.\n"
                    "Use [Send selected folders to Recycle Bin] instead."))
                return
            with open(out, "wb") as f:
                f.write(data)
            QMessageBox.information(
                self, L("완료", "Done"), L(f"저장했습니다.\n{out}\n\n파일을 확인하신 뒤 직접 실행하세요.",
                    f"Saved.\n{out}\n\nCheck the file, then run it yourself."))
        except Exception as e:
            QMessageBox.critical(self, L("오류", "Error"), str(e))


# ============================================================================
class SettingsDialog(QDialog):
    """표시 상한 등 사용자 설정."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(L("설정", "Settings"))
        form = QFormLayout(self)
        form.setSpacing(10)

        # 언어 — 어느 언어 화면에서도 찾을 수 있게 두 언어로 적는다
        self.new_lang = LANG
        self.cmb_lang = QComboBox()
        for code, label in LANGUAGES:
            self.cmb_lang.addItem(label, code)
        self.cmb_lang.setCurrentIndex(max(0, self.cmb_lang.findData(LANG)))
        form.addRow("언어 / Language:", self.cmb_lang)

        self.sp_max = QSpinBox()
        self.sp_max.setRange(100, 50000)
        self.sp_max.setSingleStep(100)
        self.sp_max.setValue(get_max_thumbs())
        self.sp_max.setToolTip(L("중복 컬링·촬영일 정리에서 한 번에 표시할 썸네일 개수.\n"
                               "너무 크게 잡으면 느려지거나 메모리를 많이 씁니다.",
            "Number of thumbnails shown at once in the duplicates and date tabs.\n"
                               "A very large number is slow and uses a lot of memory."))
        form.addRow(L("썸네일 표시 상한:", "Thumbnail limit:"), self.sp_max)

        self.sp_pv = QSpinBox()
        self.sp_pv.setRange(20, 5000)
        self.sp_pv.setSingleStep(20)
        self.sp_pv.setValue(get_preview_per_folder())
        self.sp_pv.setToolTip(L("폴더 통째 삭제 탭에서 폴더당 미리보기 개수.",
            "Number of previews per folder in the Delete folders tab."))
        form.addRow(L("폴더당 미리보기 상한:", "Previews per folder:"), self.sp_pv)

        note = QLabel(L("변경 사항은 다음 스캔/분석부터 적용됩니다.",
            "Changes apply from the next scan or analysis."))
        note.setObjectName("muted")
        form.addRow(note)

        btns = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        btns.accepted.connect(self.save)
        btns.rejected.connect(self.reject)
        form.addRow(btns)

    def save(self):
        try:
            s = QSettings()
            s.setValue("max_thumbs", self.sp_max.value())
            s.setValue("preview_per_folder", self.sp_pv.value())
        except Exception:
            pass
        self.new_lang = self.cmb_lang.currentData()
        self.accept()


# GitHub 저장소 주소 (버그 신고 = Issues)
REPO_URL = "https://github.com/system07uk/photo-culler"


def about_text():
    head = L(f"""<b>Photo Culler v{APP_VERSION}</b><br>
디지털 카메라 · 스마트폰 사진 정리 도구<br>
MIT 라이선스 오픈소스<br><br>
홈페이지·버그 신고: <a href="{REPO_URL}">{REPO_URL}</a><br>
(버그 신고 시 아래 오류 로그를 함께 첨부해 주세요)<br>
오류 로그: {LOG_FILE}<br><br>
<b>사용한 오픈소스 라이브러리</b><br>""",
             f"""<b>Photo Culler v{APP_VERSION}</b><br>
A tool for tidying up photos from cameras and phones<br>
Open source, MIT License<br><br>
Home page and bug reports: <a href="{REPO_URL}">{REPO_URL}</a><br>
(Please attach the error log below to a bug report)<br>
Error log: {LOG_FILE}<br><br>
<b>Open-source libraries used</b><br>""")
    tail = L("각 라이브러리의 라이선스 전문은 해당 프로젝트 홈페이지를 참고하세요.",
             "For the full license text of each library, see its project page.")
    return head + _ABOUT_LIBS + tail


_ABOUT_LIBS = """
· Qt / PySide6 — LGPLv3<br>
· Pillow — MIT-CMU<br>
· rawpy — MIT · LibRaw — LGPL-2.1/CDDL-1.0<br>
· pillow-heif — BSD-3 · libheif — LGPLv3<br>
· send2trash — BSD-2<br>
· ExifRead — BSD-3<br>
· imageio-ffmpeg — BSD-2 · FFmpeg — GPLv3 (별도 실행 파일 / separate program)<br><br>
"""

_WINDOWS = []   # 언어를 바꿔 새로 만든 창을 붙잡아 둔다 (참조가 없으면 사라짐)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self._closing = False
        self.setWindowTitle(f"Photo Culler  v{APP_VERSION}")
        self.resize(1120, 760)
        self.setMinimumSize(760, 520)
        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.tabs.addTab(CullTab(), L("중복 컬링 (RAW+JPG)", "Duplicates (RAW+JPG)"))
        self.tabs.addTab(FolderDeleteTab(), L("폴더 통째 삭제", "Delete folders"))
        self.tabs.addTab(DateTab(), L("촬영일 정리", "Sort by date"))
        self.setCentralWidget(self.tabs)

        # 탭 간 폴더 선택 동기화 — 한 탭에서 고르면 나머지 탭에도 반영
        for i in range(self.tabs.count()):
            self.tabs.widget(i).on_folder_changed = self._sync_folder

        corner = QWidget()
        ch = QHBoxLayout(corner)
        ch.setContentsMargins(0, 0, 4, 0)
        ch.setSpacing(2)
        btn_help = QPushButton(L("? 도움말", "? Help"))
        btn_help.setFlat(True)
        btn_help.clicked.connect(self.show_help)
        btn_settings = QPushButton(L("⚙ 설정", "⚙ Settings"))
        btn_settings.setFlat(True)
        btn_settings.clicked.connect(self.show_settings)
        btn_about = QPushButton(L("ℹ 정보", "ℹ About"))
        btn_about.setFlat(True)
        btn_about.clicked.connect(self.show_about)
        ch.addWidget(btn_help)
        ch.addWidget(btn_settings)
        ch.addWidget(btn_about)
        self.tabs.setCornerWidget(corner, Qt.TopRightCorner)

        missing = []
        if Image is None:
            missing.append("pillow")
        if rawpy is None:
            missing.append(L("rawpy (RAW 썸네일)", "rawpy (RAW thumbnails)"))
        if not HEIF_OK:
            missing.append(L("pillow-heif (HEIC 썸네일)", "pillow-heif (HEIC thumbnails)"))
        if not video_backend_ok():
            missing.append(L("imageio-ffmpeg (동영상 썸네일)",
                "imageio-ffmpeg (video thumbnails)"))
        if send2trash is None:
            missing.append(L("send2trash (휴지통)", "send2trash (Recycle Bin)"))
        if missing:
            self.statusBar().showMessage(L("미설치: ", "Not installed: ") + ", ".join(missing))

    def _sync_folder(self, path, source):
        """한 탭에서 폴더를 선택하면 다른 탭에도 같은 폴더를 반영."""
        for i in range(self.tabs.count()):
            tab = self.tabs.widget(i)
            if tab is not source:
                tab.set_folder(path)

    def show_help(self):
        """동봉된 HTML 메뉴얼을 기본 브라우저로 연다."""
        p = manual_file()
        if p:
            import webbrowser
            webbrowser.open("file:///" + p.replace(os.sep, "/"))
        else:
            QMessageBox.information(
                self, L("도움말", "Help"),
                L(f"메뉴얼 파일을 찾을 수 없습니다.\n온라인 도움말: {REPO_URL}",
                  f"The manual file was not found.\nOnline help: {REPO_URL}"))

    def show_settings(self):
        dlg = SettingsDialog(self)
        if dlg.exec() and dlg.new_lang != LANG:
            self.change_language(dlg.new_lang)

    def change_language(self, code):
        """화면 언어를 바꾼다 — 창을 새 언어로 다시 만든다 (되돌리기 기록은 넘겨줌)."""
        if code == LANG:
            return
        tabs = [self.tabs.widget(i) for i in range(self.tabs.count())]
        if any(getattr(t, "_busy", False) for t in tabs):
            QMessageBox.information(
                self, L("안내", "Notice"),
                L("진행 중인 작업이 끝난 뒤에 언어를 바꿔 주세요.",
                  "Please change the language after the current task has finished."))
            return
        set_language(code)
        new = MainWindow()
        new.restoreGeometry(self.saveGeometry())
        new.tabs.setCurrentIndex(self.tabs.currentIndex())
        for old_tab, new_tab in zip(tabs, [new.tabs.widget(i)
                                           for i in range(new.tabs.count())]):
            folder = getattr(old_tab, "folder", "") or getattr(old_tab, "root", "")
            if folder and os.path.isdir(folder):
                new_tab.set_folder(folder)
            if hasattr(old_tab, "chk_recursive"):
                new_tab.chk_recursive.setChecked(old_tab.chk_recursive.isChecked())
            if hasattr(old_tab, "ed_marker"):
                new_tab.ed_marker.setText(old_tab.ed_marker.text())
            if hasattr(old_tab, "sort_mode"):
                new_tab.set_sort(old_tab.sort_mode)
            if getattr(old_tab, "undo_stack", None):
                new_tab.undo_stack = old_tab.undo_stack
                new_tab.btn_undo.setEnabled(True)
        _WINDOWS[:] = [new]
        new.show()
        self.close()
        self.deleteLater()

    def show_about(self):
        QMessageBox.about(self, L("Photo Culler 정보", "About Photo Culler"), about_text())

    def _running_ops(self):
        tabs = [self.tabs.widget(i) for i in range(self.tabs.count())]
        return [t.op_worker for t in tabs
                if t.op_worker is not None and t.op_worker.isRunning()]

    def closeEvent(self, e):
        if self._running_ops() and not self._closing:
            r = QMessageBox.question(
                self, L("작업 중", "Task in progress"),
                L("파일을 옮기거나 지우는 중입니다. 중단하고 닫을까요?\n"
                  "(지금까지 처리한 것은 그대로 남고, 닫으면 실행 취소를 할 수 없습니다)",
                  "Files are being moved or deleted. Stop and close?\n"
                  "(What is already done stays, and it cannot be undone after closing)"),
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            if r != QMessageBox.Yes:
                e.ignore()
                return
        ops = self._running_ops()
        if ops:     # 처리 중인 파일을 마무리한 뒤에 닫는다
            self._closing = True
            for wk in ops:
                wk.stop()
            e.ignore()
            QTimer.singleShot(100, self.close)
            return
        self._closing = True
        self.hide()
        # 실행 중인 스레드를 둔 채 끝내면 프로그램이 비정상 종료된다
        for i in range(self.tabs.count()):
            tab = self.tabs.widget(i)
            for wk in (tab.scan_worker, tab.worker, tab.op_worker):
                if wk is not None:
                    wk.stop()
                    wk.wait()
        super().closeEvent(e)


STYLE = """
/* 글자색·크기는 전역, 배경은 컨테이너에만 (자식 라벨이 어두워지지 않도록) */
QWidget { color: #e7e9ec; font-size: 13px; }
QMainWindow, QDialog { background: #181a1d; }
QToolTip {
  background: #2b2f33; color: #e7e9ec;
  border: 1px solid #3b8eea; padding: 5px 7px; border-radius: 4px;
}

/* 탭: 밑줄형 액센트 */
QTabWidget::pane { border: none; background: transparent; }
QTabBar { background: transparent; qproperty-drawBase: 0; }
QTabBar::tab {
  background: transparent; color: #9499a0;
  padding: 9px 18px; margin-right: 2px;
  border: none; border-bottom: 2px solid transparent; font-weight: 600;
}
QTabBar::tab:hover { color: #e7e9ec; }
QTabBar::tab:selected { color: #ffffff; border-bottom: 2px solid #3b8eea; }

/* 버튼 */
QPushButton {
  background: #2b2f33; color: #e7e9ec;
  border: 1px solid #383c41; border-radius: 6px;
  padding: 7px 15px; font-weight: 500;
}
QPushButton:hover { background: #333840; border-color: #4a4f57; }
QPushButton:pressed { background: #272b2f; }
QPushButton:disabled { color: #6b7079; background: #232629; border-color: #2f3337; }
QPushButton#primary {
  background: #3b8eea; color: #ffffff; border: 1px solid #3b8eea; font-weight: 600;
}
QPushButton#primary:hover { background: #4f9bf0; border-color: #4f9bf0; }
QPushButton#primary:pressed { background: #2f7bd0; border-color: #2f7bd0; }
QPushButton#danger {
  background: #d65a52; color: #ffffff; border: 1px solid #d65a52; font-weight: 600;
}
QPushButton#danger:hover { background: #e0675f; border-color: #e0675f; }
QPushButton#danger:pressed { background: #c24c44; border-color: #c24c44; }

/* 경로 라벨 = 입력칸처럼 */
QLabel#pathLabel {
  background: #232629; color: #9499a0;
  border: 1px solid #2f3337; border-radius: 6px; padding: 7px 11px;
}

/* 진행률 바 */
QProgressBar {
  background: #232629; color: #e7e9ec; font-size: 10px;
  border: 1px solid #383c41; border-radius: 6px; text-align: center;
}
QProgressBar::chunk { background: #3b8eea; border-radius: 5px; }

/* 스핀박스 (설정 대화상자) */
QSpinBox {
  background: #2b2f33; color: #e7e9ec;
  border: 1px solid #383c41; border-radius: 6px; padding: 5px 8px;
}
QSpinBox:focus { border-color: #3b8eea; }

/* 콤보박스 (날짜 폴더 형식 선택) */
QComboBox {
  background: #2b2f33; color: #e7e9ec;
  border: 1px solid #383c41; border-radius: 6px; padding: 6px 10px;
}
QComboBox:hover { border-color: #4a4f57; }
QComboBox:disabled { color: #6b7079; background: #232629; }
QComboBox QAbstractItemView {
  background: #232629; color: #e7e9ec;
  border: 1px solid #383c41;
  selection-background-color: #2c4566; selection-color: #ffffff;
}

/* 삭제 대상 폴더명 입력칸 */
QLineEdit#markerEdit {
  background: #2b2f33; color: #3b8eea; font-weight: 700;
  border: 1px solid #383c41; border-radius: 5px; padding: 5px 10px;
}
QLineEdit#markerEdit:focus { border-color: #3b8eea; }
QLineEdit#markerEdit:disabled { color: #6b7079; background: #232629; }
QLabel#muted { color: #9499a0; }
QLabel#caption { color: #9499a0; font-size: 11px; }
QLabel#captionDate { color: #6f8db0; font-size: 10px; }
QLabel#captionDateWarn { color: #c9a15a; font-size: 10px; }  /* 수정일 대체 */

/* 폴더 구역 헤더 (라벨/체크박스 공통) */
QLabel#sectionHeader, QCheckBox#folderHeader {
  background: #232629; color: #eceef1;
  border: 1px solid #383c41; border-left: 3px solid #3b8eea;
  border-radius: 6px; padding: 8px 12px; font-weight: 600;
}

/* 썸네일 카드 */
QFrame#card, QFrame#preview {
  background: #232629; border: 1px solid #2f3337; border-radius: 8px;
}
QFrame#card:hover, QFrame#preview:hover { border-color: #3b8eea; }

/* 체크박스 */
QCheckBox { spacing: 7px; }
QCheckBox::indicator {
  width: 16px; height: 16px; border-radius: 4px;
  border: 1px solid #5a5f67; background: #232629;
}
QCheckBox::indicator:hover { border-color: #3b8eea; }
QCheckBox::indicator:checked { background: #3b8eea; border-color: #3b8eea; }

/* 표 */
QTableWidget {
  background: #232629; alternate-background-color: #1f2225;
  gridline-color: #2f3337; border: 1px solid #2f3337; border-radius: 6px;
  selection-background-color: #2c4566; selection-color: #ffffff;
}
QHeaderView::section {
  background: #2b2f33; color: #c7ccd3; padding: 7px 9px;
  border: none; border-right: 1px solid #2f3337; font-weight: 600;
}
QTableCornerButton::section { background: #2b2f33; border: none; }

/* 스크롤 영역 + 캔버스(카드 뒤 배경) */
QScrollArea { border: none; background: #181a1d; }
QWidget#canvas { background: #181a1d; }
QScrollBar:vertical { background: transparent; width: 12px; margin: 2px; }
QScrollBar::handle:vertical {
  background: #383c41; border-radius: 6px; min-height: 36px;
}
QScrollBar::handle:vertical:hover { background: #4a4f57; }
QScrollBar:horizontal { background: transparent; height: 12px; margin: 2px; }
QScrollBar::handle:horizontal {
  background: #383c41; border-radius: 6px; min-width: 36px;
}
QScrollBar::handle:horizontal:hover { background: #4a4f57; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }

/* 상태바 */
QStatusBar { background: #131517; color: #9499a0; }
QStatusBar::item { border: none; }
"""


def main():
    # Windows 작업표시줄에서 파이썬 기본 아이콘 대신 앱 아이콘이 보이도록
    if os.name == "nt":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
                "PhotoCuller.PhotoCuller")
        except Exception:
            pass

    app = QApplication(sys.argv)
    app.setOrganizationName("PhotoCuller")
    app.setApplicationName("PhotoCuller")
    set_language(load_language(), save=False)
    install_excepthook()
    icon_file = resource_path("icon.png")
    if os.path.exists(icon_file):
        app.setWindowIcon(QIcon(icon_file))
    f = QFont("Segoe UI", 10)
    f.setStyleStrategy(QFont.PreferAntialias)
    app.setFont(f)

    pal = QPalette()
    pal.setColor(QPalette.Window, QColor("#181a1d"))
    pal.setColor(QPalette.WindowText, QColor("#e7e9ec"))
    pal.setColor(QPalette.Base, QColor("#232629"))
    pal.setColor(QPalette.AlternateBase, QColor("#1f2225"))
    pal.setColor(QPalette.Text, QColor("#e7e9ec"))
    pal.setColor(QPalette.Button, QColor("#2b2f33"))
    pal.setColor(QPalette.ButtonText, QColor("#e7e9ec"))
    pal.setColor(QPalette.Highlight, QColor("#3b8eea"))
    pal.setColor(QPalette.HighlightedText, QColor("#ffffff"))
    pal.setColor(QPalette.ToolTipBase, QColor("#2b2f33"))
    pal.setColor(QPalette.ToolTipText, QColor("#e7e9ec"))
    pal.setColor(QPalette.PlaceholderText, QColor("#6b7079"))
    app.setPalette(pal)

    app.setStyleSheet(STYLE)
    w = MainWindow()
    w.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
