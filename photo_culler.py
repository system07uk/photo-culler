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
import os
import shutil
import struct
import subprocess
import traceback
from io import BytesIO
from datetime import datetime, timedelta, timezone
from collections import defaultdict

APP_VERSION = "1.2.0"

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
                            QLocale)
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
    """RAW 짝이 있는 '일반 이미지'를 삭제 후보로. [(삭제대상경로, [짝RAW들])]"""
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


def capture_date_ex(path):
    """(촬영일, 신뢰여부). 사진은 EXIF, 동영상은 컨테이너 생성시각.

    신뢰여부 False = 촬영일 정보가 없어 '파일 수정시각'으로 대체된 것
    (다른 드라이브에서 복사한 파일은 수정시각이 복사한 날일 수 있음).
    """
    ext = os.path.splitext(path)[1].lower().lstrip(".")
    if ext in VIDEO_EXTS:
        if ext in MP4_LIKE:
            d = _mp4_creation_date(path)
            if d:
                return d, True
        return datetime.fromtimestamp(os.path.getmtime(path)), False
    if exifread is not None:
        try:
            with open(path, "rb") as f:
                tags = exifread.process_file(
                    f, stop_tag="EXIF DateTimeOriginal", details=False
                )
            v = tags.get("EXIF DateTimeOriginal") or tags.get("Image DateTime")
            if v:
                s = str(v).strip()[:19]
                return datetime.strptime(s, "%Y:%m:%d %H:%M:%S"), True
        except Exception:
            pass
    return datetime.fromtimestamp(os.path.getmtime(path)), False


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


def _video_thumb_ffmpeg(path, target=THUMB_PX):
    """ffmpeg로 동영상 한 프레임을 추출(한글 경로 안전). 실패 시 None."""
    exe = _ffmpeg_exe()
    if not exe:
        return None

    def grab(seek):
        cmd = [exe, "-v", "error", "-ss", str(seek), "-i", path,
               "-frames:v", "1", "-vf", f"scale='min({target},iw)':-2",
               "-f", "image2pipe", "-vcodec", "mjpeg", "-"]
        try:
            return subprocess.run(cmd, capture_output=True, timeout=20,
                                  creationflags=_NO_WINDOW).stdout
        except Exception:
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


def load_thumb_bytes(path, target=THUMB_PX):
    """(jpeg_bytes, None) 또는 실패 시 (None, 오류문자열)을 반환."""
    if Image is None:
        return None, L("Pillow 미설치", "Pillow is not installed")
    ext = os.path.splitext(path)[1].lower().lstrip(".")
    try:
        if ext in VIDEO_EXTS:
            data = _video_thumb_ffmpeg(path) or _video_thumb_cv2(path)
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
        if is_cloud_placeholder(path):
            return None, L(f"{CLOUD_ERRS[0]} — 내려받은 뒤 다시 분석하세요",
                           f"{CLOUD_ERRS[1]} — download it, then analyze again")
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


