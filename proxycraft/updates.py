"""GitHub release discovery and side-by-side installation of the Windows build.

The repository and asset names are fixed. A new copy is staged only after
checking its size and the GitHub asset digest. Running files are never replaced.
"""

from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path, PureWindowsPath
import re
import shutil
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit
from urllib.request import build_opener, HTTPRedirectHandler, Request
from zipfile import ZipFile

from proxycraft import __version__
from proxycraft.i18n import t

REPO = "RadicalRoc/ProxyCraft"
RELEASES = f"https://github.com/{REPO}/releases"
LATEST = f"https://api.github.com/repos/{REPO}/releases/latest"
TAG_PREFIX = "proxycraft-v"
MAX_DOWNLOAD = 350 * 1024**2
MAX_EXPANDED = 1200 * 1024**2
ALLOWED_HOSTS = {
    "api.github.com",
    "github.com",
    "release-assets.githubusercontent.com",
    "objects.githubusercontent.com",
    "github-releases.githubusercontent.com",
}
INSTALL_ROOT = Path(os.getenv("LOCALAPPDATA", Path.home())) / "Programs" / "ProxyCraft"


@dataclass(frozen=True)
class Release:
    version: str
    url: str
    digest: str
    size: int

    @property
    def newer(self):
        return numbers(self.version) > numbers(__version__)

    @property
    def notes(self):
        return f"{RELEASES}/tag/{TAG_PREFIX}{self.version}"


def numbers(version):
    if not isinstance(version, str) or not re.fullmatch(
        r"(?:0|[1-9]\d{0,5})(?:\.(?:0|[1-9]\d{0,5})){2}", version, re.ASCII
    ):
        raise ValueError(
            t("Unsupported version.", "Nicht unterstützte Versionsnummer.")
        )
    return tuple(map(int, version.split(".")))


def asset_name(version):
    numbers(version)
    return f"ProxyCraft-{version}-windows-x64.zip"


def release(data):
    tag = data.get("tag_name")
    if (
        data.get("draft")
        or data.get("prerelease")
        or not isinstance(tag, str)
        or not tag.startswith(TAG_PREFIX)
    ):
        raise ValueError(
            t(
                "No stable ProxyCraft release.",
                "Keine stabile ProxyCraft-Version verfügbar.",
            )
        )
    version = tag[len(TAG_PREFIX) :]
    name = asset_name(version)
    link = f"{RELEASES}/download/{tag}/{name}"
    matches = [a for a in data.get("assets", []) if a.get("name") == name]
    if len(matches) != 1:
        raise ValueError(
            t("Windows package not available.", "Windows-Paket ist nicht verfügbar.")
        )
    package = matches[0]
    size = package.get("size")
    checksum = package.get("digest")
    if (
        package.get("browser_download_url") != link
        or type(size) is not int
        or not 0 < size <= MAX_DOWNLOAD
        or not isinstance(checksum, str)
        or not re.fullmatch("sha256:[0-9a-f]{64}", checksum)
    ):
        raise ValueError(
            t(
                "Missing or invalid package details.",
                "Paketangaben fehlen oder sind ungültig.",
            )
        )
    return Release(version, link, checksum[7:], size)


