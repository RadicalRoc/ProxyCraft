# ProxyCraft development

[Overview](../README.md) · [User guide](guide.md) · [Release history](../CHANGELOG.md)

## Local environment

The Windows distribution is built with 64-bit CPython 3.12 and Tk. Run from a checkout in PowerShell. A dedicated virtual environment keeps the development dependencies separate from any older installation.

```powershell
py -3.12 -m venv .venv
$python = ".\.venv\Scripts\python.exe"
& $python -m pip install -r tools/requirements-windows.txt
& $python -m proxycraft --version
& $python -m proxycraft --language en
```

`requirements.txt` provides the runtime packages. `tools/requirements-windows.txt` also pins the release build tools. `main.py`, `python -m proxycraft` and the compatibility launcher `photocraft.py` use the same entry point.

## Checks

```powershell
& $python tools/check.py
& $python -m unittest discover -s tests
& $python -m proxycraft --diagnostics check.json --language en
```

`tools/check.py` runs the unit tests and desktop checks with a temporary local data folder. It requires a working desktop and Tk. The individual diagnostics command accepts a **new** JSON filename and reports capabilities without including local paths or deck contents. It checks the bundled icon, graphics libraries, PDF preview, calibration target, project round-trip, sample export, window and file drop support. It reports the effective heading and body families under `interface_fonts`. On Windows, both must resolve to MTG faces. Renderer, templates and external fonts are reported separately because the sample works without them.

For a real rendering check, configure PhotoCraft and templates as described in the [guide](guide.md#rendering-setup). From the repository root, render the fictional Cloud Navigator sample.

```powershell
New-Item -ItemType Directory -Force -Path out
& $python -m proxycraft --card assets/demo.json --art assets/cloud-navigator.png --dpi 450 --upscale off --no-art-search --out out/sample.png
```

Check the PNG, layered `.pcraft` and single-card PDF. Check that the card name can be selected in the PDF. Use `--png-only` when only a raster proof is needed.

## Desktop entry points

```powershell
& $python -m proxycraft --language de
& $python -m proxycraft --deck .\deck.txt
& $python -m proxycraft --project .\example.proxycraft
& $python -m proxycraft --source .\cards --no-render-all
& $python -m proxycraft --help
```

`--deck` opens the interactive import preview. It accepts a public deck URL or a text file. `--folder` sets the initial working folder. `--source` loads an existing card folder. Specify `--selection` with a source folder to restore matching editions from a job report. Use `--template` to open the single-card workflow with a specific PSD.

## Structure

| Area | Modules under `proxycraft/` |
| --- | --- |
| Desktop and languages | `app`, `batch_ui`, `workspace`, `dialogs`, `notices`, `i18n`, `english` |
| Print workspace | `desk`, `queue_ui`, `stage`, `menus`, `theme`, `icons`, `typefaces` |
| Decks and project files | `decks`, `deck_ui`, `ledger`, `project`, `tokens` |
| Art and layout | `catalog`, `match`, `sources`, `quality`, `library`, `style`, `frames/` |
| Rendering and proofing | `engine`, `printing`, `wrap`, `fullart`, `proof`, `render_cache` |
| Print output | `batch`, `pdf`, `layout`, `sheets`, `media`, `calibration` |
| Windows distribution | `diagnostics`, `setup_ui`, `updates`, `update_ui` |

Keep app strings separate from printed text. Add English and German wording for every new control. Test data should be synthetic and should never point to a personal card folder or private deck. The archived Photoshop tree is outside the runtime import path.

## Build the Windows ZIP

```powershell
& $python tools/build_windows.py --dest .\dist
Get-FileHash .\dist\ProxyCraft-1.1.0-windows-x64.zip -Algorithm SHA256
```

The build reads `proxycraft.__version__`, adds the icon and Windows version metadata, bundles the Python application, copies a small allowlist of public documentation and assets, collects notices and runs the packaged desktop check. The destination ZIP must not already exist. Extract the archive to a clean directory, keep `_internal` with the EXE and repeat the sample check before publishing.

The update channel expects a stable GitHub release tagged `proxycraft-vMAJOR.MINOR.PATCH` with `ProxyCraft-MAJOR.MINOR.PATCH-windows-x64.zip` and a GitHub SHA-256 asset digest. Publish the companion `.zip.sha256` file for manual checks. Downloads are verified before being staged into a new directory. Older installs stay available.

The Windows ZIP includes only the [Beleren Proxy interface face](interface-font.md) from the font directory. The private resource lives under `assets/ui` so renderer setup can still detect missing dependencies. Keep the legacy Photoshop app, rendering fonts, renderer, PSD templates, projects, art libraries, local settings and caches out of release artifacts and issue attachments.

The preview scales and pans display coordinates in `stage.py`. PDF layout stays in millimetres. When a change affects rendered card layers, update `render_cache.RENDER_VERSION`. A desktop-only version bump can reuse existing print layers.
