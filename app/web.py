import json
import time
from datetime import datetime
from pathlib import Path
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from botocore.exceptions import ClientError
from fastapi import FastAPI, Form, HTTPException, Request, Response
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

import media
import storage

app = FastAPI(
    title="Конспекты лекций"
)
templates = Jinja2Templates(
    directory=Path(__file__).with_name("templates")
)
templates.env.globals["disk_hosts"] = media.DISK_HOSTS


@app.middleware("http")
async def no_cache(request: Request, call_next):
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    return response


@app.get("/", response_class=HTMLResponse)
def home(request: Request):
    return templates.TemplateResponse(request=request, name="index.html")


@app.post(
    "/jobs",
    status_code=303,
    response_class=RedirectResponse,
    responses={
        400: {
            "description": "Не заполнены обязательные поля"
        }
    }
)
def create(request: Request, title: str = Form(""), url: str = Form("")):
    title, url = title.strip(), url.strip()
    if not title or not url:
        return templates.TemplateResponse(
            request=request, name="index.html", status_code=400,
            context={"error": "Заполните оба обязательных поля."},
        )
    job = dict(
        id=str(uuid4()),
        title=title,
        url=url,
        created=time.time(),
        status="В очереди",
        attempts=0
    )
    storage.save(job)
    try:
        storage.enqueue(job["id"])
    except Exception:
        job.update(status="Ошибка", error="Не удалось поставить задачу в очередь.")
        storage.save(job)
    return RedirectResponse("/jobs", status_code=303)


@app.get("/jobs", response_class=HTMLResponse)
def listing(request: Request):
    rows = sorted(
        storage.jobs(),
        key=lambda j: j["created"],
        reverse=True
    )
    for row in rows:
        date = datetime.fromtimestamp(
            row["created"],
            ZoneInfo("Europe/Moscow")
        )
        row["date"] = date.strftime("%d.%m.%Y %H:%M:%S")
    return templates.TemplateResponse(
        request=request, name="index.html", context={"rows": rows},
    )


@app.get(
    "/pdf/{uid:uuid}",
    response_class=Response,
    responses={
        200: {"content": {"application/pdf": {}}},
        404: {"description": "Конспект недоступен"}
    }
)
def download(uid: UUID):
    try:
        job = json.loads(storage.read(f"jobs/{uid}.json"))
        if job["status"] != "Успешно завершено":
            raise HTTPException(404)
        data = storage.read(f"pdf/{uid}.pdf")
    except ClientError as exc:
        if exc.response["Error"]["Code"] in ("NoSuchKey", "404"):
            raise HTTPException(404) from exc
        raise
    return Response(
        data,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{uid}.pdf"'
        }
    )
