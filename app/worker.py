import json
import time
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO

import requests
from fastapi import FastAPI, Response

import media
import notes
import storage as db

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
DONE = ("Успешно завершено", "Ошибка")


def cleanup(uid):
    db.remove_audio(uid)
    db.s3.delete_object(Bucket=db.BUCKET, Key=f"tmp/{uid}.mp4")


def copy_video(job, href):
    start = time.monotonic()
    key = f"tmp/{job['id']}.mp4"
    with requests.get(href, stream=True, timeout=(5, 15)) as r:
        if r.status_code in (403, 404, 410):
            raise media.Invalid("Файл по ссылке недоступен.")
        r.raise_for_status()
        video = BytesIO()
        for chunk in r.iter_content(1024 * 1024):
            video.write(chunk)
            if video.tell() > 400 * 1024**2:
                raise media.Invalid("Размер видео превышает 400 МиБ.")
            if time.monotonic() - start > 70:
                raise media.Invalid("Истекло время скачивания видео.")
    job["stage"] = "сохранение MP4 в Object Storage"
    video.seek(0)
    db.upload_video(key, video)
    job["stage"] = "создание подписанной ссылки на MP4"
    return db.s3.generate_presigned_url("get_object", Params={
        "Bucket": db.BUCKET, "Key": key}, ExpiresIn=300)


def advance(job):
    uid = job["id"]
    if time.time() - job["created"] >= 780:
        raise media.Invalid("Истекло время обработки лекции.")
    if "operation" not in job:
        job.update(status="В обработке", started=time.time())
        db.save(job)
        job["stage"] = "проверка файла на Яндекс Диске"
        media.check_video(job["url"])
        job["stage"] = "получение ссылки для скачивания"
        href = media.download_url(job["url"])
        job["stage"] = "скачивание MP4 с Яндекс Диска"
        video = copy_video(job, href)
        job["stage"] = "извлечение аудио"
        audio = media.extract(video)
        key = f"tmp/{uid}.ogg"
        db.put(key, audio, "audio/ogg")
        job["stage"] = "запуск SpeechKit"
        job["operation"] = notes.recognize(f"https://storage.yandexcloud.net/{db.BUCKET}/{key}")
        return
    job["stage"] = "получение расшифровки"
    text = notes.transcript(job["operation"])
    if text is None:
        return
    job["stage"] = "составление конспекта"
    if len(text) > 20000:
        raise media.Invalid("Расшифровка длиннее 20 000 символов. Разделите запись.")
    summary = notes.summarize(text)
    job["stage"] = "сохранение PDF"
    db.put(f"pdf/{uid}.pdf", notes.pdf(job["title"], summary), "application/pdf")
    job["status"] = DONE[0]


def process(message):
    uid = message["Body"]
    args = dict(QueueUrl=db.QUEUE, ReceiptHandle=message["ReceiptHandle"])
    job = json.loads(db.read(f"jobs/{uid}.json"))
    if job["status"] not in DONE:
        try:
            advance(job)
            job["attempts"] = 0
        except media.Invalid as exc:
            job.update(status=DONE[1], error=str(exc))
        except Exception as exc:
            job["attempts"] += 1
            stage = job.get("stage", "запуск")
            response = getattr(exc, "response", None)
            if isinstance(response, dict):
                code = response.get("Error", {}).get("Code")
            else:
                code = getattr(response, "status_code", None)
            print(uid, stage, type(exc).__name__, "code", code, flush=True)
            if job["attempts"] >= 2:
                job.update(status=DONE[1], error=f"Не удалось выполнить этап ({stage}). Повторите позже.")
        if time.time() - job["created"] > 800:
            job.update(status=DONE[1], error="Истекло время обработки.")
        if job["status"] in DONE:
            job["finished"] = time.time()
        db.save(job)
    if job["status"] in DONE:
        cleanup(uid)
        job["cleaned"] = True
        db.save(job)
        db.mq.delete_message(**args)
    else:
        db.mq.change_message_visibility(**args, VisibilityTimeout=5)


def sweep():
    for job in db.jobs():
        if job["status"] not in DONE and time.time() - job["created"] > 810:
            job.update(status=DONE[1], error="Истекло время обработки.",
                       finished=time.time())
            db.save(job)
        if job["status"] in DONE and not job.get("cleaned"):
            cleanup(job["id"])
            job["cleaned"] = True
            db.save(job)


@app.post("/")
def tick():
    sweep()
    batch = []
    for _ in range(2):
        result = db.mq.receive_message(QueueUrl=db.QUEUE, MaxNumberOfMessages=2-len(batch),
                                       WaitTimeSeconds=1, VisibilityTimeout=420)
        batch.extend(result.get("Messages", []))
        if len(batch) == 2:
            break
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(process, batch))
    return Response("OK", media_type="text/plain")
