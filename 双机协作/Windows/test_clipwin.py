"""Local tests using synthetic data. No SSH session or desktop needed."""

import hashlib
import io
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

import clipwin
import incoming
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

    def test_progress_and_ack_are_distinct(self):
        output = io.StringIO()
        progress = clipwin.Progress(100, output)
        progress.update(40)
        progress.update(100)
        progress.finish()
        self.assertIn("40%", output.getvalue())
        self.assertIn("等待 Windows 确认", output.getvalue())
        self.assertNotIn("已发送", output.getvalue())
        self.assertNotIn("\033", output.getvalue())

    def test_only_complete_windows_progress_counts(self):
        raw = b"unrelated\nCW_RX 100\r\nCW_RX 8888\r\nCW_RX 105"
        self.assertEqual(clipwin.received_bytes(raw, 200), 100)
        self.assertEqual(clipwin.received_bytes(raw + b"\n", 200), 105)
        self.assertEqual(clipwin.received_bytes(b"noise CW_RX 106\n", 200), 0)

    def test_each_entry_has_its_own_progress(self):
        with tempfile.TemporaryFile() as stream:
            with ZipFile(stream, "w") as z:
                z.writestr("files/subdir/", b"")
                z.writestr("files/subdir/a", b"a" * 100)
                second = stream.tell()
                z.writestr("files/b", b"b" * 200)
                end = stream.tell()
            fd = stream.fileno()
            progress = incoming.EntryProgress()
            offset = stream.tell()
            self.assertIsNone(progress.fraction(fd, 12))
            self.assertAlmostEqual(progress.fraction(fd, second - 25), 0.75)
            self.assertIsNone(progress.fraction(fd, second + 3))
            self.assertAlmostEqual(progress.fraction(fd, end - 150), 0.25)
            self.assertIsNone(progress.fraction(fd, offset))
            self.assertEqual(offset, stream.tell())

    def test_unknown_entry_size_has_no_percentage(self):
        with tempfile.TemporaryFile() as stream:
            stream.write(b"PK\x03\x04" + b"\0\0\x08" + bytes(11) + b"\x64" + bytes(11))
            stream.flush()
            self.assertIsNone(incoming.EntryProgress().fraction(stream.fileno(), 80))

    def test_long_active_download_and_timeout(self):
        state = self.folder / "progress"
        with (
            patch("incoming.time.monotonic", return_value=0) as clock,
            redirect_stderr(io.StringIO()),
            incoming.Progress(state, False) as progress,
            tempfile.TemporaryFile() as stream,
        ):
            progress.update(stream.fileno(), 0)
            clock.return_value = 329
            self.assertIsNone(progress.timeout())
            clock.return_value = 330
            self.assertIn("等待 Windows", progress.timeout())
            for seconds in range(330, 2300, 60):
                clock.return_value = seconds
                progress.update(stream.fileno(), seconds)
                self.assertIsNone(progress.timeout())
            self.assertGreater(clock.return_value, 900)
            self.assertIn("累计", incoming.status(state))
            self.assertIn("/s", incoming.status(state))
            clock.return_value += 179
            self.assertIsNone(progress.timeout())
            clock.return_value += 1
            self.assertIn("180 秒", progress.timeout())
        self.assertFalse(state.exists())
        state.write_text("old")
        self.assertIn("没有正在接收", incoming.status(state))

    def test_download_timeout_stops_process(self):
        with (
            patch.object(clipwin, "STATE", self.folder),
            patch.object(incoming, "PREPARE_TIMEOUT", 0.05),
            redirect_stderr(io.StringIO()),
            tempfile.TemporaryFile() as request,
            tempfile.TemporaryFile() as response,
            incoming.Progress(self.folder / "state", False) as progress,
            self.assertRaisesRegex(clipwin.Failure, "等待 Windows"),
        ):
            clipwin.download(
                [sys.executable, "-c", "import time; time.sleep(10)"],
                request,
                response,
                progress,
            )

    def test_pull_does_not_publish_an_incomplete_archive(self):
        with (
            patch.object(clipwin, "STATE", self.folder),
            patch.object(clipwin, "INBOX", self.folder / "inbox"),
            patch.object(clipwin, "notify") as notify,
            patch.object(clipwin, "publish") as publish,
            patch.object(
                clipwin, "receive", lambda action, dest, progress: dest.write(b"PK")
            ),
            incoming.Progress(self.folder / "state", True) as progress,
        ):
            with self.assertRaises(clipwin.BadZipFile):
                clipwin.pull(True, progress)
            publish.assert_not_called()
            notify.assert_not_called()

    def test_window_disabled_without_gtk(self):
        with (
            patch("incoming.Window", side_effect=ImportError),
            incoming.Progress(self.folder / "state", True) as progress,
        ):
            progress.started -= 5
            progress.show("prepare", "打包", "等待")
            self.assertIn("等待", incoming.status(progress.path))
            self.assertIsNone(progress.window)

    def test_local_upload_pump(self):
        data = bytes(range(256)) * 9000
        command = [
            sys.executable,
            "-c",
            "import sys; sys.stdout.buffer.write(sys.stdin.buffer.read())",
        ]
        with (
            patch.object(clipwin, "STATE", self.folder),
            redirect_stderr(io.StringIO()),
            tempfile.TemporaryFile() as request,
            tempfile.TemporaryFile() as target,
        ):
            request.write(data)
            request.seek(0)
            result = clipwin.upload(command, request, target, 10, len(data))
            self.assertEqual(result.returncode, 0)
            target.seek(0)
            self.assertEqual(target.read(), data)

    def test_stall(self):
        with (
            patch.object(clipwin, "STATE", self.folder),
            redirect_stderr(io.StringIO()),
            tempfile.TemporaryFile() as request,
            tempfile.TemporaryFile() as target,
        ):
            request.write(b"test")
            request.seek(0)
            with self.assertRaisesRegex(clipwin.Failure, "无进展"):
                clipwin.upload(
                    [sys.executable, "-c", "import time;time.sleep(10)"],
                    request,
                    target,
                    0.01,
                    4,
                )

    def test_send_notifies_only_after_verified_ack(self):
        def respond(action, ack, *args):
            ack.write(reply)
            ack.seek(0)

        with (
            patch.object(clipwin, "STATE", self.folder),
            patch.object(clipwin, "transfer", respond),
            patch.object(clipwin, "notify") as notify,
            redirect_stderr(io.StringIO()),
            redirect_stdout(io.StringIO()) as output,
        ):
            for reply in (
                b"",
                b'{"published":false,"kind":"files","count":1}',
                b'{"published":true,"kind":"text","count":1}',
            ):
                with self.assertRaises(clipwin.Failure):
                    clipwin.send("files", [self.folder])
                notify.assert_not_called()
            reply = b'{"published":true,"kind":"files","count":1,"directory":"folder"}'
            clipwin.send("files", [self.folder])
            notify.assert_called_once()
            self.assertIn("已发送 1 项", output.getvalue())
            self.assertIn("folder", output.getvalue())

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
