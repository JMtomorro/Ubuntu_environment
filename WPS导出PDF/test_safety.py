"""Small, offline checks for safe failure. All writes stay in a disposable directory."""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import fitz

import export_pdf
import install
import probe
import wps_pdf
from faces import digest


class GuardTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.file = self.base / "未完成 导出.pdf"
        with fitz.open() as d:
            d.new_page(width=960, height=540).insert_text((100, 100), "fixture")
            d.set_metadata(
                {
                    "creator": "WPS 演示",
                    "creationDate": "D:20260101",
                    "modDate": "D:20260101",
                }
            )
            d.save(self.file)
        self.data = self.file.read_bytes()
        self.state = wps_pdf.stamp(self.file)

    def test_busy(self):
        with self.file.open("ab"):
            self.assertTrue(wps_pdf.writing(self.file))
            self.assertFalse(
                wps_pdf.publish(self.file, b"bad", self.data, self.state, None)
            )
        self.assertEqual(self.file.read_bytes(), self.data)

    def test_race(self):
        self.file.write_bytes(self.data + b"\n")
        self.assertFalse(
            wps_pdf.publish(self.file, b"bad", self.data, self.state, None)
        )
        self.assertEqual(self.file.read_bytes(), self.data + b"\n")
        self.assertEqual(list(self.base.iterdir()), [self.file])

    def test_output_appeared(self):
        ppt = self.file.with_suffix(".pptx")
        probe.make(ppt, verbose=False)
        with self.assertRaises(FileExistsError):
            export_pdf.new_file(self.file, b"bad", ppt, wps_pdf.stamp(ppt))
        self.assertEqual(self.file.read_bytes(), self.data)

    def test_symlink_and_hardlink(self):
        link = self.base / "link.pdf"
        link.symlink_to(self.file)
        with self.assertRaises(ValueError):
            wps_pdf.stamp(link)
        os.link(self.file, self.base / "also.pdf")
        with self.assertRaises(ValueError):
            wps_pdf.stamp(self.file)

    def test_annotated_or_foreign(self):
        with fitz.open(self.file) as doc:
            wps_pdf.allowed(doc)
            doc[0].add_text_annot((10, 20), "keep")
            with self.assertRaises(ValueError):
                wps_pdf.allowed(doc)
        with fitz.open(self.file) as doc:
            doc.set_metadata({"creator": "Another tool"})
            with self.assertRaises(ValueError):
                wps_pdf.allowed(doc)

    def test_failure_preserves_pair(self):
        ppt = self.file.with_suffix(".pptx")
        probe.make(ppt, verbose=False)
        initial = digest(ppt.read_bytes())
        with patch.object(
            export_pdf, "render", side_effect=RuntimeError("test renderer failed")
        ):
            with self.assertRaises(RuntimeError):
                export_pdf.export(ppt, replace=True)
        self.assertEqual(self.file.read_bytes(), self.data)
        self.assertEqual(digest(ppt.read_bytes()), initial)

    def test_locked_target(self):
        ppt = self.file.with_suffix(".pptx")
        probe.make(ppt, verbose=False)
        with self.assertRaises(ValueError):
            export_pdf.export(ppt)
        self.assertEqual(self.file.read_bytes(), self.data)

    def test_no_clobber_desktop(self):
        root = self.base / "local"
        path = root / "applications" / install.DESKTOPS[0]
        path.parent.mkdir(parents=True)
        path.write_text("unrelated local change")
        env = dict(
            os.environ,
            HOME=str(self.base),
            XDG_DATA_HOME=str(root),
            XDG_CONFIG_HOME=str(self.base / ".config"),
            XDG_CACHE_HOME=str(self.base / ".cache"),
        )
        run = subprocess.run(
            [sys.executable, "-B", install.__file__, "install"],
            env=env,
            timeout=30,
            capture_output=True,
        )
        self.assertNotEqual(run.returncode, 0)
        self.assertIn(str(path), run.stderr.decode())
        self.assertEqual(path.read_text(), "unrelated local change")


if __name__ == "__main__":
    unittest.main()
