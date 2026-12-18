"""Complaint photos (POST /chat/photo): JPEG only, as the Grievance API document gives
imageFile (image/jpeg). The file's first bytes are checked, not only its declared type."""
import pytest
from fastapi.testclient import TestClient

from app.main import app

JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 100
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 100


def send(data: bytes, content_type: str, name: str = "photo.jpg"):
    client = TestClient(app)
    return client.post("/chat/photo", data={"message": "hello", "state": "x"},
                       files={"photo": (name, data, content_type)})


def test_a_jpeg_photo_is_accepted():
    assert send(JPEG, "image/jpeg").status_code == 200


@pytest.mark.parametrize("data, content_type, name", [
    (PNG, "image/png", "photo.png"),
    (b"....ftypheic" + b"\x00" * 100, "image/heic", "photo.heic"),
    (b"RIFF....WEBP" + b"\x00" * 100, "image/webp", "photo.webp"),
])
def test_other_image_types_are_refused(data, content_type, name):
    reply = send(data, content_type, name)
    assert reply.status_code == 415 and "JPEG" in reply.json()["detail"]


def test_a_png_sent_as_jpeg_is_refused():
    # The declared type is not trusted: the file must really start like a JPEG.
    assert send(PNG, "image/jpeg").status_code == 415


def test_the_size_in_the_api_document_is_the_most_accepted():
    """The document's tested photo is "Approximately 601 KB"."""
    full = JPEG + b"\x00" * (601 * 1024 - len(JPEG))
    assert send(full, "image/jpeg").status_code == 200
    reply = send(full + b"\x00", "image/jpeg")
    assert reply.status_code == 413 and "601 KB" in reply.json()["detail"]
