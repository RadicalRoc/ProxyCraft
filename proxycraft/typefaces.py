"""MTG interface faces shared by the desktop and its built-in test prints."""

from functools import lru_cache

from proxycraft.catalog import ROOT, font_path

DISPLAY = "Beleren Proxy"
READING = "Plantin MT Pro"
TITLE_FILE = "BelerenProxy-Bold.ttf"
BODY_FILE = "PlantinMTProRg.TTF"


def resource(filename):
    packaged = ROOT / "assets" / "ui" / filename
    return packaged if packaged.is_file() else font_path(filename)


@lru_cache(maxsize=1)
def test_print_faces():
    """Only for the offline sample and alignment targets. No card font substitution."""
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFError, TTFont

    def register(file):
        name = "PC-" + file.name
        pdfmetrics.registerFont(TTFont(name, str(file)))
        return name

    heading = register(resource(TITLE_FILE))
    regular = resource(BODY_FILE)
    if regular.is_file():
        try:
            return heading, register(regular)
        except (TTFError, OSError):
            pass
    return heading, heading
