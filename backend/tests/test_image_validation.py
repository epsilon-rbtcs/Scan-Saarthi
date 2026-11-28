import io
import os

os.environ.setdefault("JWT_SECRET_KEY", "image-test-secret-" + "x" * 48)

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image

import config
from database import get_db
from routers.mri import router as mri_router
from utils import image as image_validation
from utils.image import ImageValidationError


def _image_bytes(image_format: str) -> bytes:
    output = io.BytesIO()
    Image.new("RGB", (4, 4), color="white").save(output, format=image_format)
    return output.getvalue()


def test_configured_upload_size_cannot_exceed_10_mb(monkeypatch):
    monkeypatch.setattr(config, "MAX_UPLOAD_SIZE", 10 * 1024 * 1024)
    monkeypatch.setattr(image_validation, "MAX_UPLOAD_SIZE", config.MAX_UPLOAD_SIZE)

    image_validation.validate_size(b"x" * config.MAX_UPLOAD_SIZE)
    with pytest.raises(ImageValidationError, match="maximum allowed size"):
        image_validation.validate_size(b"x" * (config.MAX_UPLOAD_SIZE + 1))


def test_valid_jpeg_is_accepted():
    image = image_validation.load_and_validate_image(_image_bytes("JPEG"), "scan.jpg")

    assert image.format == "JPEG"


def test_executable_payload_disguised_as_jpeg_is_rejected():
    with pytest.raises(ImageValidationError):
        image_validation.load_and_validate_image(
            b"MZ" + b"\x00" * 64,
            "scan.jpg",
        )


def test_real_image_with_mismatched_extension_is_rejected():
    with pytest.raises(ImageValidationError, match="do not match"):
        image_validation.load_and_validate_image(_image_bytes("PNG"), "scan.jpg")


def test_corrupt_image_is_rejected():
    with pytest.raises(ImageValidationError):
        image_validation.load_and_validate_image(b"not an image", "scan.jpg")


def _upload_file(filename: str, content: bytes):
    app = FastAPI()
    app.include_router(mri_router)
    app.dependency_overrides[get_db] = lambda: None

    with TestClient(app) as client:
        return client.post(
            "/api/v1/mri/analyze",
            files={"file": (filename, content, "image/jpeg")},
        )


def test_upload_endpoint_rejects_oversized_file():
    response = _upload_file(
        "large.jpg",
        b"x" * (config.MAX_UPLOAD_SIZE + 1),
    )

    assert response.status_code == 400
    assert "exceeds" in response.json()["message"]


def test_upload_endpoint_rejects_spoofed_file():
    response = _upload_file("spoofed.jpg", b"MZ" + b"\x00" * 64)

    assert response.status_code == 400
    assert "could not be read as an image" in response.json()["message"]
