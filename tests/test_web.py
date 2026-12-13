import os
import unittest
from unittest.mock import patch

os.environ.update(BUCKET="local", QUEUE="local", AWS_ACCESS_KEY_ID="fake",
                  AWS_SECRET_ACCESS_KEY="fake")
from fastapi.testclient import TestClient

import web
import worker
import notes


class Web(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(web.app, follow_redirects=False)
        self.addCleanup(self.client.close)

    @patch("web.storage")
    def test_form(self, db):
        for data in ({"title": "a"}, {"url": "a"}, {"title": " ", "url": "b"}):
            self.assertEqual(self.client.post("/jobs", data=data).status_code, 400)
        db.save.assert_not_called()
        r = self.client.post("/jobs", data={"title": "ВвОТ", "url": "invalid-url"})
        self.assertEqual((r.status_code, r.headers["location"]), (303, "/jobs"))
        db.enqueue.assert_called_once_with(db.save.call_args.args[0]["id"])

    @patch("web.storage")
    def test_external_link_is_queued(self, db):
        url = "https://youtube.com/v/q"
        response = self.client.post("/jobs", data={"title": "Лекция", "url": url})
        self.assertEqual(response.status_code, 303)
        job = db.save.call_args.args[0]
        self.assertEqual(job["url"], url)
        db.enqueue.assert_called_once_with(job["id"])

    @patch("web.storage")
    def test_list(self, db):
        db.jobs.return_value = [
            dict(created=1, title="<b>старый</b>", status="Ошибка", error="Сбой", id="a", url="u"),
            dict(created=2, title="новый", status="Успешно завершено", id="b", url="v")]
        html = self.client.get("/jobs").text
        self.assertLess(html.index("новый"), html.index("старый"))
        self.assertIn("&lt;b&gt;", html)
        self.assertIn("Сбой", html)
        self.assertEqual(html.count("/pdf/"), 1)

    @patch("web.storage")
    def test_download(self, db):
        uid = "12345678-1234-1234-1234-123456789abc"
        db.read.return_value = '{"status":"В обработке"}'
        self.assertEqual(self.client.get("/pdf/" + uid).status_code, 404)
        db.read.side_effect = ['{"status":"Успешно завершено"}',
                               notes.pdf("ВвОТ <1>", "Русский текст & выводы")]
        r = self.client.get("/pdf/" + uid)
        self.assertTrue(r.content.startswith(b"%PDF-"))
        self.assertIn("attachment", r.headers["Content-Disposition"])

    def test_home(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn('action="/jobs"', response.text)
        self.assertIn('aria-describedby="url-warning"', response.text)
        self.assertIn('disk.yandex.ru', response.text)
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertEqual(self.client.get("/pdf/bad-id").status_code, 404)

    @patch("worker.db")
    def test_timer(self, db):
        db.mq.receive_message.return_value = {}
        with TestClient(worker.app) as client:
            response = client.post("/", json={})
        self.assertEqual((response.status_code, response.text), (200, "OK"))
        db.mq.receive_message.assert_called()
