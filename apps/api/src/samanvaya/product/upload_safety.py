"""Structural checks for scanned supplier uploads. No authenticity decision is made here."""

import os
import re
import subprocess
import sys
import unicodedata
import zlib
from io import BytesIO
from threading import BoundedSemaphore

MAX_BYTES = 5 * 1024 * 1024
MAX_PIXELS = 20_000_000
MAX_PDF_PAGES = 5
MEDIA_TYPES = {
    ".pdf": "application/pdf", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
}
_PARSERS = BoundedSemaphore(2)
_MAX_OBJECTS = 10_000
_MAX_DECODED = 32 * 1024 * 1024


def _safe_name(name: str, media_type: str) -> bool:
    if not name or len(name) > 200 or name != name.strip() or media_type not in MEDIA_TYPES.values():
        return False
    normalized = unicodedata.normalize("NFKC", name)
    stem, _, ext = normalized.rpartition(".")
    return (
        bool(stem.strip(" ."))
        and not normalized.startswith(".")
        and name.endswith("." + ext)
        and MEDIA_TYPES.get("." + ext.lower()) == media_type
        and not any(c in '<>:"/\\|?*' or unicodedata.category(c) in {"Cc", "Cf", "Cs", "Zl", "Zp"}
                    for c in normalized)
        and not re.match(r"(?i)(con|prn|aux|nul|com\d|lpt\d) *\.", normalized)
        and not re.search(r"(?i)\.(exe|com|bat|cmd|scr|msi|ps1|vbs|js|jar|lnk|html?|svg|zip)(\.|$)", stem)
    )


def validate_file(name: str, media_type: str, data: bytes) -> int:
    """Return page count after antivirus clearance. Only accept a safe basename."""
    from fastapi import HTTPException

    if not _safe_name(name, media_type):
        raise HTTPException(422, "Choose a PDF, JPG or PNG with a safe name and matching file type.")
    if not data or len(data) > MAX_BYTES:
        raise HTTPException(422, "Choose a nonempty file up to 5 MB.")

    # Pass only bytes and an allowlisted format. Keep decoder crashes, warnings containing
    # document text, and per-process resource limits out of the API process.
    if _PARSERS.acquire(timeout=6):
        try:
            result = subprocess.run(
                [sys.executable, "-I", "-B", __file__, media_type],
                input=data, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                env={k: os.environ[k] for k in ("SYSTEMROOT", "WINDIR") if k in os.environ},
                check=True, timeout=6,
            )
            pages = int(result.stdout)
            if 1 <= pages <= MAX_PDF_PAGES:
                return pages
        except (OSError, subprocess.SubprocessError, ValueError):
            pass
        finally:
            _PARSERS.release()
    raise HTTPException(
        422, "Use one valid image up to 20 MP or a static, unlocked PDF of 1–5 pages "
        "without links, forms or attachments.",
    )


def _require(condition: bool) -> None:
    if not condition:
        raise ValueError("Invalid or unsupported document")


def _inflate_size(chunks, limit: int) -> int:
    """Check the entire zlib member without retaining expanded bytes."""
    decoder = zlib.decompressobj()
    size = 0
    for chunk in chunks:
        while chunk:
            size += len(decoder.decompress(chunk, min(limit - size + 1, 65536)))
            _require(size <= limit and not decoder.unused_data)
            chunk = decoder.unconsumed_tail
    _require(decoder.eof)
    return size


