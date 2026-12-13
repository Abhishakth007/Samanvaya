"""Inert, locally generated upload fixtures. No scanner or network required."""

import subprocess
import zlib
from io import BytesIO

import pytest
from fastapi import HTTPException
from PIL import Image
from pypdf import PdfWriter
from pypdf.generic import (
    ArrayObject, DecodedStreamObject, DictionaryObject, NameObject, NumberObject,
)

from samanvaya.product import upload_safety as safety


def _image(fmt="PNG", **options):
    out = BytesIO()
    Image.new("RGB", (32, 24), "white").save(out, fmt, **options)
    return out.getvalue()


def _writer(pages=1):
    writer = PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(width=210, height=297)
    return writer


def _pdf(writer):
    out = BytesIO()
    writer.write(out)
    return out.getvalue()


def _reject(data, name="proof.pdf", mime="application/pdf"):
    with pytest.raises(HTTPException) as exc:
        safety.validate_file(name, mime, data)
    assert exc.value.status_code == 422


@pytest.mark.parametrize(("name", "mime", "fmt"), [
    ("प्रमाण पत्र 1.PNG", "image/png", "PNG"),
    ("report.2026.jpg", "image/jpeg", "JPEG"),
    ("sample.JPEG", "image/jpeg", "JPEG"),
])
def test_single_image(name, mime, fmt):
    assert safety.validate_file(name, mime, _image(fmt, progressive=True)) == 1


@pytest.mark.parametrize("name", [
    "", ".png", " .png", "proof.png ", "a" * 197 + ".png", "../proof.png", "C:\\proof.png",
    "A:proof.png", "report\n.png", "p\u202eng.png", "note.exe.png", "NUL.png", "a.bmp", "a.jpg",
])
def test_unsafe_or_mismatched_name(name):
    _reject(_image(), name, "image/png")


@pytest.mark.parametrize("data", [b"", b"x" * (5 * 1024 * 1024 + 1)])
def test_byte_limit_before_parser(data, monkeypatch):
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: pytest.fail("unexpected parser"))
    _reject(data)


@pytest.mark.parametrize(("fmt", "name", "mime"), [
    ("PNG", "sample.png", "image/png"), ("JPEG", "sample.jpg", "image/jpeg"),
])
def test_strict_image_boundaries(fmt, name, mime):
    data = _image(fmt)
    for malformed in (data[:-4], data + b"extra", data + data, b"prefix" + data):
        _reject(malformed, name, mime)


def test_image_mismatch_and_animation():
    _reject(_image(), "proof.jpg", "image/jpeg")
    _reject(_image(save_all=True, append_images=[Image.new("RGB", (32, 24), "blue")]),
            "proof.png", "image/png")


def test_image_dimensions_checked_before_loading(monkeypatch):
    # Exercise the real dimension check with a tiny budget.
    monkeypatch.setattr(safety, "MAX_PIXELS", 767)
    with pytest.raises(ValueError):
        safety._parse("image/png", _image())


def test_compressed_member_must_be_complete_and_bounded():
    data = zlib.compress(b"ordinary text")
    assert safety._inflate_size([data[:3], data[3:]], 13) == 13
    for member, limit in [(data[:-1], 13), (data + b"extra", 13), (data, 12)]:
        with pytest.raises(ValueError):
            safety._inflate_size([member], limit)


def test_scanned_pdf_and_malformed_page_contents():
    assert safety.validate_file("scan.pdf", "application/pdf", _image("PDF")) == 1
    writer = _writer()
    writer.pages[0][NameObject("/Contents")] = NumberObject(1)
    _reject(_pdf(writer))


def test_pdf_page_limits_and_ordinary_compressed_page():
    writer = _writer(5)
    contents = DecodedStreamObject()
    contents.set_data(b"q\nQ\n")
    writer.pages[0][NameObject("/Contents")] = writer._add_object(contents.flate_encode())
    assert safety.validate_file("report.pdf", "application/pdf", _pdf(writer)) == 5
    _reject(_pdf(_writer(6)))
    _reject(_pdf(_writer(0)))


def test_pdf_encrypted_or_malformed():
    writer = _writer()
    data = _pdf(writer)
    writer.encrypt("example")
    _reject(_pdf(writer))
    for malformed in (data[:-9], data + b"extra", data + data, data.replace(b"/Count 1", b"/Count 2")):
        _reject(malformed)


@pytest.mark.parametrize("key", ["/OpenAction", "/AA", "/JavaScript", "/AcroForm", "/EmbeddedFiles"])
def test_inert_interactive_pdf_entries(key):
    writer = _writer()
    writer.root_object[NameObject(key)] = DictionaryObject()
    _reject(_pdf(writer))


def test_pdf_annotation_and_attachment():
    writer = _writer()
    writer.pages[0][NameObject("/Annots")] = ArrayObject([
        DictionaryObject({NameObject("/Subtype"): NameObject("/Link")})
    ])
    _reject(_pdf(writer))
    writer = _writer()
    writer.add_attachment("note.txt", b"ordinary text")
    _reject(_pdf(writer))


def test_unused_image_and_stream_limits():
    writer = _writer()
    image = DecodedStreamObject()
    image.update({
        NameObject("/Subtype"): NameObject("/Image"),
        NameObject("/Width"): NumberObject(5000), NameObject("/Height"): NumberObject(4001),
    })
    writer._add_object(image)
    _reject(_pdf(writer))


def test_decoded_budget_applies_across_streams(monkeypatch):
    writer = _writer()
    for _ in range(2):
        stream = DecodedStreamObject()
        stream.set_data(b"ordinary document text" * 10)
        writer._add_object(stream.flate_encode())
    data = _pdf(writer)
    assert safety._parse("application/pdf", data) == 1
    monkeypatch.setattr(safety, "_MAX_DECODED", 350)
    with pytest.raises(ValueError):
        safety._parse("application/pdf", data)


def test_parser_timeout_fails_closed(monkeypatch):
    def timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired("parser", kwargs["timeout"])

    monkeypatch.setattr(subprocess, "run", timeout)
    _reject(_image(), "proof.png", "image/png")
