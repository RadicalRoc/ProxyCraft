"""Build the portable Windows release in a clean Python 3.12 x64 environment."""

import argparse
import hashlib
import json
import platform
import shutil
import subprocess
import sys
import tempfile
from importlib.metadata import distribution
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from proxycraft import __version__
from proxycraft.updates import asset_name, numbers


def metadata():
    file_version = (*numbers(__version__), 0)
    return f"""VSVersionInfo(
        ffi=FixedFileInfo(filevers={file_version},prodvers={file_version},mask=63,flags=0,
                          OS=262148,fileType=1,subtype=0,date=(0,0)),
        kids=[StringFileInfo([StringTable('040904B0',[
            StringStruct('CompanyName','RadicalRoc'),
            StringStruct('FileDescription','ProxyCraft print studio'),
            StringStruct('FileVersion','{__version__}'),
            StringStruct('InternalName','ProxyCraft'),
            StringStruct('OriginalFilename','ProxyCraft.exe'),
            StringStruct('ProductName','ProxyCraft'),
            StringStruct('ProductVersion','{__version__}')
        ])]),VarFileInfo([VarStruct('Translation',[1033,1200])])])"""


def notices(folder):
    folder.mkdir()
    for package in (
        "Pillow",
        "numpy",
        "opencv-python-headless",
        "reportlab",
        "pypdf",
        "charset-normalizer",
        "tkinterdnd2",
        "resvg-py",
        "pyinstaller",
    ):
        dist = distribution(package)
        sources = {
            dist.locate_file(f).read_bytes()
            for f in dist.files
            if f.name.lower().startswith(("license", "copying", "notice", "copyright"))
            and ".dist-info" in str(f)
        }
        if not sources:
            raise FileNotFoundError(f"No notice for {package}")
        (folder / f"{package}-{dist.version}.txt").write_bytes(
            b"\r\n\r\n".join(sorted(sources))
        )
    pdfium = distribution("pypdfium2")
    for path in pdfium.files:
        if ".dist-info/licenses/" in str(path):
            output = folder / "pypdfium2" / path.name
            output.parent.mkdir(exist_ok=True)
            shutil.copyfile(pdfium.locate_file(path), output)
    base = Path(sys.base_prefix)
    shutil.copyfile(base / "LICENSE.txt", folder / "Python.txt")
    shutil.copyfile(base / "tcl/tk8.6/license.terms", folder / "Tk.txt")


def build(dest):
    if (
        sys.platform != "win32"
        or platform.architecture()[0] != "64bit"
        or sys.version_info[:2] != (3, 12)
    ):
        raise SystemExit("Use 64-bit Python 3.12 on Windows.")
    import tkinterdnd2

    drag = Path(tkinterdnd2.__file__).parent / "tkdnd/win-x64"
    icon = ROOT / "assets/ProxyCraft.ico"
    dest.mkdir(exist_ok=True, parents=True)
    name = asset_name(__version__)
    archive = dest / name
    if archive.exists():
        raise FileExistsError(archive)
    with tempfile.TemporaryDirectory(prefix="bundle-", dir=dest) as tmp:
        tmp = Path(tmp)
        spec = tmp / "version.txt"
        spec.write_text(metadata(), encoding="utf-8")
        args = [
            sys.executable,
            "-m",
            "PyInstaller",
            "--windowed",
            "--onedir",
            "--noupx",
            "--name",
            "ProxyCraft",
            "--icon",
            str(icon),
            "--version-file",
            str(spec),
            "--distpath",
            str(tmp / "output"),
            "--specpath",
            str(tmp),
            "--workpath",
            str(tmp / "build"),
            "--collect-all",
            "pypdfium2_raw",
            "--collect-data",
            "pypdfium2",
            "--add-data",
            str(drag) + ":tkinterdnd2/tkdnd/win-x64",
        ]
        for file in ("ProxyCraft.ico", "ProxyCraft.png"):
            args.extend(["--add-data", str(ROOT / "assets" / file) + ":assets"])
        # The private interface face does not replace the renderer's font folder.
        args.extend(
            ["--add-data", str(ROOT / "fonts" / "BelerenProxy-Bold.ttf") + ":assets/ui"]
        )
        # PyInstaller receives explicit assets only, never the project or user settings directory.
        subprocess.run([*args, str(ROOT / "main.py")], check=True, cwd=ROOT)
        app = tmp / "output/ProxyCraft"
        shutil.copyfile(icon, app / "ProxyCraft.ico")
        (app / "VERSION.txt").write_text(__version__ + "\n", "ascii")
        for filename in (
            "LICENSE.md",
            "README.md",
            "CHANGELOG.md",
            "docs/guide.md",
            "docs/de.md",
            "docs/development.md",
            "docs/icon.md",
            "docs/interface-font.md",
            "docs/cloud-navigator.md",
            "docs/start.png",
            "docs/single-card.png",
            "docs/workspace.png",
            "legacy/README.md",
            "assets/ProxyCraft.png",
            "assets/ProxyCraft.ico",
            "assets/demo.json",
            "assets/cloud-navigator.png",
            "assets/cloud-preview.png",
        ):
            path = ROOT / filename
            (app / filename).parent.mkdir(exist_ok=True)
            shutil.copyfile(path, app / filename)
        notices(app / "licenses")
        shutil.copyfile(
            ROOT / "docs" / "interface-font.md", app / "licenses" / "interface-font.md"
        )
        test = tmp / "diagnostics.json"
        subprocess.run(
            [
                str(app / "ProxyCraft.exe"),
                "--diagnostics",
                str(test),
                "--language",
                "en",
            ],
            cwd=tmp,
            check=True,
            timeout=80,
        )
        result = json.loads(test.read_text("utf8"))
        if not result["standalone"] or not result["ok"] or not result["drop"]:
            raise RuntimeError(result)
        print("Desktop smoke test passed")
        package = tmp / name
        with ZipFile(
            package, "x", compression=ZIP_DEFLATED, compresslevel=7
        ) as zipfile:
            for file in sorted(app.rglob("*")):
                if not file.is_file():
                    continue
                if file.suffix.lower() in {
                    ".proxycraft",
                    ".pcraft",
                    ".psd",
                    ".ini",
                    ".lnk",
                }:
                    raise ValueError(f"Unexpected asset {file.name}")
                zipfile.write(file, file.relative_to(app.parent).as_posix())
        with package.open("rb") as f:
            sha = hashlib.file_digest(f, "sha256").hexdigest()
        package.rename(archive)
        archive.with_suffix(".zip.sha256").write_text(f"{sha}  {name}\n", "ascii")
        print(f"{name}   {archive.stat().st_size} bytes   {sha}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dest", type=Path, default=ROOT / "dist")
    build(parser.parse_args().dest.resolve())
