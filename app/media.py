import json
import subprocess
from urllib.parse import urlsplit


DISK_HOSTS = (
    "disk.yandex.ru", "disk.yandex.com", "disk.yandex.kz",
    "disk.yandex.by", "yadi.sk", "disk.360.yandex.ru",
)


class Invalid(Exception):
    """Сообщение, которое можно показать пользователю."""


def check_url(url):
    try:
        u = urlsplit(url)
        if u.scheme == "https" and u.hostname in DISK_HOSTS and u.path.strip("/") and not u.username:
            return
    except ValueError:
        pass
    raise Invalid("Некорректная ссылка на видеофайл Яндекс Диска.")


def disk_request(url, path):
    import requests
    api = "https://cloud-api.yandex.net/v1/disk/public/resources"

    r = requests.get(api + path, params={"public_key": url}, timeout=(4, 12))
    if r.status_code in (400, 401, 403, 404, 410):
        raise Invalid("Файл по ссылке недоступен. Проверьте публичный доступ.")
    r.raise_for_status()
    return r.json()


def check_video(url):
    check_url(url)
    meta = disk_request(url, "")
    if meta.get("type") != "file" or meta.get("mime_type") != "video/mp4":
        raise Invalid("Нужен файл MP4 с MIME-типом video/mp4.")
    if meta.get("size", 0) > 400 * 1024**2:
        raise Invalid("Размер видео превышает 400 МиБ.")


def download_url(url):
    href = disk_request(url, "/download")["href"]
    if not href.startswith("https://"):
        raise Invalid("Яндекс Диск не вернул защищённую ссылку.")
    return href


def extract(source):
    protocols = "https,tcp,tls" if source.startswith("https://") else "file"
    opts = ["-protocol_whitelist", protocols, "-rw_timeout", "15000000",
            "-f", "mov"]
    probe = subprocess.run(
        ["ffprobe", "-v", "error", *opts, "-show_entries", "format=duration",
         "-of", "json", source], capture_output=True, timeout=30, check=True)
    duration = float(json.loads(probe.stdout)["format"]["duration"])
    if not 0 < duration <= 3600:
        raise Invalid("Поддерживаются записи длительностью до одного часа.")
    result = subprocess.run(
        ["ffmpeg", "-nostdin", "-v", "error", *opts, "-i", source,
         "-map", "0:a:0", "-vn", "-ac", "1", "-ar", "48000", "-c:a", "libopus",
         "-b:a", "32k", "-f", "ogg", "pipe:1"],
        capture_output=True, timeout=110)
    if result.returncode or not result.stdout:
        raise Invalid("Не удалось извлечь звук. Проверьте видео и аудиодорожку.")
    return result.stdout
