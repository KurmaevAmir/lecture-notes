import json
import os

import boto3
from boto3.s3.transfer import TransferConfig
from botocore.config import Config

BUCKET = os.environ["BUCKET"]
QUEUE = os.environ["QUEUE"]
config = Config(
    region_name="ru-central1",
    connect_timeout=3,
    read_timeout=8,
    retries={"max_attempts": 2},
    request_checksum_calculation="when_required",
    response_checksum_validation="when_required",
    signature_version="s3v4",
    s3={
        "addressing_style": "path"
    }
)
s3 = boto3.client(
    "s3",
    endpoint_url="https://storage.yandexcloud.net",
    config=config
)
mq = boto3.client(
    "sqs",
    endpoint_url="https://message-queue.api.cloud.yandex.net",
    config=Config(
        region_name="ru-central1",
        connect_timeout=3,
        read_timeout=8,
        retries={
            "max_attempts": 2
        }
    )
)


def upload_video(key, video):
    # Две лекции уже обрабатываются параллельно в Worker.
    transfer = TransferConfig(
        multipart_threshold=8 * 1024**2,
        multipart_chunksize=8 * 1024**2,
        use_threads=False,
    )
    s3.upload_fileobj(
        video, BUCKET, key,
        ExtraArgs={"ContentType": "video/mp4"},
        Config=transfer,
    )


def put(key, data, mime):
    s3.put_object(Bucket=BUCKET, Key=key, Body=data, ContentType=mime)


def save(job):
    put(
        f"jobs/{job['id']}.json",
        json.dumps(job).encode(),
        "application/json"
    )


def read(key):
    return s3.get_object(Bucket=BUCKET, Key=key)["Body"].read()


def jobs():
    pages = s3.get_paginator("list_objects_v2").paginate(
        Bucket=BUCKET,
        Prefix="jobs/"
    )
    for page in pages:
        for obj in page.get("Contents", []):
            yield json.loads(read(obj["Key"]))


def enqueue(uid):
    mq.send_message(QueueUrl=QUEUE, MessageBody=uid)


def remove_audio(uid):
    s3.delete_object(Bucket=BUCKET, Key=f"tmp/{uid}.ogg")
