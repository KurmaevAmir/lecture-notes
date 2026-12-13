import os
import unittest
from io import BytesIO
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from botocore.awsrequest import AWSResponse
from botocore.exceptions import ConnectionClosedError

with patch.dict(os.environ, BUCKET="local", QUEUE="local",
                AWS_ACCESS_KEY_ID="fake", AWS_SECRET_ACCESS_KEY="fake"):
    import storage


class Upload(unittest.TestCase):
    def test_retry_interrupted_part(self):
        parts = []
        data = b"a" * (8 * 1024**2) + b"last"

        def send(request):
            query = parse_qs(urlsplit(request.url).query, keep_blank_values=True)
            response = AWSResponse(request.url, 200, {}, None)
            if "uploads" in query:
                response._content = (
                    b"<InitiateMultipartUploadResult><UploadId>test</UploadId>"
                    b"</InitiateMultipartUploadResult>"
                )
            elif "partNumber" in query:
                number = query["partNumber"][0]
                parts.append(number)
                if len(parts) == 1:
                    request.body.read(1024)
                    raise ConnectionClosedError(endpoint_url=request.url)
                expected = data[:-4] if number == "1" else data[-4:]
                self.assertEqual(request.body.read(), expected)
                response.headers["ETag"] = number
                response._content = b""
            else:
                self.assertEqual(request.method, "POST")
                self.assertIn(b"CompleteMultipartUpload", request.body)
                response._content = b"<CompleteMultipartUploadResult/>"
            return response

        with patch.object(storage.s3._endpoint.http_session, "send", send):
            storage.upload_video("tmp/test.mp4", BytesIO(data))
        self.assertEqual(parts, ["1", "1", "2"])
