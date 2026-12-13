import json
import os
import threading
import time
from uuid import UUID

os.environ.update(
    BUCKET="local",
    QUEUE="local",
    AWS_ACCESS_KEY_ID="fake",
    AWS_SECRET_ACCESS_KEY="fake"
)
import uvicorn

import media
import notes
import web

files = {}
lock = threading.Lock()


def save(job):
    with lock:
        files[f"jobs/{job['id']}.json"] = json.dumps(job).encode()


def jobs():
    with lock:
        return [json.loads(v) for k, v in files.items() if k.startswith("jobs/")]


def run(uid):
    job = json.loads(files[f"jobs/{UUID(uid)}.json"])
    job.update(status="В обработке")
    save(job)
    time.sleep(4)
    try:
        media.check_url(job["url"])
        data = notes.pdf(
            job["title"],
            "Локальный пример. Облачные сервисы отключены."
        )
        with lock:
            files[f"pdf/{uid}.pdf"] = data
        job.update(status="Успешно завершено")
    except media.Invalid as exc:
        job.update(status="Ошибка", error=str(exc))
    save(job)


def read(key):
    from botocore.exceptions import ClientError
    with lock:
        if key not in files:
            raise ClientError(
                {
                    "Error": {"Code": "NoSuchKey"}
                },
                "GetObject"
            )
        return files[key]


web.storage.save = save
web.storage.jobs = jobs
web.storage.read = read
web.storage.enqueue = lambda uid: threading.Thread(
    target=run,
    args=(uid,),
    daemon=True
).start()
uvicorn.run(web.app, host="0.0.0.0", port=8080)
