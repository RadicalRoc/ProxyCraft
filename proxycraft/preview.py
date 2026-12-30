"""Read a single local card at preview resolution."""

import io
from threading import Lock
from zipfile import ZipFile
from PIL import Image

_PDF_LOCK = Lock()


def pdf_thumbnail(path, limit=480):
    # PDFium calls from separate preview workers must not overlap.
    with _PDF_LOCK:
        from pypdfium2 import PdfDocument

        with PdfDocument(str(path)) as document:
            if len(document) != 1:
                raise ValueError(
                    "Für PDF-Import wird eine ungeschützte Einzelkarte benötigt."
                )
            page = document[0]
            scale = limit / max(page.get_size())
            pixels = page.render(scale=scale)
            try:
                return pixels.to_pil().copy()
            finally:
                pixels.close()
                page.close()


def layer_thumbnail(path):
    with ZipFile(path) as z:
        if z.getinfo("thumb.png").file_size > 32 * 1024**2:
            raise ValueError("Invalid preview size")
        with Image.open(io.BytesIO(z.read("thumb.png"))) as image:
            return image.copy()
