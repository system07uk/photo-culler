# -*- coding: utf-8 -*-
"""Photo Culler 기능 시험 — 파일을 옮기고 지우는 동작을 임시 폴더에서 확인한다.

실행 (프로그램 폴더에서):
  python -m unittest discover -s tests -v

실제 사진·휴지통·사용자 설정은 건드리지 않는다: 파일은 임시 폴더에 만들고,
휴지통은 가짜 폴더로 바꾸고, 설정은 시험용 이름으로 저장한다.
"""
import ctypes
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime, timezone

sys.dont_write_bytecode = True
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import photo_culler as pc                                       # noqa: E402
from PIL import Image                                           # noqa: E402
from PySide6.QtCore import QSettings                            # noqa: E402
from PySide6.QtWidgets import (QAbstractButton, QApplication,   # noqa: E402
                               QFileDialog, QLabel, QMessageBox, QWidget)

app = QApplication.instance() or QApplication([])
app.setOrganizationName("PhotoCullerTest")
app.setApplicationName("PhotoCullerTest")

J = os.path.join
JUN30 = "2025:06:30 10:00:00"
JUL01 = "2025:07:01 09:00:00"


def write(path, data=b"x"):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)
    return path


def read(path):
    with open(path, "rb") as f:
        return f.read()


