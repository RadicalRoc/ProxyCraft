# ProxyCraft 1.1 · User guide

[Overview](../README.md) · [Deutsch](de.md) · [Build and CLI](development.md)

## Start with one sheet

Extract the complete [Windows x64 ZIP](https://github.com/RadicalRoc/ProxyCraft/releases/latest) to a writable folder. Keep `_internal` next to `ProxyCraft.exe`. Start the EXE, then click the globe marked **EN** or **DE** at the top right to choose the interface language. The language of card text is set separately when selecting a printing.

The app starts with an empty sheet so a previous job cannot be included by accident. **Try sample sheet** loads three offline test cards. Try moving a card, choosing **Create print PDF** and opening the result. In your PDF viewer select A4 portrait and **Actual size / 100%**. Turn off fit-to-page. Check the 50 mm scale on the first card before cutting.

For finished cards expand **Rendering** and choose **Place finished cards** first. Drop a folder or files on the sheet, or choose **Files**. Supported image formats include PNG, JPEG, TIFF, WebP and BMP. A finished PDF must contain one card with a 63 × 88 mm trim ratio. Use the actual card file, not a previous A4 sheet. Ready-made PDFs retain their original text and colors. Some layered `.pcraft` inputs need PhotoCraft.

## Find your way around

![The print workspace with three offline test cards](workspace.png)

- **Print queue** on the left shows recent projects until you start a sheet. Search by card, set or collector number with `Ctrl+F`. The three dots open folder, report and list options. Small previews can come from the local cache. Scrolling the queue does not download additional images.
- **Sheet preview** in the middle shows cut marks for one to nine cards. The buttons next to the project name hide either sidebar. Scroll over the sheet or use `Page Up` and `Page Down` to change pages. A single selection follows the visible sheet. Multi-selection stays intact. On the reverse page, **Compare**, **Art** and **Type** open the back of the selected double-faced card.
- **Settings** on the right contains **Sheet layout**, **Rendering**, **Colour & quality** and **Output**. Click a heading to open or close it. On a shorter display, open **Rendering** to see the mode and resolution. Scroll this panel for more settings.
- **Zoom** with `Ctrl` and the wheel from 75% to 300%. Drag with the middle button to pan and click the percentage or press `Ctrl+0` to fit the sheet. Neither zoom nor hiding the sidebars affects print scale or PDF positions.
- **Keyboard** users can press `F10`, navigate the menu with the arrow keys, choose with `Enter` and close with `Esc`. The top-right pen button opens the separate single-card editor. Use **+ Card** in the queue when you want cut marks.

Headings use Beleren Proxy. The app uses Plantin MT Pro for body text when available and Beleren Proxy otherwise. The built-in tests use the same typefaces. Native Windows title bars and file pickers follow the system. See [interface type](interface-font.md).

## Rendering setup

The [single-card editor](single-card.png) opens with the fictional Cloud Navigator sample. Its preview works offline. Exporting it requires the local renderer described below.

For fresh renders from card names and lists, open **Help → Set up rendering**.

1. Install [PhotoCraft](https://photocraft.im/download). ProxyCraft uses its local [command-line interface](https://photocraft.im/guides/mcp-cli). Version 0.24.6 was used for testing. If automatic detection fails, browse to `photocraft-cli.exe`. The `PHOTOCRAFT_CLI` environment variable overrides the saved path.
2. Select your folder of compatible [Proxyshop](https://github.com/Investigamer/Proxyshop) PSD templates. Start with `normal.psd`. Card families such as modal double-faced cards need additional matching templates. Standard templates use named layers at 3264 × 4440 pixels and 1200 ppi. An arbitrary PSD is unlikely to work.
3. Install your licensed fonts for PhotoCraft. If the PDF engine cannot find the font files, choose their folder in the same dialog. **Check** shows exactly which files are missing. Requirements depend on the layout. Common families include Beleren, Plantin MT Pro and Proxyglyph.
4. Optionally select Upscayl's `resources` folder for illustration enlargement. Automatic mode can use PhotoCraft when Upscayl is unavailable.
5. Choose **Save**, then try a single printing with the **Preview** preset. Use **Re-render all cards** for a checked job. Missing printings or unsupported frames must be resolved before a complete PDF can be produced. **Allow standard frame** explicitly permits a different frame for supported alternatives.

A lower-resolution preview can reveal a placement issue quickly. Switching to a higher output resolution increases the number of pixels available for the render. It cannot restore detail missing from the original artwork.

## Build a print queue

- **Decklist** (`Ctrl+O`) accepts a publicly readable [Archidekt](https://archidekt.com/) or [Moxfield](https://moxfield.com/) URL, pasted text or a plain-text file. No login is required. If a link is private or the service limits access, use a text export with printing information.
- **Find cards** resolves the main deck and commander. Include optional sections if needed. Review checkboxes and quantities before adding. To print a few cards, deselect all first and select only the wanted rows.
- A printing ID or a set code plus collector number identifies the requested edition. A name alone gives a proposed printing. Inspect uncertain matches with **Choose printing**. Keep the chosen language with `[en]` or `[de]`.
- **+ Card** (`Ctrl+N`) or a free slot opens the gallery. Use the quantity field for repeated copies. **Project → Find matching tokens** offers related tokens from available card metadata. Choose which suggestions to add.
- Open the three dots next to **Print queue**. **Save list** exports resolved printings as text. Use **Save** for an editable project with files and adjustments.

```text
Deck
2 Sol Ring (CMM) 410
1x Lightning Bolt
1 [MH3:244] Fell the Profane
1 Arcane Signet (FRC) 20 [en]

Sideboard
1 Island
```

## Keep track of changes

1. Save a `.proxycraft` project with `Ctrl+S`. This keeps printing data, local source files, custom art and backs, crops, text edits, card positions, calibration, print history and pending work. Lookup caches and your installation remain local. Online references, templates, fonts and the renderer can still be needed to render again.
2. After printing on paper, choose **Print → Confirm last PDF printed**. You can also mark individual copies or the whole project. Save again. Merely exporting a PDF never confirms a physical print.
3. **Update deck** (`Ctrl+R`) opens the saved source link or accepts a revised list. Review the proposed changes before applying them. Matching printings retain their local edits. Compare repeated cards by copy count.
4. Choose **Changes**. It uses confirmed prints when available, otherwise the export history. The **Print** menu lets you explicitly choose either comparison. New and revised copies can be exported together. Removing a card does not generate a print.
5. If you changed the paper, calibration or resolution, select any copies you want to reprint manually. Changing a printer setting alone does not count as a deck change.

Use **Project → Recent projects** to reopen a saved job, or **Recover last session** for the most recent local autosave. Recovery is separate from the named project. Save explicitly before sharing or moving a project. A project may contain private deck links, text and artwork. **Forget deck link** removes the saved source URL.

## Proof the design

**Compare** (`F6`) opens the selected face beside the original. When available, ProxyCraft uses the last export. Otherwise it prepares a preview. Zoom and pan are synchronized. Toggle **Slider** to slide between images, **Text** to focus on the rules box and **Highlight** to inspect warnings.

**Design → Check type across all cards** looks for a changed line count, different text size and potential clipping. These are visual estimates. Textless, irregular or heavily stylized printings may need manual review. **Type** edits the selected face. Adjust text, point size, leading and offsets, then **Refresh preview** and **Apply**. Zero size or leading lets the layout decide. Custom sizing is available on supported editable frames.

**Art** (`F7`) shows available sources and the crop before enlargement. Drop a local image, center or reposition the crop, then choose **Use artwork**. You can remember the choice for that printing and protect it from replacement. **Design → Check weak illustrations** only searches below the selected quality threshold and for partial crops. Review proposals before applying them. A higher-resolution match is not guaranteed.

Use **Design → Deck style** for modern frames or removing flavor text where supported. **Use matching basic lands** unifies existing basic-land choices. **Default deck back** and **Card back for selection** work on single-sided cards. The playable reverse of a two-sided card takes precedence.

## Sheets and printing

Drag a card to move it. Dropping on an occupied slot swaps the cards. **Edit → Move to sheet and slot** moves a card between sheets. Empty rows and columns do not get extra card outlines. **Auto-arrange sheets** releases reserved positions. **Print selection** (`Ctrl+P`) keeps explicit slots and packs unpinned copies into available spaces. Fully empty pages are skipped.

| Preset | Resolution | Best use |
| --- | ---: | --- |
| Preview | 450 ppi | Quick checks without external upscaling |
| Print | 1200 ppi | Compact image layer with live text on supported renders |
| Maximum | 2400 ppi | Lossless sheet image compression and layered projects for supported renders |

Text and symbols already baked into a flat image remain rasterized. A job writes to a new output folder with a report. **PDF per sheet or pair** separates large jobs. **Reuse completed renders** makes repeated exports faster. After a stop, use **Print → Resume interrupted job**. If the app closed, recover the session first. Manage cached files under **Print → Render cache**.

Single-sided sheets and duplex pairs use separate PDFs. **Pair two-sided cards** groups modal and transforming cards with their matching backs. In `MDFC-A4.pdf`, odd pages are fronts and even pages are backs. Print in portrait at 100%, **flip on the long edge**, keep the top edge up and cut using the front marks. Each back moves to the opposite column without reversing its lettering. Duplex sheets use a 4 mm gap and 2 mm back allowance.

**Edit → Move to sheet and slot** opens a 3 × 3 grid. Choose the front sheet and slot, then confirm **Place**. The bright cell is your destination. Occupied cells are shaded and the dialog tells you when two cards will swap. Single-sided and duplex sheets have separate front sheet numbers. You can undo the move with `Ctrl+Z`.

### Calibrate your printer

1. Click the printer icon beside **Settings**. Choose vinyl, photo paper or plain paper. Create the two-page test PDF and print it on your chosen stock at actual size with the same duplex settings as the final job.
2. Measure both 100 mm rulers, enter their measured lengths and click **Calculate** once per test sheet. X and Y scale can each be adjusted from 98% to 102%.
3. View the crosses through the paper from the back. Move the rings towards the crosses. Positive X moves right, positive Y moves down. Each axis allows ±3 mm.
4. Use the color and gray patches to check brightness, contrast and saturation. A printer ICC profile requires full re-rendering with vinyl correction off. Avoid applying the same color correction twice.
5. **Project only** keeps changes in this job. **Save and apply** stores the media profile locally. Choose **Save as default** to start future jobs with it. Print a second test before committing a full deck.

## Data and artwork

ProxyCraft reads card data, printing references and token relationships from [Scryfall](https://scryfall.com/). Image matching may download a pinned [ManaMesh](https://github.com/KarimLeexz/ManaMesh) index. Optional artwork lookup checks [MTGPics](https://www.mtgpics.com/), [Art of MTG](https://www.artofmtg.com/), [Original Magic Art](https://www.originalmagicart.store/) and selected artist portfolios. Availability varies. Use material you are allowed to print.

Remote lookups send request information such as the deck ID or card name to the relevant service. Matching and rendering run locally. Local images are not uploaded. The artwork-search toggle controls additional image sources. Card data, reference images, deck links and update checks are separate requests. For an offline test, use finished files or the sample project.

Settings and caches use `%LOCALAPPDATA%\ProxyshopPhotoCraft` to keep older installations working. You can put local illustrations in its `Artworks` folder, for example `znr-264.png` and `znr-264-back.png`. Check the output report before sharing it because it can contain local paths.

## Updates

**Help → Updates and shortcut** checks the latest stable [GitHub release](https://github.com/RadicalRoc/ProxyCraft/releases). Daily startup checks are optional. Installation requires confirmation. ProxyCraft checks the ZIP size and GitHub asset digest, installs into a separate version folder under `%LOCALAPPDATA%\Programs\ProxyCraft` and can update the desktop shortcut. Existing versions remain available. Save the project before opening the new version.