def unique_path(path):
    """이미 존재하는 경로면 'IMG_1234 (2).jpg' 식으로 빈 이름을 찾는다."""
    if not os.path.exists(path):
        return path
    base, ext = os.path.splitext(path)
    n = 2
    while True:
        cand = f"{base} ({n}){ext}"
        if not os.path.exists(cand):
            return cand
        n += 1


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

    def stop(self):
        self._stop = True

    def run(self):
        total = len(self.items)
        for i, (row, path) in enumerate(self.items, 1):
            if self._stop:
                return
            data, err = load_thumb_bytes(path)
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
        return self.sender() is self.worker

    def _stop_thumbs(self):
        """썸네일 로딩을 멈춘다 — 읽는 중인 파일은 이동/삭제가 실패하므로
        파일을 건드리는 작업 전에 반드시 호출."""
        if self.worker:
            self.worker.stop()
            self.worker.wait()
        self.bar.hide()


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

        다른 폴더로 바뀌면 지난 스캔 결과는 비운다 (작업 중이 아닐 때만).
        """
        changed = (os.path.normcase(os.path.abspath(path))
                   != os.path.normcase(os.path.abspath(self.folder or ".")))
        self.folder = path
        self.lbl_path.setText(path)
        if changed and not getattr(self, "_busy", False) and self.thumb_widgets:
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
        self._set_busy(False)
        self.lbl_status.setText(L(f"스캔 오류: {msg}", f"Scan error: {msg}"))

    def _on_scan_done(self, cands):
        self._set_busy(False)
        if not cands:
            self.lbl_status.setText(L("삭제 후보가 없습니다.", "No files to delete were found."))
            return

        # 표시 상한 (메모리/속도 보호 — ⚙ 설정에서 변경 가능)
        self._status_suffix = ""
        max_thumbs = get_max_thumbs()
        total_found = len(cands)
        if total_found > max_thumbs:
            cands = cands[:max_thumbs]
            self._status_suffix = (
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

    def on_progress(self, done, total):
        if not self._is_current_thumb_signal():
            return
        if done >= total:
            self.bar.hide()
            self.lbl_status.setText(
                L(f"후보 {total}개 (체크된 항목이 삭제 대상)",
                    f"Candidates: {total} (ticked items will be deleted)")
                + getattr(self, "_status_suffix", ""))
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
        r = QMessageBox.question(
            self, L("확인", "Confirm"), L(f"{len(paths)}개 파일을 휴지통으로 보냅니다.\n계속할까요?",
                f"{len(paths)} files will be sent to the Recycle Bin.\nContinue?"),
            QMessageBox.Yes | QMessageBox.No)
        if r != QMessageBox.Yes:
            return

        # 휴지통 보내기는 파일당 시간이 걸리므로 백그라운드에서 (취소 가능)
        self._stop_thumbs()
        self._set_busy(True)

        def work(progress, should_stop, fraction):
            done, failed = 0, []
            total = len(paths)
            for i, p in enumerate(paths, 1):
                if should_stop():
                    return {"done": done, "failed": failed, "stopped": True}
                try:
                    send2trash(os.path.abspath(p))
                    done += 1
                except Exception as e:
                    failed.append(f"{os.path.basename(p)}: {e}")
                if i % 5 == 0 or i == total:
                    progress(L(f"휴지통으로 보내는 중…  {i}/{total}",
                        f"Sending to Recycle Bin…  {i}/{total}"))
                    fraction(i, total)
            return {"done": done, "failed": failed, "stopped": False}

        self.op_worker = OpWorker(work)
        self.op_worker.progress.connect(self._on_worker_msg)
        self.op_worker.fraction.connect(self._on_fraction)
        self.op_worker.done.connect(self._on_trash_done)
        self.op_worker.failed.connect(self._on_scan_failed)
        self.op_worker.start()

    def _on_trash_done(self, res):
        self._set_busy(False)
        self.scan()  # 새로고침
        msg = L(f"{res['done']}개를 휴지통으로 보냈습니다.",
            f"Sent {res['done']} files to the Recycle Bin.")
        if res["stopped"]:
            msg = L(f"중단됨 — {res['done']}개만 휴지통으로 보냈습니다.",
                f"Stopped — only {res['done']} files were sent to the Recycle Bin.")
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
        self.folder = path
        self.lbl_path.setText(path)
        if (self.plan and not getattr(self, "_busy", False)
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
        if self.scan_worker:
            self.scan_worker.stop()
            self.scan_worker.wait()
        if self.worker:
            self.worker.stop()
            self.worker.wait()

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
            for i, full in enumerate(files, 1):
                if should_stop():
                    return None
                try:
                    dt, reliable = capture_date_ex(full)
                except (OSError, ValueError, OverflowError):
                    dt = None   # 분석 도중 사라졌거나 날짜를 읽을 수 없는 파일
                if dt is not None:
                    plan.append((full, date_folder_name(dt, fmt), dt, reliable))
                if i % 25 == 0 or i == total:
                    progress(L(f"촬영일 분석 중…  {i}/{total}",
                        f"Reading capture dates…  {i}/{total}"))
                    fraction(i, total)
            return folder, plan

        self.scan_worker = ScanWorker(work)
        self.scan_worker.progress.connect(self._on_worker_msg)
        self.scan_worker.fraction.connect(self._on_fraction)
        self.scan_worker.done.connect(self._on_analyze_done)
        self.scan_worker.failed.connect(self._on_analyze_failed)
        self.scan_worker.start()

    def _on_analyze_failed(self, msg):
        self._set_busy(False)
        self.lbl_status.setText(L(f"분석 오류: {msg}", f"Analysis error: {msg}"))

    def _on_analyze_done(self, result):
        self._set_busy(False)
        root, plan = result or (self.folder, [])
        self.plan_root = root
        self.plan = plan or []
        self.render_plan()

    def render_plan(self):
        if self.worker:
            self.worker.stop()
            self.worker.wait()
        # 기존 구역 제거
        while self.vbox.count() > 1:
            item = self.vbox.takeAt(0)
            w = item.widget()
            if w is not None:
                w.setParent(None)
                w.deleteLater()
        self.previews = []

        if not self.plan:
            self.lbl_status.setText(L("대상 파일이 없습니다.", "No files to sort were found."))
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
        self.lbl_status.setText(status)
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

    def _ask_conflict(self, src, dst):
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
            f"What should be done?"))
        chk = QCheckBox(L("남은 충돌에 모두 적용", "Apply to all remaining conflicts"))
        box.setCheckBox(chk)
        b_over = box.addButton(L("덮어쓰기", "Overwrite"), QMessageBox.DestructiveRole)
        b_ren = box.addButton(L("이름 바꿔 이동", "Rename and move"), QMessageBox.AcceptRole)
        b_skip = box.addButton(L("건너뛰기", "Skip"), QMessageBox.ActionRole)
        box.addButton(L("취소 (중단)", "Cancel (stop)"), QMessageBox.RejectRole)
        box.setDefaultButton(b_ren)
        box.exec()
        clicked = box.clickedButton()
        if clicked is b_over:
            choice = "overwrite"
        elif clicked is b_ren:
            choice = "rename"
        elif clicked is b_skip:
            choice = "skip"
        else:
            choice = "cancel"
        return choice, chk.isChecked()

    def _resolve_conflicts(self):
        """이동 전 충돌을 미리 검사해 사용자 결정을 받는다 (UI 스레드).

        반환: [(src, dst, action)] — action: move|rename|overwrite|skip
              None = 사용자가 취소.
        """
        ops = []
        policy = None
        planned = set()   # 이번 이동에서 이미 배정된 목적지 (대소문자 무시)
        for src, folder, dt, reliable in self.plan:
            dst_dir = os.path.join(self.plan_root, *folder.split("/"))
            dst = os.path.join(dst_dir, os.path.basename(src))
            key = os.path.normcase(os.path.abspath(dst))
            if os.path.normcase(os.path.abspath(src)) == key:
                continue
            action = "move"
            if key in planned:
                # 이번에 함께 옮기는 다른 파일과 이름이 겹침 (서로 다른 폴더의
                # 같은 이름 파일) — 둘 다 원본이므로 묻지 않고 번호를 붙여 보존.
                # '덮어쓰기'를 적용하면 방금 옮긴 파일이 휴지통으로 가 버린다.
                action = "rename"
            elif os.path.exists(dst):
                act = policy
                if act is None:
                    act, apply_all = self._ask_conflict(src, dst)
                    if act == "cancel":
                        return None
                    if apply_all:
                        policy = act
                if act == "skip":
                    ops.append((src, dst, "skip"))
                    continue
                action = act   # rename | overwrite
            planned.add(key)
            ops.append((src, dst, action))
        return ops

    def run_move(self):
        if not self.plan:
            QMessageBox.information(self, L("안내", "Notice"), L("먼저 분석을 실행하세요.", "Run an analysis first."))
            return
        r = QMessageBox.question(
            self, L("확인", "Confirm"),
            L(f"{len(self.plan)}개 파일을 촬영일 폴더로 이동합니다.\n"
            f"위치: {self.plan_root}\n계속할까요?",
                f"{len(self.plan)} files will be moved into capture-date folders.\n"
            f"Location: {self.plan_root}\nContinue?"),
            QMessageBox.Yes | QMessageBox.No)
        if r != QMessageBox.Yes:
            return
        ops = self._resolve_conflicts()   # 충돌 질문은 이동 시작 전에 모두 처리
        if ops is None:
            return
        if not ops:
            QMessageBox.information(self, L("안내", "Notice"), L("이동할 파일이 없습니다.", "There are no files to move."))
            return

        # 실제 이동은 백그라운드에서 (창 멈춤 방지, 취소 가능)
        self._stop_thumbs()
        self._set_busy(True)
        root = self.plan_root

        def work(progress, should_stop, fraction):
            moved = skipped = 0
            failed, moves = [], []
            stopped = False
            total = len(ops)
            for i, (src, dst, action) in enumerate(ops, 1):
                if should_stop():
                    stopped = True
                    break
                try:
                    if action == "skip":
                        skipped += 1
                    else:
                        if (action == "overwrite" and os.path.exists(dst)
                                and send2trash is not None):
                            # 기존 파일은 휴지통으로 (실수해도 복구 가능).
                            # send2trash가 없으면 영구 삭제하지 않고
                            # 아래에서 번호를 붙여 둘 다 보존한다.
                            send2trash(os.path.abspath(dst))
                        os.makedirs(os.path.dirname(dst), exist_ok=True)
                        d = dst
                        if os.path.exists(d):   # rename 또는 예상 밖 충돌
                            d = unique_path(d)
                        shutil.move(src, d)
                        moves.append((src, d))
                        moved += 1
                except Exception as e:
                    failed.append(f"{os.path.basename(src)}: {e}")
                if i % 10 == 0 or i == total:
                    progress(L(f"이동 중…  {i}/{total}", f"Moving…  {i}/{total}"))
                    fraction(i, total)
            return {"moved": moved, "skipped": skipped, "failed": failed,
                    "moves": moves, "stopped": stopped, "root": root}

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
            self.undo_stack.append((root, moves))
            self.btn_undo.setEnabled(True)
        # 형식을 바꿔 재정리한 경우 등, 비게 된 '옛 날짜 폴더'를 정리
        cleaned = remove_empty_date_dirs(
            {os.path.dirname(s) for s, _d in moves}, root)
        self.analyze()
        if res["stopped"]:
            msg = L(f"중단됨 — {res['moved']}개만 이동했습니다.",
                f"Stopped — only {res['moved']} files were moved.")
        else:
            msg = L(f"{res['moved']}개 이동 완료.", f"Moved {res['moved']} files.")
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
        root, moves = self.undo_stack[-1]
        r = QMessageBox.question(
            self, L("실행 취소", "Undo"),
            L(f"가장 최근에 이동한 {len(moves)}개 파일을 원래 위치로 되돌립니다.\n계속할까요?",
                f"The {len(moves)} files moved most recently will be put back where they were.\nContinue?"),
            QMessageBox.Yes | QMessageBox.No)
        if r != QMessageBox.Yes:
            return
        self._stop_thumbs()
        self._set_busy(True)
        rev = list(reversed(moves))

        def work(progress, should_stop, fraction):
            restored, failed = 0, []
            left = []          # 되돌리지 못한 (src, dst) — 재시도용
            made_dirs = set()
            total = len(rev)
            for i, (src, dst) in enumerate(rev, 1):
                if should_stop():
                    left.extend(rev[i - 1:])   # 아직 시도 안 한 것들
                    break
                try:
                    if not os.path.exists(dst):
                        failed.append(
                            L(f"{os.path.basename(dst)}: 파일이 그 위치에 없음",
                                f"{os.path.basename(dst)}: the file is no longer there"))
                        continue   # 복구 불가 — 기록에서 제외
                    if os.path.exists(src):
                        failed.append(
                            L(f"{os.path.basename(dst)}: 원래 위치에 같은 이름 파일이 있음",
                                f"{os.path.basename(dst)}: a file with the same name is in the original location"))
                        left.append((src, dst))
                        continue
                    os.makedirs(os.path.dirname(src), exist_ok=True)
                    shutil.move(dst, src)
                    made_dirs.add(os.path.dirname(dst))
                    restored += 1
                except Exception as e:
                    failed.append(f"{os.path.basename(dst)}: {e}")
                    left.append((src, dst))
                if i % 10 == 0 or i == total:
                    progress(L(f"되돌리는 중…  {i}/{total}", f"Putting back…  {i}/{total}"))
                    fraction(i, total)
            return {"restored": restored, "failed": failed, "left": left,
                    "dirs": made_dirs, "root": root}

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
            self.undo_stack.append((res["root"], list(reversed(res["left"]))))
        # 비게 된 날짜 폴더 정리 (날짜 이름 폴더만, root 안쪽에서만)
        remove_empty_date_dirs(res["dirs"], res["root"])
        self.analyze()
        msg = L(f"{res['restored']}개 파일을 원래 위치로 되돌렸습니다.",
            f"Put {res['restored']} files back where they were.")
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

        다른 폴더로 바뀌면 지난 스캔 결과는 비운다 (작업 중이 아닐 때만).
        """
        changed = (os.path.normcase(os.path.abspath(path))
                   != os.path.normcase(os.path.abspath(self.root or ".")))
        self.root = path
        self.lbl_path.setText(path)
        if changed and not getattr(self, "_busy", False) and self.folder_checks:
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
        self._set_busy(False)
        self.lbl_status.setText(L(f"스캔 오류: {msg}", f"Scan error: {msg}"))

    def _on_scan_done(self, folders_data):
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
        r = QMessageBox.question(
            self, L("확인", "Confirm"),
            L(f"{len(paths)}개 폴더를 (안의 모든 파일 포함) 휴지통으로 보냅니다.\n계속할까요?",
                f"{len(paths)} folders (with everything inside) will be sent to the Recycle Bin.\nContinue?"),
            QMessageBox.Yes | QMessageBox.No)
        if r != QMessageBox.Yes:
            return

        # 폴더가 크면 오래 걸리므로 백그라운드에서 (취소 가능)
        self._stop_thumbs()
        self._set_busy(True)

        def work(progress, should_stop, fraction):
            done, failed = 0, []
            total = len(paths)
            for i, p in enumerate(paths, 1):
                if should_stop():
                    return {"done": done, "failed": failed, "stopped": True}
                progress(L(f"휴지통으로 보내는 중…  {i}/{total}",
                    f"Sending to Recycle Bin…  {i}/{total}"))
                fraction(i, total)
                try:
                    send2trash(os.path.abspath(p))
                    done += 1
                except Exception as e:
                    failed.append(f"{os.path.basename(p)}: {e}")
            return {"done": done, "failed": failed, "stopped": False}

        self.op_worker = OpWorker(work)
        self.op_worker.progress.connect(self._on_worker_msg)
        self.op_worker.fraction.connect(self._on_fraction)
        self.op_worker.done.connect(self._on_trash_done)
        self.op_worker.failed.connect(self._on_scan_failed)
        self.op_worker.start()

    def _on_trash_done(self, res):
        self._set_busy(False)
        self.scan()
        msg = L(f"{res['done']}개 폴더를 휴지통으로 보냈습니다.",
            f"Sent {res['done']} folders to the Recycle Bin.")
        if res["stopped"]:
            msg = L(f"중단됨 — {res['done']}개 폴더만 휴지통으로 보냈습니다.",
                f"Stopped — only {res['done']} folders were sent to the Recycle Bin.")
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
· imageio-ffmpeg — BSD-2 · FFmpeg — LGPL-2.1+<br><br>
"""

_WINDOWS = []   # 언어를 바꿔 새로 만든 창을 붙잡아 둔다 (참조가 없으면 사라짐)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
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
            if getattr(old_tab, "undo_stack", None):
                new_tab.undo_stack = old_tab.undo_stack
                new_tab.btn_undo.setEnabled(True)
        _WINDOWS[:] = [new]
        new.show()
        self.close()
        self.deleteLater()

    def show_about(self):
        QMessageBox.about(self, L("Photo Culler 정보", "About Photo Culler"), about_text())

    def closeEvent(self, e):
        for i in range(self.tabs.count()):
            tab = self.tabs.widget(i)
            for attr in ("scan_worker", "worker", "op_worker"):
                wk = getattr(tab, attr, None)
                if wk is not None and wk.isRunning():
                    wk.stop()
                    if attr == "op_worker":
                        wk.wait()       # 옮기던 파일 하나는 끝까지 마무리
                    else:
                        wk.wait(5000)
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
