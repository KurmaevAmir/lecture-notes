import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch
import sys

import media


class Core(unittest.TestCase):
    def test_links(self):
        for url in ("invalid-url", "https://disk.yandex.ru.example.org/d/1", "https://["):
            with self.assertRaises(media.Invalid):
                media.check_url(url)
        media.check_url("https://disk.yandex.ru/i/abc")

    def test_disk(self):
        requests = MagicMock()
        with patch.dict(sys.modules, requests=requests):
            r = requests.get.return_value
            r.status_code = 404
            with self.assertRaisesRegex(media.Invalid, "недоступен"):
                media.check_video("https://disk.yandex.ru/i/a")
            r.status_code = 200
            r.json.return_value = {"type": "file", "mime_type": "audio/ogg"}
            with self.assertRaisesRegex(media.Invalid, "MP4"):
                media.check_video("https://disk.yandex.ru/i/a")
            r.json.side_effect = [{"type": "file", "mime_type": "video/mp4"},
                                  {"href": "https://example.org/a"}]
            media.check_video("https://disk.yandex.ru/i/a")
            self.assertEqual(media.download_url("https://disk.yandex.ru/i/a"), "https://example.org/a")

    def test_opus(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = str(Path(tmp) / "in.mp4")
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                            "sine=duration=2", "-c:a", "aac", src], check=True)
            out = subprocess.check_output(["ffprobe", "-v", "error", "-of", "json",
                                           "-show_streams", "pipe:0"], input=media.extract(src))
            info = json.loads(out)["streams"][0]
            self.assertEqual((info["codec_name"], info["channels"]), ("opus", 1))


class Flow(unittest.TestCase):
    def setUp(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("under_test", Path(media.__file__).with_name("worker.py"))
        self.w = importlib.util.module_from_spec(spec)
        self.db = MagicMock()
        self.notes = MagicMock()
        fastapi = MagicMock()
        fastapi.FastAPI.return_value.post.return_value = lambda func: func
        with patch.dict(sys.modules, storage=self.db, fastapi=fastapi,
                        notes=self.notes, requests=MagicMock()):
            spec.loader.exec_module(self.w)
        self.job = dict(id="x", title="Тест", url="invalid-url", attempts=0,
                        status="В очереди", created=self.w.time.time())
        self.msg = {"Body": "x", "ReceiptHandle": "r"}

    def process(self):
        self.db.read.return_value = json.dumps(self.job)
        self.w.process(self.msg)
        self.job = self.db.save.call_args.args[0]

    def test_bad_url(self):
        self.process()
        self.assertEqual(self.job["status"], "Ошибка")
        self.assertIn("Некорректная", self.job["error"])
        self.db.mq.delete_message.assert_called_once()

    def test_pending_success_duplicate(self):
        self.job["operation"] = "op"
        self.job["status"] = "В обработке"
        self.notes.transcript.side_effect = [None, "текст"]
        self.process()
        self.db.mq.change_message_visibility.assert_called_once()
        self.db.mq.delete_message.assert_not_called()
        self.process()
        self.assertEqual(self.job["status"], "Успешно завершено")
        self.process()
        self.notes.summarize.assert_called_once()
        self.db.put.assert_called_once()
        self.assertEqual(self.db.put.call_args.args[0], "pdf/x.pdf")

    def test_retry(self):
        self.job["operation"] = "op"
        self.notes.transcript.side_effect = TimeoutError
        self.process()
        self.assertEqual(self.job["attempts"], 1)
        self.process()
        self.assertEqual(self.job["status"], "Ошибка")

    def test_video_upload(self):
        response = self.w.requests.get.return_value.__enter__.return_value
        response.iter_content.return_value = [b"first", b"second"]
        self.w.copy_video(self.job, "https://example.org/a")
        key, body = self.db.upload_video.call_args.args
        self.assertEqual((key, body.read()), ("tmp/x.mp4", b"firstsecond"))
        body.seek(0)
        self.assertEqual(body.read(), b"firstsecond")

    def test_upload_error(self):
        self.db.upload_video.side_effect = TimeoutError
        with patch.object(media, "check_video"), patch.object(media, "download_url"):
            self.process()
            self.process()
        self.assertIn("сохранение MP4", self.job["error"])
        self.notes.recognize.assert_not_called()

    def test_deadline(self):
        self.job["created"] -= 900
        self.process()
        self.assertEqual(self.job["status"], "Ошибка")
        self.notes.recognize.assert_not_called()

    def test_parallel(self):
        import threading
        barrier = threading.Barrier(2)
        self.db.mq.receive_message.return_value = {"Messages": [self.msg, dict(self.msg, Body="y")]}
        with patch.object(self.w, "process", side_effect=lambda msg: barrier.wait(3)) as proc:
            self.w.tick()
        self.assertEqual(proc.call_count, 2)
