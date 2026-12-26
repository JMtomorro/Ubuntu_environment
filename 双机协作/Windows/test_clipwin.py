"""Local tests using synthetic data. No SSH session or desktop needed."""

import hashlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

import clipwin
import outbound


class ClipboardTest(unittest.TestCase):
    def setUp(self):
        here = tempfile.TemporaryDirectory()
        self.addCleanup(here.cleanup)
        self.folder = Path(here.name)

    def test_formats_and_framing(self):
        for kind, value in outbound.samples(self.folder):
            with self.subTest(kind=kind):
                stream = io.BytesIO()
                stream.write(b"script")
                count, digest = outbound.package(stream, kind, value)
                data = stream.getvalue()[6:]
                self.assertEqual(count, len(data))
                self.assertEqual(digest, hashlib.sha256(data).hexdigest())
                with ZipFile(io.BytesIO(data)) as z:
                    self.assertIsNone(z.testzip())
                mime, content, dest = clipwin.unpack(
                    io.BytesIO(data), self.folder / "result"
                )
                if kind == "files":
                    self.assertEqual(mime, clipwin.FILES)
                    self.assertEqual(len(content.splitlines()), 2)
                    self.assertTrue((dest / "test 中文/empty").is_dir())
                    self.assertEqual(
                        (dest / "test 中文/a #.bin").read_bytes(), b"\x00\xff\r\n"
                    )
                elif kind == "image":
                    self.assertEqual(mime, clipwin.IMAGE)
                    self.assertTrue(content.startswith(b"\x89PNG"))
                else:
                    self.assertEqual(
                        (mime, content), (clipwin.TEXT, value.rstrip(b"\n"))
                    )

    def test_text(self):
        self.assertEqual(outbound.text_data(b"a\nb\r\n", True), b"a\r\nb\r\n")
        self.assertEqual(outbound.text_data(b"a\nb\r\n", False), b"a\r\nb")
        with self.assertRaises(ValueError):
            outbound.text_data(b"x\0y", True)

    @patch.dict("os.environ", {"WAYLAND_DISPLAY": "stub"})
    def test_file_selection_precedes_plain_text(self):
        path = self.folder / "中文 # %.md"
        path.write_text("demo")
        for mime in outbound.FILES:
            header = "cut\n" if mime != clipwin.FILES else ""
            with patch(
                "subprocess.check_output",
                side_effect=[
                    ("text/plain\n" + mime + "\n").encode(),
                    (header + path.as_uri() + "\r\n").encode(),
                ],
            ):
                self.assertEqual(outbound.clipboard(), ("files", [path]))
                self.assertTrue(path.exists())

    def test_invalid_windows_names_and_links(self):
        for name in ("NUL.txt", "a:bad", "ends.", "trailing ", "bad?name", "LPT1"):
            path = self.folder / name
            path.touch()
            with self.subTest(name=name), self.assertRaises(ValueError):
                outbound.package(io.BytesIO(), "files", [path])
        link = self.folder / "link"
        link.symlink_to(path)
        with self.assertRaises(ValueError):
            outbound.package(io.BytesIO(), "files", [link])
        names = [self.folder / "A", self.folder / "a"]
        for p in names:
            p.touch()
        with self.assertRaises(ValueError):
            outbound.package(io.BytesIO(), "files", names)

    def test_untrusted_archive_paths(self):
        for path in (
            "../tmp",
            "files/../escape",
            "files/C:/abs",
            "files/a\\b",
            "files//abs",
        ):
            data = io.BytesIO()
            with ZipFile(data, "w") as archive:
                archive.writestr(path, b"content")
            with self.subTest(path=path), self.assertRaises(clipwin.Failure):
                clipwin.unpack(data, self.folder / "inbox")
        self.assertEqual(list((self.folder / "inbox").iterdir()), [])


if __name__ == "__main__":
    unittest.main()