class GitHubOnly(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        parts = urlsplit(newurl)
        if parts.scheme != "https" or parts.netloc not in ALLOWED_HOSTS:
            raise OSError(
                t("Update redirect rejected.", "Update-Weiterleitung abgelehnt.")
            )
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def request(url, accept):
    if urlsplit(url).netloc not in ALLOWED_HOSTS or urlsplit(url).scheme != "https":
        raise ValueError("Invalid GitHub URL")
    headers = {"Accept": accept, "User-Agent": "ProxyCraft/" + __version__}
    return build_opener(GitHubOnly()).open(Request(url, headers=headers), timeout=30)


def latest():
    with request(LATEST, "application/vnd.github+json") as response:
        data = response.read(1_000_001)
    if len(data) > 1_000_000:
        raise ValueError("Release response too large")
    result = json.loads(data)
    if not isinstance(result, dict):
        raise ValueError("Invalid GitHub response")
    return release(result)


def verify(path, info):
    path = Path(path)
    with path.open("rb") as f:
        if (
            path.stat().st_size != info.size
            or hashlib.file_digest(f, "sha256").hexdigest() != info.digest
        ):
            raise ValueError(
                t(
                    "Package checksum or size mismatch.",
                    "Paketgröße oder Prüfsumme stimmt nicht.",
                )
            )


def unpack(path, dest):
    """Only allow regular files beneath ProxyCraft in a newly created directory."""
    with ZipFile(path) as archive:
        members = archive.infolist()
        if (
            not members
            or len(members) > 10000
            or sum(m.file_size for m in members) > MAX_EXPANDED
        ):
            raise ValueError("Invalid package size")
        names = set()
        files = []
        for item in members:
            parts = item.filename.rstrip("/").split("/")
            if (
                not parts
                or parts[0] != "ProxyCraft"
                or item.orig_filename != item.filename
                or "\\" in item.filename
                or any(
                    not part
                    or part in (".", "..")
                    or part[-1] in ". "
                    or re.search(r'[<>:"|?*\x00-\x1f]', part)
                    or PureWindowsPath(part).is_reserved()
                    for part in parts
                )
                or stat.S_ISLNK(item.external_attr >> 16)
                or item.flag_bits & 1
            ):
                raise ValueError("Invalid package path")
            if item.is_dir():
                continue
            key = "/".join(parts).casefold()
            if key in names or len(parts) < 2:
                raise ValueError("Duplicate or invalid file")
            names.add(key)
            files.append((item, Path(*parts[1:])))
        needed = {
            "proxycraft/proxycraft.exe",
            "proxycraft/proxycraft.ico",
            "proxycraft/version.txt",
        }
        if not needed <= names:
            raise ValueError("Incomplete ProxyCraft package")
        dest.mkdir()
        for item, relative in files:
            out = dest / relative
            out.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(item) as source, out.open("xb") as target:
                shutil.copyfileobj(source, target, 1024**2)
    return dest / "ProxyCraft.exe"


def stage(path, info, root=INSTALL_ROOT):
    numbers(info.version)
    verify(path, info)
    root.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(prefix="stage-", dir=root) as work:
        source = Path(work) / "app"
        app = unpack(path, source)
        if (source / "VERSION.txt").read_text("ascii").strip() != info.version:
            raise ValueError("Wrong package version")
        with app.open("rb") as f:
            if f.read(2) != b"MZ":
                raise ValueError("Invalid Windows executable")
        for idx in range(1000):
            dest = root / (info.version if idx == 0 else f"{info.version}-{idx + 1}")
            if dest.exists():
                continue
            source.rename(dest)
            return dest / app.name
    raise FileExistsError(root)


def install(info, root=INSTALL_ROOT, progress=lambda n: None):
    if (
        info.url
        != f"{RELEASES}/download/{TAG_PREFIX}{info.version}/{asset_name(info.version)}"
    ):
        raise ValueError("Invalid asset URL")
    if not info.newer or not 0 < info.size <= MAX_DOWNLOAD:
        raise ValueError("Unexpected update version or size")
    with TemporaryDirectory(prefix="proxycraft-update-") as work:
        package = Path(work) / "release.zip"
        n = 0
        with (
            request(info.url, "application/octet-stream") as response,
            package.open("xb") as fp,
        ):
            while data := response.read(1024**2):
                n += len(data)
                if n > info.size:
                    raise ValueError("Package larger than expected")
                fp.write(data)
                progress(n / info.size)
        return stage(package, info, root)


def shortcut(exe, folder=None, desktop=None):
    """Only the fixed ProxyCraft shortcut is updated. Arguments travel as data."""
    exe = Path(exe).resolve()
    icon = exe.parent / "ProxyCraft.ico"
    if not exe.is_file() or exe.name != "ProxyCraft.exe" or not icon.is_file():
        raise FileNotFoundError(exe)
    env = os.environ.copy()
    env.update(
        PROXYCRAFT_TARGET=str(exe),
        PROXYCRAFT_ICON=str(icon),
        PROXYCRAFT_DESKTOP=str(desktop or ""),
        PROXYCRAFT_OUTPUT=str(folder or ""),
    )
    command = r"""
$ErrorActionPreference = 'Stop'
$root = if ($env:PROXYCRAFT_DESKTOP) { $env:PROXYCRAFT_DESKTOP } else {
    [Environment]::GetFolderPath([Environment+SpecialFolder]::DesktopDirectory)
}
$link = Join-Path $root 'ProxyCraft.lnk'
$ws = New-Object -ComObject WScript.Shell
$item = $ws.CreateShortcut($link)
$item.TargetPath = $env:PROXYCRAFT_TARGET
$item.WorkingDirectory = Split-Path -LiteralPath $env:PROXYCRAFT_TARGET
$item.IconLocation = $env:PROXYCRAFT_ICON + ',0'
$item.Description = 'ProxyCraft'
$item.Arguments = if ($env:PROXYCRAFT_OUTPUT) { '--folder "' + $env:PROXYCRAFT_OUTPUT + '"' } else { '' }
$item.Save()
"""
    powershell = (
        Path(os.environ["SystemRoot"])
        / "System32/WindowsPowerShell/v1.0/powershell.exe"
    )
    subprocess.run(
        [powershell, "-NoProfile", "-NonInteractive", "-Command", command],
        env=env,
        check=True,
        timeout=25,
        capture_output=True,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )


def launch(exe, folder, project=None):
    args = [str(exe), "--folder", str(folder)]
    if project:
        args += ["--project", str(project)]
    env = os.environ.copy()
    if getattr(sys, "frozen", False):
        env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    return subprocess.Popen(args, cwd=exe.parent, env=env)
