"""Run local tests and both desktop languages in a separate application data folder."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def main():
    with tempfile.TemporaryDirectory(prefix="proxycraft-check-") as temp:
        work = Path(temp)
        env = os.environ.copy()
        env.update(LOCALAPPDATA=temp, PYTHONNOUSERSITE="1", PYTHONUTF8="1")
        for key in ("PYTHONPATH", "PROXYCRAFT_LANGUAGE", "PHOTOCRAFT_CLI"):
            env.pop(key, None)

        def run(*args):
            subprocess.run([sys.executable, "-B", *args], cwd=ROOT, env=env, check=True)

        run("-m", "unittest", "discover", "-s", "tests")
        for lang in ("en", "de"):
            report = work / f"{lang}.json"
            run("-m", "proxycraft", "--language", lang, "--diagnostics", str(report))
            data = json.loads(report.read_text("utf8"))
            if not data["ok"] or not data["drop"] or data["language"] != lang:
                raise RuntimeError(data)
            print(f"ProxyCraft {data['version']} / {lang} desktop passed")


if __name__ == "__main__":
    main()
