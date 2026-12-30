<p align="center">
  <img src="assets/ProxyCraft.png" width="104" alt="ProxyCraft">
</p>

<h1 align="center">ProxyCraft</h1>
<p align="center">
  A Windows print studio for custom cards and playtest decks.<br>
  Arrange a single card, print an entire deck, or reprint just the copies that changed.
</p>

<p align="center">
  <a href="https://github.com/RadicalRoc/ProxyCraft/releases/latest"><strong>Download for Windows x64</strong></a>
  · <a href="docs/guide.md">English guide</a>
  · <a href="docs/de.md">Deutsche Anleitung</a>
  · <a href="CHANGELOG.md">What's new</a>
</p>

![ProxyCraft with the print queue, an empty sheet and the export settings](docs/start.png)

## Your first sheet

1. Download the Windows ZIP from [Releases](https://github.com/RadicalRoc/ProxyCraft/releases/latest), extract the whole folder and open `ProxyCraft.exe`.
2. Choose **Try sample sheet**. Drag a card to any empty slot. The scale, color and type samples work offline.
3. Select **Create print PDF** and then **Open PDF**. Print portrait A4 at **100% / Actual size**. The scale on the first card should measure exactly 50 mm.

Use the globe button marked **EN** or **DE** to switch between English and German. To add the app to your desktop, choose **Help → Updates and shortcut**.

## Inside the print workspace

Import your deck on the left, arrange cards on the A4 preview and choose an export preset on the right. Click either sidebar icon above the sheet for more room. Zoom with `Ctrl` and the mouse wheel, then drag with the middle button to pan. Preview zoom leaves the print size unchanged.

![The three offline test cards on a partial A4 sheet with cut marks](docs/workspace.png)

For a closer look at an individual card, open the [single-card editor](docs/single-card.png) with the pen button. The fictional Cloud Navigator sample is ready to preview offline.

## Two ways to work

| You have | Start here | Requirements |
| --- | --- | --- |
| Finished card images or single-card PDFs | **Rendering → Place finished cards** and **Files**, or drop files on the sheet | The Windows package includes everything for this workflow. |
| A decklist, card name or chosen printing | **Decklist** or **+ Card** and **Re-render all cards** | Install [PhotoCraft with its CLI](https://photocraft.im/download), compatible Proxyshop PSD templates and the fonts your templates use. Open **Help → Set up rendering** to check them. |

The Windows package includes the Python runtime and the [Beleren Proxy interface face](docs/interface-font.md). ProxyCraft uses Plantin MT Pro for body text when it is available locally. PhotoCraft, PSD templates and the font collection for rendering are separate. Card lookup and public deck imports use online services. See the [setup guide](docs/guide.md#rendering-setup) for details.

## From deck change to reprint

- **Keep the printing.** Import a public Archidekt or Moxfield link, paste text or open a list. ProxyCraft uses supplied printing IDs, set codes and collector numbers. Review uncertain matches and choose individual copies.
- **Proof both sides.** Compare a reference with a render at up to 800%, inspect text warnings, and adjust size, spacing, position or artwork crop per face. Lock a favorite illustration for later.
- **Arrange the sheet.** Place up to nine 63 × 88 mm cards on A4 with cut marks. Leave spaces on partially used sheets, pair double-faced cards and add custom backs to single-sided cards.
- **Save your work.** A `.proxycraft` project keeps card data, edits, local input files, print settings and a count of confirmed copies. Save again after confirming a print.
- **Print only the changes.** Use **Update deck**, inspect added, removed and revised copies, then export the selection. Export history and physical print confirmations are tracked separately.

## Run from source

Use 64-bit Python 3.12 with Tk on Windows. Run these commands from the repository root in PowerShell.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m proxycraft --language en
```

For the command line, offline checks and release build, see [Development](docs/development.md). The [changelog](CHANGELOG.md) covers the 1.1 workspace and earlier releases.

## Credits and scope

ProxyCraft grew out of [Investigamer's Proxyshop](https://github.com/Investigamer/Proxyshop). The original Photoshop code is preserved under [legacy/proxyshop](legacy/README.md). ProxyCraft uses the local [PhotoCraft CLI](https://photocraft.im/guides/mcp-cli) for new renders. See the [guide](docs/guide.md#data-and-artwork) for data sources and [icon notes](docs/icon.md) for the application mark and [illustration notes](docs/cloud-navigator.md) for the fictional demo card.

This is an independent fan project for personal playtesting. Use artwork and fonts you have permission to use. The project is unaffiliated with Wizards of the Coast and the linked services. Card names, art, fonts and other third-party assets belong to their respective owners. The source code is available under the [Mozilla Public License 2.0](LICENSE.md).