def jpg(path, when=None, color=(90, 120, 200), tag=0x9003):
    """작은 JPG. when = EXIF 시각 (tag 0x9003 = 촬영, 0x0132 = 저장)."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    ex = Image.Exif()
    if when and tag == 0x0132:
        ex[tag] = when
    elif when:
        ex.get_ifd(0x8769)[tag] = when
    Image.new("RGB", (60, 40), color).save(path, "JPEG", exif=ex)
    return path


def tiff(when):
    """EXIF 촬영 시각만 든 최소 TIFF (가짜 CR2·NEF용)."""
    s = when.encode() + b"\0"
    return (b"II*\0" + struct.pack("<I", 8)
            + struct.pack("<H", 1) + struct.pack("<HHII", 0x8769, 4, 1, 26) + struct.pack("<I", 0)
            + struct.pack("<H", 1) + struct.pack("<HHII", 0x9003, 2, 20, 44) + struct.pack("<I", 0)
            + s)


def raw(path, when=None):
    return write(path, tiff(when) if when else b"RAW" * 50)


def box(kind, body):
    return struct.pack(">I4s", len(body) + 8, kind) + body


def files(folder):
    return sorted(os.path.relpath(J(d, f), folder).replace(os.sep, "/")
                  for d, _s, fs in os.walk(folder) for f in fs)


class Base(unittest.TestCase):
    lang = "ko"

    def setUp(self):
        QSettings().clear()
        pc.set_language(self.lang)
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix="pc_test_"))
        self.bin = J(self.tmp, "_bin")
        os.makedirs(self.bin)
        self.root = J(self.tmp, "photos")
        os.makedirs(self.root)
        self.trashed, self.msgs, self.asked = [], [], []
        self.saved = [(pc, n, getattr(pc, n)) for n in
                      ("_shell_recycle", "can_recycle", "is_cloud_placeholder", "safe_move",
                       "load_thumb_bytes")]
        self.saved += [(QMessageBox, n, getattr(QMessageBox, n)) for n in
                       ("information", "warning", "critical", "question")]
        self.saved.append((QFileDialog, "getSaveFileName", QFileDialog.getSaveFileName))

        def fake(path):
            self.trashed.append(path)
            shutil.move(path, J(self.bin, f"{len(self.trashed)}_{os.path.basename(path)}"))
        pc._shell_recycle = fake
        pc.can_recycle = lambda p: True
        for n in ("information", "warning", "critical"):
            setattr(QMessageBox, n, staticmethod(
                lambda *a, _n=n, **k: self.msgs.append((_n, a[2])) or self.answer))
        QMessageBox.question = staticmethod(
            lambda *a, **k: self.asked.append(a[2]) or self.answer)
        self.answer = QMessageBox.Yes
        self.win = pc.MainWindow()
        self.win.show()
        self.cull, self.fold, self.date = [self.win.tabs.widget(i) for i in range(3)]

    def tearDown(self):
        for w in [self.win] + pc._WINDOWS:
            try:
                w.close()
            except RuntimeError:
                pass
        pc._WINDOWS.clear()
        for obj, name, val in self.saved:
            setattr(obj, name, val)
        app.processEvents()
        QSettings().clear()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def p(self, *parts):
        return J(self.root, *parts)

    def pump(self, seconds):
        end = time.time() + seconds
        while time.time() < end:
            app.processEvents()
            time.sleep(.002)

    def wait(self, tab, thumbs=True):
        end = time.time() + 30
        while time.time() < end:
            app.processEvents()
            time.sleep(.002)
            names = ("scan_worker", "op_worker") + (("worker",) if thumbs else ())
            if not tab._busy and not any(
                    getattr(tab, n) is not None and getattr(tab, n).isRunning() for n in names):
                self.pump(.03)
                if not tab._busy:
                    return
        self.fail("작업이 끝나지 않음")

    def scan(self, folder=None, tab=None):
        tab = tab or self.cull
        tab.set_folder(folder or self.root)
        tab.scan()
        self.wait(tab)
        return sorted(os.path.basename(x) for x in tab.checked_paths())

    def analyze(self, choice="rename", folder=None):
        self.conflicts = []
        self.date._ask_conflict = lambda *a: self.conflicts.append(a) or (choice, True)
        self.date.chk_recursive.setChecked(True)
        self.date.set_folder(folder or self.root)
        self.date.analyze()
        self.wait(self.date)

    def sort(self, choice="rename"):
        self.analyze(choice)
        self.date.run_move()
        self.wait(self.date)


class CullTests(Base):
    def test_only_images_with_raw_are_candidates(self):
        jpg(self.p("A.JPG")); raw(self.p("A.CR3")); jpg(self.p("solo.jpg"))
        raw(self.p("B.NEF")); jpg(self.p("sub", "B.jpg"))       # 다른 폴더는 짝이 아님
        self.assertEqual(self.scan(), ["A.JPG"])
        self.cull.send_trash(); self.wait(self.cull)
        self.assertEqual(files(self.root), ["A.CR3", "B.NEF", "solo.jpg", "sub/B.jpg"])
        self.assertIn(self.root, self.asked[0])                 # 확인 창에 위치 표시

    def test_jpg_exported_later_from_the_raw_is_a_candidate(self):
        """Lightroom 등에서 나중에 만든 JPG도 같은 폴더·같은 이름이면 짝이다."""
        for n in ("full", "stripped", "shifted"):
            raw(self.p(n + ".cr2"), JUN30)
        ex = Image.Exif(); ex[0x0132] = "2026:12:01 21:00:00"; ex[0x0131] = "Adobe Lightroom"
        ex.get_ifd(0x8769)[0x9003] = JUN30
        ex.get_ifd(0x8769)[0x9004] = "2026:12:01 21:00:00"
        Image.new("RGB", (60, 40)).save(self.p("full.jpg"), "JPEG", exif=ex)
        ex = Image.Exif(); ex[0x0132] = "2026:12:01 21:00:00"           # 촬영 정보를 빼고 내보냄
        Image.new("RGB", (60, 40)).save(self.p("stripped.jpg"), "JPEG", exif=ex)
        jpg(self.p("shifted.jpg"), "2025:06:30 11:00:00")               # 촬영 시각을 고쳐서 내보냄
        self.assertEqual(self.scan(), ["full.jpg", "shifted.jpg", "stripped.jpg"])

    def test_jpg_is_kept_when_raw_disappeared_after_scan(self):
        jpg(self.p("A.jpg")); raw(self.p("A.cr2"))
        self.scan(); os.remove(self.p("A.cr2"))
        self.cull.send_trash(); self.wait(self.cull)
        self.assertEqual(files(self.root), ["A.jpg"])
        self.assertIn("RAW", self.msgs[-1][1])

    def test_folder_change_during_scan_discards_the_scan(self):
        old, new = self.p("old"), self.p("new"); os.makedirs(new)
        jpg(J(old, "A.jpg")); raw(J(old, "A.cr2")); jpg(J(old, "D", "x.jpg"))
        for tab in (self.cull, self.fold):
            tab.set_folder(old); tab.scan()
            self.win._sync_folder(new, self.date)
            self.pump(.5); self.wait(tab)
            self.assertEqual(tab.checked_paths(), [])
            self.assertIn("바뀌어", tab.lbl_status.text())

    def test_no_recycle_bin_needs_explicit_consent(self):
        pc.can_recycle = lambda p: False
        jpg(self.p("A.jpg")); raw(self.p("A.cr2")); self.scan()
        self.answer = QMessageBox.No
        self.cull.send_trash(); self.wait(self.cull)
        self.assertEqual(files(self.root), ["A.cr2", "A.jpg"])
        self.assertIn("되살릴 수 없습니다", self.msgs[-1][1])
        self.answer = QMessageBox.Yes
        self.cull.send_trash(); self.wait(self.cull)
        self.assertEqual(files(self.root), ["A.cr2"])
        self.assertIn("영구 삭제했습니다", self.msgs[-1][1])
        self.assertEqual(self.trashed, [])

    def test_folder_change_while_thumbnails_load(self):
        orig = pc.load_thumb_bytes
        pc.load_thumb_bytes = lambda *a, **k: (time.sleep(.03), orig(*a, **k))[1]
        for i in range(10):
            jpg(self.p(f"{i}.jpg")); raw(self.p(f"{i}.cr2"))
        self.cull.set_folder(self.root); self.cull.scan(); self.wait(self.cull, thumbs=False)
        self.cull.set_folder(self.bin); self.pump(.3)
        self.assertEqual(self.cull.lbl_status.text(), "")


class FolderTests(Base):
    def test_deletes_only_marker_folders(self):
        jpg(self.p("t", "D", "1.jpg")); jpg(self.p("t", "D", "D", "2.jpg"))
        jpg(self.p("u", "d", "3.jpg")); jpg(self.p("u", "Dx", "4.jpg"))
        self.assertEqual(self.scan(tab=self.fold), ["D", "d"])
        self.fold.send_trash(); self.wait(self.fold)
        self.assertEqual(files(self.root), ["u/Dx/4.jpg"])

    @unittest.skipUnless(os.name == "nt", "Windows 전용")
    def test_bat_with_percent_in_path(self):
        top = self.p("100%TEMP% & (x)")
        jpg(J(top, "D", "1.jpg")); jpg(J(top, "keep", "2.jpg"))
        self.scan(top, self.fold)
        bat = J(self.tmp, "del.bat")
        QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (bat, ""))
        self.fold.export_bat()
        subprocess.run(["cmd", "/c", bat], stdin=subprocess.DEVNULL, capture_output=True)
        self.assertEqual(files(top), ["keep/2.jpg"])


    def test_half_deleted_folder_is_reported_as_such(self):
        pc.can_recycle = lambda p: False
        for n in "abc":
            jpg(self.p("D", n + ".jpg"))
        os.chmod(self.p("D", "b.jpg"), 0o444)
        try:
            self.scan(tab=self.fold); self.fold.send_trash(); self.wait(self.fold)
            self.assertIn("이미 지워졌을 수", self.msgs[-1][1])
        finally:
            os.chmod(self.p("D", "b.jpg"), 0o666)


class SortTests(Base):
    def test_different_shots_with_one_name_never_become_a_pair(self):
        only = read(jpg(self.p("a", "IMG_2.jpg"), JUN30, (255, 0, 0)))
        jpg(self.p("b", "IMG_2.jpg"), "2025:06:30 15:00:00", (0, 0, 255))
        raw(self.p("b", "IMG_2.cr2"), "2025:06:30 15:00:00")
        self.sort()
        self.assertEqual(files(self.root), ["25_0630/IMG_2 (2).cr2", "25_0630/IMG_2 (2).jpg",
                                            "25_0630/IMG_2.jpg"])
        self.assertEqual(read(self.p("25_0630", "IMG_2.jpg")), only)
        self.assertEqual(self.scan(), ["IMG_2 (2).jpg"])

    def test_raw_and_jpg_from_separate_folders_stay_a_pair(self):
        raw(self.p("RAW", "IMG_1.cr2"), JUN30); jpg(self.p("JPG", "IMG_1.jpg"), JUN30)
        self.sort()
        self.assertEqual(files(self.root), ["25_0630/IMG_1.cr2", "25_0630/IMG_1.jpg"])

    def test_new_photo_does_not_pair_with_raw_already_there(self):
        raw(self.p("25_0630", "IMG_1.cr2"), "2025:06:30 08:00:00"); jpg(self.p("IMG_1.jpg"), JUN30)
        self.sort()
        self.assertEqual(files(self.root), ["25_0630/IMG_1 (2).jpg", "25_0630/IMG_1.cr2"])

    def test_rename_keeps_raw_jpg_and_edits_together(self):
        for d, t in (("new", JUN30), ("25_0630", "2025:06:30 08:00:00")):
            raw(self.p(d, "P.cr2"), t); jpg(self.p(d, "P.jpg"), t)
        write(self.p("new", "P.xmp")); write(self.p("new", "P.cr2.xmp"))
        self.sort("rename")
        self.assertEqual(files(self.root), [
            "25_0630/P (2).cr2", "25_0630/P (2).cr2.xmp", "25_0630/P (2).jpg",
            "25_0630/P (2).xmp", "25_0630/P.cr2", "25_0630/P.jpg"])
        self.assertEqual(len(self.conflicts), 1)        # 한 묶음에 한 번만 묻는다

    def test_skip_leaves_the_whole_set(self):
        jpg(self.p("P.jpg"), JUN30); raw(self.p("P.cr2"), JUN30); jpg(self.p("25_0630", "P.jpg"), JUN30)
        self.sort("skip")
        self.assertEqual(files(self.root), ["25_0630/P.jpg", "P.cr2", "P.jpg"])

    def test_sidecars_move_and_come_back(self):
        jpg(self.p("A.jpg"), JUN30); write(self.p("A.xmp")); write(self.p("other.xmp"))
        before = files(self.root)
        self.sort()
        self.assertEqual(files(self.root), ["25_0630/A.jpg", "25_0630/A.xmp", "other.xmp"])
        self.date.undo_move(); self.wait(self.date)
        self.assertEqual(files(self.root), before)

    def test_overwrite_sends_only_the_old_file_to_the_bin(self):
        new = read(jpg(self.p("q.jpg"), JUN30)); jpg(self.p("25_0630", "q.jpg"), JUN30, (1, 1, 1))
        self.sort("overwrite")
        self.assertEqual(files(self.root), ["25_0630/q.jpg"])
        self.assertEqual(read(self.p("25_0630", "q.jpg")), new)
        self.assertEqual(self.trashed, [self.p("25_0630", "q.jpg")])

    def test_overwrite_keeps_old_file_when_source_is_gone_or_in_use(self):
        jpg(self.p("q.jpg"), JUN30); old = read(jpg(self.p("25_0630", "q.jpg"), JUN30, (1, 1, 1)))
        self.analyze("overwrite"); os.remove(self.p("q.jpg"))
        self.date.run_move(); self.wait(self.date)
        self.assertEqual(files(self.root), ["25_0630/q.jpg"])
        jpg(self.p("q.jpg"), JUN30); self.analyze("overwrite")
        with InUse(self.p("q.jpg")):
            self.date.run_move(); self.wait(self.date)
        self.assertEqual(files(self.root), ["25_0630/q.jpg", "q.jpg"])
        self.assertEqual(read(self.p("25_0630", "q.jpg")), old)
        self.assertEqual(self.trashed, [])

    def test_target_that_is_itself_moving_is_not_overwritten(self):
        x = read(jpg(self.p("25_0629", "m.jpg"), JUN30, (255, 0, 0)))
        y = read(jpg(self.p("25_0630", "m.jpg"), JUL01, (0, 255, 0)))
        self.sort("overwrite")
        self.assertEqual(files(self.root), ["25_0630/m.jpg", "25_0701/m.jpg"])
        self.assertEqual((read(self.p("25_0630", "m.jpg")), read(self.p("25_0701", "m.jpg"))), (x, y))
        self.assertEqual((self.trashed, self.conflicts), ([], []))

    def test_swapped_files_are_both_kept(self):
        a = read(jpg(self.p("25_0701", "m.jpg"), JUN30, (255, 0, 0)))
        b = read(jpg(self.p("25_0630", "m.jpg"), JUL01, (0, 255, 0)))
        self.sort("overwrite")
        self.assertEqual(sorted(read(self.p(f)) for f in files(self.root)), sorted([a, b]))
        self.assertEqual(len([f for f in files(self.p("25_0630")) if f.startswith("m")]), 1)
        self.assertEqual(self.trashed, [])

    def test_file_in_use_leaves_the_set_where_it_was(self):
        jpg(self.p("A.jpg"), JUN30); raw(self.p("A.cr2"), JUN30)
        self.analyze()
        with InUse(self.p("A.cr2")):
            self.date.run_move(); self.wait(self.date)
        self.assertEqual(files(self.root), ["A.cr2", "A.jpg"])
        self.assertEqual(self.date.undo_stack, [])

    def test_failure_halfway_rolls_the_set_back(self):
        jpg(self.p("A.jpg"), JUN30); raw(self.p("A.cr2"), JUN30)
        orig = pc.safe_move

        def flaky(s, d):
            if s.endswith(".jpg") and "25_0630" in d:
                raise OSError("boom")
            orig(s, d)
        pc.safe_move = flaky
        self.sort()
        self.assertEqual(files(self.root), ["A.cr2", "A.jpg"])

    def test_thumbnails_of_another_tab_do_not_block_a_move(self):
        for i in range(20):
            jpg(self.p(f"{i}.jpg"), JUN30); raw(self.p(f"{i}.cr2"), JUN30)
        self.analyze()
        # 썸네일을 천천히 읽는 중 = 파일을 계속 열어 둔 상태
        def slow(path, *a, **k):
            with InUse(path):
                time.sleep(.2)
            return None, "x"
        pc.load_thumb_bytes = slow
        self.cull.set_folder(self.root); self.cull.scan(); self.wait(self.cull, thumbs=False)
        self.date.run_move(); self.wait(self.date)
        self.assertEqual(len(files(self.p("25_0630"))), 40)

    def test_occupied_place_does_not_block_older_undo(self):
        jpg(self.p("A.jpg"), JUN30); self.sort()
        jpg(self.p("B.jpg"), JUN30); self.sort()
        jpg(self.p("B.jpg"), JUN30, (5, 5, 5))
        for _ in range(2):
            self.date.undo_move(); self.wait(self.date)
        self.assertEqual(files(self.root), ["A.jpg", "B (2).jpg", "B.jpg"])

    def test_locked_file_can_be_skipped_to_reach_older_undo(self):
        jpg(self.p("A.jpg"), JUN30); self.sort()
        jpg(self.p("B.jpg"), JUN30); self.sort()
        with InUse(self.p("25_0630", "B.jpg")):
            self.date.undo_move(); self.wait(self.date)     # 질문에 '예' = 건너뛰기
            self.date.undo_move(); self.wait(self.date)
        self.assertEqual(files(self.root), ["25_0630/B.jpg", "A.jpg"])

    def test_undo_keeps_the_set_together_when_its_place_is_taken(self):
        for n in ("A.jpg", "A.cr2"):
            (jpg if n.endswith("jpg") else raw)(self.p(n), JUN30)
        write(self.p("A.xmp")); self.sort()
        other = read(jpg(self.p("A.jpg"), JUL01, (9, 9, 9)))
        self.date.undo_move(); self.wait(self.date)
        self.assertEqual(files(self.root), ["A (2).cr2", "A (2).jpg", "A (2).xmp", "A.jpg"])
        self.assertEqual(read(self.p("A.jpg")), other)

    def test_undo_number_does_not_meet_another_photos_raw(self):
        raw(self.p("M (2).cr2"), JUL01); jpg(self.p("M.jpg"), JUN30); self.sort()
        jpg(self.p("M.jpg"), "2025:01:01 00:00:00")
        self.date.undo_move(); self.wait(self.date)
        stems = [os.path.splitext(f)[0] for f in files(self.root)]
        self.assertEqual((len(stems), len(set(stems))), (3, 3), files(self.root))

    def test_undo_returns_beside_the_partner_that_stayed(self):
        jpg(self.p("25_0630", "A.jpg"), JUL01); raw(self.p("25_0630", "A.cr2"), JUN30)
        before = files(self.root); self.sort()
        self.assertEqual(files(self.root), ["25_0630/A.cr2", "25_0701/A.jpg"])
        self.date.undo_move(); self.wait(self.date)
        self.assertEqual(files(self.root), before)

    def test_undo_record_survives_a_missing_drive(self):
        jpg(self.p("A.jpg"), JUN30); self.sort()
        os.rename(self.root, self.root + "_off")
        self.date.undo_move(); self.wait(self.date)
        os.rename(self.root + "_off", self.root)
        self.date.undo_move(); self.wait(self.date)
        self.assertEqual(files(self.root), ["A.jpg"])

    def test_old_plan_is_gone_after_a_move_even_if_reanalysis_is_cancelled(self):
        jpg(self.p("25_0629", "m.jpg"), JUN30); jpg(self.p("25_0630", "m.jpg"), JUL01)
        self.analyze()
        orig = self.date.analyze
        self.date.analyze = lambda: (orig(), self.date._cancel_scan())
        self.date.run_move(); self.wait(self.date)
        after = files(self.root)
        self.assertEqual(self.date.plan, [])
        self.date.run_move(); self.wait(self.date)
        self.assertEqual(files(self.root), after)

    def test_overwrite_cannot_create_a_false_pair(self):
        jpg(self.p("P.jpg"), JUN30)
        jpg(self.p("25_0630", "P.jpg"), "2025:06:30 08:00:00"); raw(self.p("25_0630", "P.cr2"))
        self.sort("overwrite")
        self.assertEqual(files(self.root), ["25_0630/P (2).jpg", "25_0630/P.cr2", "25_0630/P.jpg"])
        self.assertEqual(self.trashed, [])
        self.assertIs(self.conflicts[0][3], False)      # 덮어쓰기를 권하지 않음

    def test_overwrite_is_fine_for_the_same_shot(self):
        jpg(self.p("P.jpg"), JUN30, (7, 7, 7))
        jpg(self.p("25_0630", "P.jpg"), JUN30); raw(self.p("25_0630", "P.cr2"), JUN30); write(self.p("25_0630", "P.xmp"))
        self.sort("overwrite")
        self.assertEqual(files(self.root), ["25_0630/P.cr2", "25_0630/P.jpg", "25_0630/P.xmp"])
        self.assertEqual(len(self.trashed), 1)

    def test_live_photo_video_follows_the_photo(self):
        t = int(datetime(2025, 7, 1, 3, 0).timestamp()) + 2082844800
        body = struct.pack(">IIIII", 0, t, 0, 1000, 1000) + b"\0" * 80
        jpg(self.p("IMG_1.jpg"), "2025:06:30 18:00:00")
        write(self.p("IMG_1.mov"), box(b"ftyp", b"qt  \0\0\0\0") + box(b"moov", box(b"mvhd", body)))
        self.sort()
        self.assertEqual(files(self.root), ["25_0630/IMG_1.jpg", "25_0630/IMG_1.mov"])

    def test_pair_without_any_date_stays_together(self):
        for f, day in ((jpg(self.p("A.jpg")), 9), (raw(self.p("A.cr2")), 1)):
            t = datetime(2025, 6, day, 12).timestamp(); os.utime(f, (t, t))
        self.sort()
        self.assertEqual(files(self.root), ["25_0601/A.cr2", "25_0601/A.jpg"])

    def test_cancelled_scan_does_not_block_a_move(self):
        jpg(self.p("A.jpg"), JUN30); raw(self.p("A.cr2"), JUN30); self.analyze()
        orig = pc.cull_candidates

        def slow(*a, **k):
            with InUse(self.p("A.cr2")):
                time.sleep(.3)
            return orig(*a, **k)
        pc.cull_candidates = slow
        try:
            self.cull.set_folder(self.root); self.cull.scan(); self.pump(.1); self.cull.scan()
            self.date.run_move(); self.wait(self.date)
        finally:
            pc.cull_candidates = orig
        self.assertEqual(files(self.root), ["25_0630/A.cr2", "25_0630/A.jpg"])

    def test_many_photos_of_one_name_are_fast(self):
        plan = []
        for i in range(600):
            f = write(self.p(f"d{i}", "image.jpg"), b"%d" % i)
            plan.append((f, "25_0630", datetime(2025, 6, 30, 1) + (datetime(2025, 1, 1, 0, 1) - datetime(2025, 1, 1)) * i, True))
        t = time.time()
        res = pc.run_move_groups(pc.resolve_move_conflicts(pc.build_move_groups(plan, self.root), None),
                                 lambda m: 0, lambda: False, lambda a, b: 0)
        self.assertEqual((res["moved"], len(files(self.p("25_0630")))), (600, 600))
        self.assertLess(time.time() - t, 8)

    def test_confirmation_counts_only_files_that_move(self):
        jpg(self.p("A.jpg"), JUN30); jpg(self.p("25_0630", "B.jpg"), JUN30)
        self.analyze(); self.date.run_move(); self.wait(self.date)
        self.assertTrue(self.asked[0].startswith("1개"), self.asked[0])

    def test_emptied_user_folder_is_kept(self):
        jpg(self.p("trip", "A.jpg"), JUN30); self.sort()
        self.assertTrue(os.path.isdir(self.p("trip")))


class DateTests(Base):
    WANT = datetime(2025, 6, 30, 10)

    def test_jpeg(self):
        self.assertEqual(pc.capture_date_ex(jpg(self.p("a.jpg"), JUN30)), (self.WANT, True))

    def test_saved_time_is_not_trusted(self):
        self.assertEqual(pc.capture_date_ex(jpg(self.p("a.jpg"), JUN30, tag=0x0132)), (self.WANT, False))

    def test_nonsense_year(self):
        self.assertFalse(pc.capture_date_ex(jpg(self.p("a.jpg"), "0001:01:01 00:00:00"))[1])

    def test_cr3(self):
        s = JUN30.encode() + b"\0"
        cmt2 = b"II*\0" + struct.pack("<IHHHIII", 8, 1, 0x9003, 2, 20, 26, 0) + s
        uuid = bytes.fromhex("85c0b687820f11e08111f4ce462b6a48")
        data = box(b"ftyp", b"crx \0\0\0\1crx isom") + box(
            b"moov", box(b"uuid", uuid + box(b"CNCV", b"x" * 30) + box(b"CMT1", b"II*\0") + box(b"CMT2", cmt2)))
        self.assertEqual(pc.capture_date_ex(write(self.p("a.cr3"), data)), (self.WANT, True))

    def test_raf(self):
        j = read(jpg(self.p("a.jpg"), JUN30))
        head = b"FUJIFILMCCD-RAW 0201".ljust(84, b"\0") + struct.pack(">II", 148, len(j))
        self.assertEqual(pc.capture_date_ex(write(self.p("a.raf"), head.ljust(148, b"\0") + j)), (self.WANT, True))

    @unittest.skipUnless(pc.HEIF_OK, "pillow-heif 필요")
    def test_heif(self):
        ex = Image.Exif(); ex.get_ifd(0x8769)[0x9003] = JUN30
        Image.new("RGB", (64, 64)).save(self.p("a.heic"), "HEIF", exif=ex.tobytes())
        for brand in (b"heic", b"heix"):
            d = bytearray(read(self.p("a.heic"))); d[8:12] = brand
            self.assertEqual(pc.capture_date_ex(write(self.p("b.heic"), bytes(d))), (self.WANT, True))

    def test_video_time_is_local(self):
        t = int(datetime(2025, 8, 1, 20, 30, tzinfo=timezone.utc).timestamp())
        body = struct.pack(">IIIII", 0, t + 2082844800, 0, 1000, 1000) + b"\0" * 80
        path = write(self.p("v.mp4"), box(b"ftyp", b"isom\0\0\0\0") + box(b"moov", box(b"mvhd", body)))
        self.assertEqual(pc.capture_date_ex(path), (datetime.fromtimestamp(t), True))

    def test_pair_goes_to_one_folder_when_only_jpg_has_a_date(self):
        jpg(self.p("A.jpg"), JUN30); raw(self.p("A.x3f"))
        self.sort()
        self.assertEqual(files(self.root), ["25_0630/A.jpg", "25_0630/A.x3f"])

    def test_online_only_files_are_never_opened(self):
        jpg(self.p("A.jpg"), JUN30); raw(self.p("A.cr2"), JUN30); jpg(self.p("B.jpg"), JUN30)
        pc.is_cloud_placeholder = lambda p: p.endswith(".cr2")
        opened, real_open = [], open
        pc.open = lambda f, *a, **k: opened.append(str(f)) or real_open(f, *a, **k)
        try:
            self.analyze()
            self.assertTrue(pc.load_thumb_bytes(self.p("A.cr2"))[1].startswith(pc.CLOUD_ERRS))
        finally:
            del pc.open
        self.assertEqual([x for x in opened if x.endswith(".cr2")], [])
        self.assertEqual([os.path.basename(x[0]) for x in self.date.plan], ["B.jpg"])
        self.assertIn("온라인 전용 2개", self.date.lbl_status.text())


class WindowTests(Base):
    def test_language_switch_keeps_choices_and_undo(self):
        jpg(self.p("A.jpg"), JUN30); self.sort()
        self.cull.chk_recursive.setChecked(False); self.fold.ed_marker.setText("trash"); self.date.set_sort("date")
        self.win.change_language("en"); self.pump(.05)
        new = pc._WINDOWS[0]; c, f, d = [new.tabs.widget(i) for i in range(3)]
        self.assertEqual((c.chk_recursive.isChecked(), d.chk_recursive.isChecked(), f.ed_marker.text(), d.sort_mode, d.folder),
                         (False, True, "trash", "date", self.root))
        d.undo_move(); self.wait(d)
        self.assertEqual(files(self.root), ["A.jpg"])

    def test_no_korean_left_in_english(self):
        pc.set_language("en"); w = pc.MainWindow(); dlg = pc.SettingsDialog(w)
        texts = [t for x in (w, dlg) for c in x.findChildren(QWidget)
                 for t in (c.toolTip(), c.text() if isinstance(c, (QLabel, QAbstractButton)) else "")]
        self.assertEqual([t for t in texts if re.search("[가-힣]", t) and not t.startswith("언어")], [])
        w.close()

    def test_closing_during_a_move(self):
        for i in range(30):
            jpg(self.p(f"f{i:02}.jpg"), JUN30)
        self.analyze(); orig = pc.safe_move
        pc.safe_move = lambda s, d: (time.sleep(.03), orig(s, d))
        self.date.run_move(); self.pump(.2)
        self.answer = QMessageBox.No
        self.win.close(); self.assertTrue(self.win.isVisible())     # 아니요 = 계속
        self.answer = QMessageBox.Yes
        self.win.close(); self.pump(1)
        self.assertFalse(self.win.isVisible())
        self.assertFalse(self.date.op_worker.isRunning())
        self.assertEqual(self.msgs, [])                             # 닫은 뒤 안내 창 없음
        self.assertEqual(len([f for f in files(self.root) if f.endswith(".jpg")]), 30)

    def test_other_tab_cannot_start_during_a_move(self):
        for i in range(10):
            jpg(self.p(f"f{i}.jpg"), JUN30)
        self.analyze(); orig = pc.safe_move
        pc.safe_move = lambda s, d: (time.sleep(.03), orig(s, d))
        self.date.run_move(); self.pump(.05)
        self.cull.set_folder(self.root); self.cull.scan()
        self.assertIn("다른 탭", self.msgs[-1][1])
        self.wait(self.date)


@unittest.skipUnless(os.name == "nt", "Windows 전용")
class RecycleBinRules(unittest.TestCase):
    def test_places_without_a_bin(self):
        self.assertTrue(pc.can_recycle(J(tempfile.gettempdir(), "x.jpg")))
        self.assertFalse(pc.can_recycle(r"\\localhost\share\x.jpg"))
        with self.assertRaises(OSError):
            pc.recycle(r"\\localhost\share\x.jpg")

    def test_really_goes_to_the_bin_or_stays(self):
        """진짜 휴지통을 쓰는 유일한 시험 — 빈 파일 하나를 휴지통에 넣는다."""
        path = write(J(tempfile.gettempdir(), "photo_culler 시험 파일.txt"))
        pc.recycle(path)
        self.assertFalse(os.path.exists(path))
        deep = tempfile.mkdtemp()
        try:    # 너무 긴 경로는 휴지통에 못 들어간다 → 지우지 말고 남겨야 함
            folder = "\\\\?\\" + J(deep, "a" * 120, "b" * 120)
            long = write(J(folder, "c" * 40 + ".txt"))
            with self.assertRaises(OSError):
                pc.recycle(long[4:])
            self.assertTrue(os.path.exists(long))
        finally:
            shutil.rmtree("\\\\?\\" + deep, ignore_errors=True)

    def test_manual_links(self):
        try:
            import make_manual
        except ImportError:
            self.skipTest("markdown 필요")
        here = os.path.dirname(os.path.abspath(pc.__file__))
        for src, _dst, lang, title in make_manual.MANUALS:
            with open(J(here, src), encoding="utf-8") as f:
                html = make_manual.render(f.read(), lang, title)
            ids = set(re.findall(r'id="([^"]+)"', html))
            links = re.findall(r'href="#([^"]+)"', html)
            self.assertTrue(links)
            self.assertEqual([x for x in links if x not in ids], [], src)


class InUse:
    """다른 프로그램이 파일을 열어 둔 상황 (삭제·이동 불가)."""

    def __init__(self, path):
        self.path = path

    def __enter__(self):
        k = ctypes.windll.kernel32
        k.CreateFileW.restype = ctypes.c_void_p
        self.h = ctypes.c_void_p(k.CreateFileW(self.path, 0x80000000, 1, None, 3, 0, None))

    def __exit__(self, *a):
        ctypes.windll.kernel32.CloseHandle(self.h)


if __name__ == "__main__":
    unittest.main()