def _png(data: bytes, width: int, height: int) -> None:
    # Check the exact number of filtered scanline bytes, including Adam7 passes.
    _require(data[8:16] == b"\0\0\0\rIHDR" and data[26:29] in (b"\0\0\0", b"\0\0\1"))
    bits = data[24] * {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}[data[25]]
    passes = [(0, 0, 1, 1)] if not data[28] else [
        (0, 0, 8, 8), (4, 0, 8, 8), (0, 4, 4, 8), (2, 0, 4, 4),
        (0, 2, 2, 4), (1, 0, 2, 2), (0, 1, 1, 2),
    ]
    expected = 0
    for x, y, dx, dy in passes:
        columns = len(range(x, width, dx))
        if columns:
            expected += (1 + (columns * bits + 7) // 8) * len(range(y, height, dy))

    # Pillow stops at IEND and may ignore excess compressed data. Check both boundaries.
    offset = 8
    chunks = []
    previous = None
    for _ in range(4096):
        size = int.from_bytes(data[offset:offset + 4], "big")
        kind = data[offset + 4:offset + 8]
        end = offset + size + 12
        _require(end <= len(data) and kind not in {b"acTL", b"fcTL", b"fdAT"})
        _require(kind != b"IHDR" or offset == 8)
        if kind == b"IEND":
            _require(end == len(data) and data[offset:] == b"\0\0\0\0IEND\xaeB\x60\x82")
            _require(_inflate_size(chunks, expected) == expected)
            return
        if kind == b"IDAT":
            _require(not chunks or previous == b"IDAT")
            chunks.append(data[offset + 8:end - 4])
        previous = kind
        offset = end
    raise ValueError("Too many PNG chunks")


def _jpeg(data: bytes) -> None:
    # Skip length-delimited metadata (including EXIF thumbnails). Entropy-coded
    # scans escape FF bytes and progressive JPEGs may have several scans.
    _require(data.startswith(b"\xff\xd8"))
    offset = 2
    for _ in range(4096):
        _require(data[offset] == 255)
        while data[offset] == 255:
            offset += 1
        marker = data[offset]
        offset += 1
        if marker == 0xD9:
            _require(offset == len(data))
            return
        _require(marker != 0 and not 0xD0 <= marker <= 0xD8)
        size = int.from_bytes(data[offset:offset + 2], "big")
        _require(size >= 2)
        offset += size
        if marker == 0xDA:
            match = re.compile(rb"\xff[^\x00\xff\xd0-\xd7]").search(data, offset)
            if not match:
                raise ValueError("Unfinished JPEG scan")
            offset = match.start()
    raise ValueError("Too many JPEG markers")


def _image(data: bytes, fmt: str, expected: tuple[int, int] | None = None) -> None:
    from PIL import Image

    with Image.open(BytesIO(data), formats=[fmt]) as image:
        pixels = image.width * image.height
        _require(0 < pixels <= MAX_PIXELS and not getattr(image, "is_animated", False))
        _require(expected is None or expected == image.size)
        if fmt == "PNG":
            _png(data, image.width, image.height)
        else:
            _jpeg(data)
        image.verify()
    with Image.open(BytesIO(data), formats=[fmt]) as image:
        image.load()


# Inspect parsed PDF names, including escaped names and compressed objects.
_FORBIDDEN = frozenset("""
    /OpenAction /AA /JS /JavaScript /Launch /URI /Link /GoTo /GoToR /GoToE /Action
    /SubmitForm /ImportData /ResetForm /AcroForm /XFA /Widget /RichMedia /Movie /Sound
    /Rendition /Screen /3D /EmbeddedFiles /EmbeddedFile /Filespec /FileSpec /FileAttachment
    /EF /AF /Collection /RemoteGoTo /FDF /PS /PostScript /Crypt /Encrypt /Named
    /GoTo3DView /SetOCGState /Hide /RichMediaExecute /Thread
""".split())
_FILTERS = {"/FlateDecode", "/ASCII85Decode", "/ASCIIHexDecode", "/RunLengthDecode",
            "/LZWDecode", "/DCTDecode"}


def _stream_size(stream) -> int:
    _require("/F" not in stream and "/FFilter" not in stream)
    filters = stream["/Filter"] if "/Filter" in stream else []
    if not isinstance(filters, list):
        filters = [filters]
    _require(len(filters) <= 2 and all(f in _FILTERS for f in filters))
    if "/DecodeParms" in stream:
        params = stream["/DecodeParms"]
        _require(len(filters) == (len(params) if isinstance(params, list) else 1))
    if filters == ["/FlateDecode"]:
        # pypdf's decoder can recover partial streams. Check its encoded bytes first.
        _inflate_size([stream._data], _MAX_DECODED)
    decoded = stream.get_data()
    if "/Subtype" in stream and stream["/Subtype"] == "/Image":
        width, height = int(stream["/Width"]), int(stream["/Height"])
        _require(bool(decoded) and width > 0 and height > 0 and width * height <= MAX_PIXELS)
        if "/DCTDecode" in filters:
            _require(filters[-1] == "/DCTDecode")
            _image(decoded, "JPEG", (width, height))
    else:
        _require("/DCTDecode" not in filters)
    return len(decoded)


def _inspect_objects(reader) -> None:
    from pypdf.generic import IndirectObject, NameObject, StreamObject

    # Visit all in-use entries, including those outside the page tree. Check
    # references by identity instead of following potentially cyclic parent links.
    refs = {(number, gen) for gen, entries in reader.xref.items() for number in entries
            if number and not reader.xref_free_entry.get(gen, {}).get(number)}
    refs.update((number, 0) for number in reader.xref_objStm)
    _require(len(refs) <= _MAX_OBJECTS)
    remaining = _MAX_DECODED
    nodes = 0
    stack = [reader.trailer]
    for number, gen in refs:
        stack.append(reader.get_object(IndirectObject(number, gen, reader)))
        while stack:
            item = stack.pop()
            nodes += 1
            _require(nodes <= 150_000)
            if isinstance(item, IndirectObject):
                _require((item.idnum, item.generation) in refs)
            elif isinstance(item, dict):
                _require(_FORBIDDEN.isdisjoint(item))
                # Tagged document structure also uses /A for layout attributes.
                _require("/A" not in item or item.get("/Type") == "/StructElem")
                if "/Annots" in item:
                    _require(item["/Annots"] == [])
                if isinstance(item, StreamObject):
                    remaining -= _stream_size(item)
                    _require(remaining >= 0)
                stack.extend(item.values())
            elif isinstance(item, list):
                stack.extend(item)
            elif isinstance(item, NameObject):
                _require(item not in _FORBIDDEN)


def _pdf(data: bytes) -> int:
    from pypdf import PdfReader, apply_configuration
    from pypdf.generic import StreamObject

    _require(bool(re.match(rb"%PDF-(?:1\.[0-7]|2\.0)[\r\n]", data)))
    _require(data.count(b"%PDF-") == data.count(b"%%EOF") == 1)
    trailer = re.search(rb"startxref\s+(\d{1,10})\s+%%EOF[ \t\r\n]*\Z", data)
    if not trailer:
        raise ValueError("Incomplete PDF")
    offset = int(trailer[1])
    _require(bool(re.match(rb"(?:xref\b|\d+\s+\d+\s+obj\b)", data[offset:offset + 64])))
    with apply_configuration(
        maximum_declared_stream_length=MAX_BYTES, zlib_maximum_output_length=_MAX_DECODED,
        zlib_maximum_recovery_input_length=0, lzw_maximum_output_length=_MAX_DECODED,
        run_length_maximum_output_length=_MAX_DECODED, jbig2dec_binary=None,
        stream_filters_maximum_length=2, stream_decoding_work_maximum_length=2 * _MAX_DECODED,
        array_maximum_element_count=20_000, dictionary_maximum_element_count=4096,
        page_tree_maximum_entries=128, page_tree_maximum_depth=16,
    ):
        reader = PdfReader(BytesIO(data), strict=True, xref_stream_maximum_entries=_MAX_OBJECTS,
                           xref_rebuild_maximum_entries=_MAX_OBJECTS)
        _require(not reader.is_encrypted and "/Prev" not in reader.trailer)
        _require(1 <= reader.trailer["/Size"] <= _MAX_OBJECTS + 1)
        _require(reader.root_object["/Type"] == "/Catalog")
        count = reader.root_object["/Pages"]["/Count"]
        _require(1 <= count <= MAX_PDF_PAGES and len(reader.pages) == count)
        _inspect_objects(reader)
        content_bytes = 0
        for page in reader.pages:
            _require(page["/Type"] == "/Page" and 0 < page.user_unit <= 75_000)
            _require(all(0 < side * page.user_unit <= 14_400
                         for side in (page.mediabox.width, page.mediabox.height)))
            if "/Contents" in page:
                contents = page["/Contents"]
                streams = contents if isinstance(contents, list) else [contents]
                for ref in streams:
                    stream = ref.get_object()
                    _require(isinstance(stream, StreamObject))
                    content_bytes += len(stream.get_data())
                    _require(content_bytes <= _MAX_DECODED)
        return len(reader.pages)


def _parse(media_type: str, data: bytes) -> int:
    # ZIP readers can open archives with arbitrary prefixes.
    _require(b"PK\x05\x06" not in data and b"PK\x06\x06" not in data)
    if media_type == "application/pdf":
        return _pdf(data)
    _require(b"%PDF-" not in data)
    _image(data, "PNG" if media_type == "image/png" else "JPEG")
    return 1


if __name__ == "__main__":
    if sys.platform.startswith("linux"):
        import resource

        resource.setrlimit(resource.RLIMIT_AS, (256 << 20, 256 << 20))
        resource.setrlimit(resource.RLIMIT_CPU, (4, 4))
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    print(_parse(sys.argv[1], sys.stdin.buffer.read(MAX_BYTES + 1)))
