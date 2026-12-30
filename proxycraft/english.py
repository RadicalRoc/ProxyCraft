"""English UI boundaries for engine messages and bilingual legacy job reports."""

import re

TEXT = {
    "Ungültiges Set.": "Invalid set.",
    "Set-Symbol ist leer.": "Set symbol is empty.",
    "Illustration und Ausschnitt prüfen …": "Checking illustration and crop…",
    "Upscayl fehlt oder das interne 4×-Bild würde 85 Megapixel überschreiten.": "Upscayl is missing or the internal 4× image would exceed 85 megapixels.",
    "PhotoCraft skaliert das Artwork ohne KI.": "PhotoCraft is resizing the artwork without AI.",
    "Upscayl · High Fidelity · Ausgabe {}× …": "Upscayl · High Fidelity · {}× output…",
    "Upscayl konnte das Bild nicht vergrößern.": "Upscayl could not enlarge the image.",
    "Upscayl hat eine unerwartete Größe geliefert.": "Upscayl returned an unexpected size.",
    "Upscayl war nicht verfügbar. PhotoCraft skaliert das Artwork.": "Upscayl unavailable. PhotoCraft is resizing the illustration.",
    "Für dieses Sonderlayout fehlt ein Referenzbild der Ausgabe.": "This layout needs a reference image of the selected printing.",
    "PhotoCraft-Projekt exportieren …": "Exporting PhotoCraft project…",
    "Keine passenden Eingabedateien. Zuerst den ursprünglichen Kartenordner wählen.": "No matching input files. Choose the original card folder first.",
    "Abweichende Ausgabe": "Printing mismatch",
    "Ungültige Kartenseite in der Druckliste.": "Invalid card face in the queue.",
    "JSON benötigt Automatik oder Neurendern.": "JSON needs automatic mode or re-rendering.",
    "Keine einzelne Karte im Scryfall-Format.": "Expected one card in Scryfall format.",
    "Keine fertige Karte im Format 63 × 88 mm.": "Expected a finished 63 × 88 mm card.",
    "{}. Bitte das Motiv mit [SET] {Nummer} kennzeichnen.": "{}. Include [SET] {number} in the filename.",
    "Randloses Motiv – die gewünschte Originalausgabe in der Vorschau auswählen.": "Borderless illustration. Choose the original printing in the preview.",
    "Immer alle neu rendern benötigt eine Edition.": "Choose a printing for every card before re-rendering.",
    "Cache nicht verfügbar": "Cache unavailable",
    "A4 aufbereiten …": "Preparing A4 sheet…",
    "MDFC benötigt zwei vollständige Druckseiten.": "Double-faced cards require two complete faces.",
    "Offene Editionen · {}": "Unresolved printings · {}",
    "Edition prüfen …": "Checking printing…",
    "Rahmen prüfen · {}": "Review frames · {}",
    "Sonderrahmen prüfen …": "Checking special frames…",
    "Modus und Eingabeordner prüfen.": "Check the mode and input folder.",
    "ICC-Ausgabe benötigt den vollständigen Neusatz aller Karten.": "ICC output requires re-rendering all cards.",
    "Prüfen …": "Checking…",
    "MDFC mit mehreren Drucken. Vor dem Wenden die Ausgabe wählen.": "Multiple printings for this double-faced card. Choose one before duplex printing.",
    "Prüfen · ": "Review · ",
    "Unbekannte Quelle für Kartendaten.": "Unknown card data source.",
    "Keine passende Ausgabe gefunden. Name, Sprache oder Set prüfen.": "No matching printing. Check the name, language or set.",
    "Ungültige Antwortgröße.": "Invalid response size.",
    "Set und Sammlernummer prüfen.": "Check set and collector number.",
    "Sprache muss de oder en sein.": "Use de or en for the card language.",
    "Die angeforderte Ausgabe ist nicht verfügbar.": "The requested printing is unavailable.",
    "Bitte einen Kartennamen angeben.": "Enter a card name.",
    "Kein passender Spielstein gefunden. Englischen Token-Namen prüfen.": "No matching token. Check its English name.",
    "Keine Papierausgabe gefunden.": "No paper printing found.",
    "Bildindex konnte nicht verifiziert werden.": "Image index verification failed.",
    "Unerwarteter Bildindex.": "Unexpected image index.",
    "Für einen Bildvergleich fehlen erkennbare Details.": "Too few distinct details to compare these images.",
    "Artwork nicht sicher erkannt. Bitte Kartennamen ergänzen.": "Uncertain artwork match. Enter the card name.",
    "Das Bild passt zu mehreren Karten. Bitte Namen ergänzen.": "Multiple matches. Enter the card name.",
    "{} Eine Suche per Namen ist möglich.": "{} You can search by name.",
    "{}.psd fehlt. Bitte den Vorlagenordner auswählen.": "{}.psd is missing. Choose a template folder.",
    "Keine Karten im gewählten Teil der Deckliste gefunden.": "No cards found in this part of the deck.",
    "Bitte höchstens {} Karten pro Import auswählen.": "Select up to {} cards per import.",
    "Kartennamen prüfen.": "Check the card name.",
    "Ungültige Anzahl für {}. Erlaubt sind 1 bis {}.": "Invalid quantity for {}. Enter 1 to {}.",
    "Setcode für {} prüfen.": "Check the set code for {}.",
    "Ungültige Druck-ID für {}.": "Invalid printing ID for {}.",
    "Die Textdatei ist größer als 1 MB.": "Text file exceeds 1 MB.",
    "Bitte eine Deckliste als Textdatei auswählen.": "Choose a plain text decklist.",
    "Anzahl bitte als positive ganze Zahl angeben.": "Enter a positive whole number.",
    "Kartennamen ergänzen.": "Enter a card name.",
    "Die Deckliste ist zu lang.": "Decklist too long.",
    "Zeile {} – {}": "Line {} – {}",
    "Bitte einen Archidekt- oder Moxfield-Decklink mit /decks/ eingeben.": "Paste an Archidekt or Moxfield URL containing /decks/.",
    "Deckantwort zu groß.": "Deck response too large.",
    "Keine lesbare Deckliste von {}. {}": "Could not read the decklist from {}. {}",
    "{} liefert keine eindeutige Ausgabe für {}. {}": "{} does not specify a unique printing for {}. {}",
    "Unbekannter Deckdienst.": "Unsupported deck host.",
    "Deckdaten von {} unvollständig. {}": "Incomplete deck data from {}. {}",
    "Abweichende Druckversion für {} {}.": "Mismatched printing for {} {}.",
    "Ausgabe gehört zu „{}“. Kartennamen und Set prüfen.": "This printing belongs to “{}”. Check the name and set.",
    "Für diese Ausgabe fehlt die Bildreferenz.": "Missing image reference for this printing.",
    "Keine passende Ausgabe in {} gefunden.": "No matching printing in {}.",
    "Keine passende Druckversion gefunden. Name, Sprache und Set prüfen.": "No matching printing. Check the name, language and set.",
    "Mehrere Ausgaben im selben Set. Sammlernummer ergänzen oder Motiv auswählen.": "Multiple printings in this set. Enter a collector number or choose artwork.",
    "Platz {} lässt sich nicht verlustfrei als Text speichern. Bitte eine deutsche oder englische Ausgabe ohne eigene Datei wählen.": "Slot {} cannot be saved as plain text without losing information. Choose an English or German printing without custom files.",
    "Platz {} hat ein nicht unterstütztes Textformat.": "Unsupported text format in slot {}.",
    "Die Druckliste muss 1 bis {} Karten enthalten.": "The queue must contain 1 to {} cards.",
    "PhotoCraft wurde unerwartet beendet.": "PhotoCraft closed unexpectedly.",
    "Unbekanntes Symbol {}": "Unknown symbol {}",
    "Kartenname und Typzeile fehlen oder sind ungültig.": "Missing or invalid name and type line.",
    "Keine Referenz für das Sonderlayout vorhanden.": "Missing reference for this layout.",
    "Stärke und Widerstand bitte zusammen angeben.": "Specify both power and toughness.",
    "Stärke und Widerstand fehlen.": "Missing power and toughness.",
    "Ebene {} fehlt oder ist mehrdeutig. Bitte Vorlage prüfen.": "Missing or ambiguous layer {}. Check the template.",
    "Planeswalker-Fähigkeit zu lang. Originalansicht auswählen.": "Planeswalker ability too long. Select the original image.",
    "Text passt nicht vollständig in das Textfeld.": "Text does not fit in the rules box.",
    "Text überdeckt Stärke/Widerstand.": "Text overlaps power and toughness.",
    "Erwartet wird Proxyshop normal.psd mit 3264 × 4440 Pixeln und 1200 ppi.": "Expected a compatible normal.psd template, 3264 × 4440 px at 1200 ppi.",
    "Keine Textebene für {}": "No text layer for {}",
    "Mutationstext zu lang.": "Mutate text too long.",
    "Text zu lang für die Vorlage – {}": "Text too long for this template – {}",
    "Text läuft über – {}": "Text overflows – {}",
    "Schrift nach Druckvorlage · ": "Matched type to printing · ",
    "Stärke/Widerstand passt nicht in die Vorlage.": "Power and toughness do not fit the template.",
    "Wortlaut der Druckvorlage": "Matched the printed wording",
    "Zeilen nach Druckvorlage · {} Zeilen": "Matched line breaks · {} lines",
    "Flavortext nach Druckvorlage": "Matched printed flavor text",
    "Automatischer Zeilenumbruch": "Automatic line breaks",
    "Schriftkorrektur · ": "Type adjustment · ",
    "Feinschärfung · nur Illustration": "Sharpening · artwork only",
    "Kein sicherer Neusatz für diese Ausgabe.": "Unable to typeset this printing reliably.",
    "Kein sicherer Neusatz. „Standardrahmen als Ersatz“ aktivieren oder Ausgabe wechseln.": "Cannot typeset reliably. Allow a standard frame fallback or select a different printing.",
    "Passende Standardvorlage fehlt. Vorlagenordner prüfen.": "Missing standard template. Check the template folder.",
    "Sonderlayout ohne sicheres Bildfenster. Eigene Illustration abwählen.": "No reliable opening for this layout. Deselect custom artwork.",
    "Originalausgabe mit gerasterter Schrift …": "Original printing with raster text…",
    "Sonderrahmen · separates Motiv": "Special frame · separate artwork",
    "Sonderrahmen · Künstler und Copyright neu gesetzt": "Special frame · typeset artist and copyright",
    "Motiv · Full Art im Rahmen · Referenzauflösung": "Artwork · full art integrated into frame · reference resolution",
    "Originalrahmen mit bearbeitbaren Textebenen …": "Original frame with editable text…",
    "Auflösung oder Upscaler ungültig.": "Invalid resolution or upscaler.",
    "Datei fehlt – {}": "Missing file – {}",
    "Das Ausgabeziel muss eine PNG-Datei sein.": "Use a PNG output file.",
    "Ausgabe existiert bereits – {}": "Output already exists – {}",
    "Sonderrahmen · Standardrahmen mit gewählter Illustration": "Special frame · standard layout with selected artwork",
    "Set-Symbol und Illustration …": "Set symbol and illustration…",
    "Schriftkorrekturen benötigen eine passende PSD-Vorlage.": "Type adjustments require a compatible PSD template.",
    "Importwarnung – ": "Import warning – ",
    "Rahmen, Satz und Illustration · {} ppi …": "Frame, type and artwork · {} ppi…",
    "Speichere {} …": "Saving {}…",
    "Unerwartete Ausgabegröße oder Auflösung.": "Unexpected output dimensions or resolution.",
    "Leere Ausgabedatei.": "Empty output file.",
    "Schrift für {} prüfen – unerwartete Laufweite.": "Check the font for {}. Unexpected spacing.",
    "Schriftbreite für {} prüfen.": "Check glyph widths for {}.",
    "Schrift {}": "Typeface {}",
    "gedrehte Schrift": "rotated text",
    "fehlendes Schriftzeichen": "missing glyph",
    "Im PDF gerastert · ": "Rasterized in PDF · ",
    "Hybrid-PDF · {} Textebenen": "Hybrid PDF · {} text layers",
    "PDF · Schrift bereits gerastert": "PDF · already rasterized type",
    "PSD-Lesefehler": "Failed to read PSD",
    "PSD-Version nicht unterstützt.": "Unsupported PSD version.",
    "Keine PSD-Ebenen.": "No PSD layers.",
    "Ungültige PSD-Ebene.": "Invalid PSD layer.",
    "Ungültige Ebenengröße.": "Invalid layer size.",
    "Unbekannte PSD-Füllbytes.": "Unknown PSD padding.",
    "Unvollständige PSD-Datei.": "Incomplete PSD file.",
    "Bild zu groß": "Image too large",
    "Für diese Ausgabe wird eine eigene Illustration benötigt.": "This printing requires a custom illustration.",
    "Ein gemessenes RGB-Druckerprofil für das verwendete Papier wählen.": "Choose a measured RGB printer profile for your paper.",
    "Das RGB-Druckerprofil kann nicht gelesen werden.": "Could not read RGB printer profile.",
    "{} × {} px passen nicht zum Kartenformat 63 × 88 mm.": "{} × {} px do not fit the 63 × 88 mm card format.",
    "Für PDF-Import wird eine ungeschützte Einzelkarte benötigt.": "A single unprotected card is required for PDF import.",
    "PDF ist keine Einzelkarte im Verhältnis 63 × 88 mm.": "Expected one PDF card with a 63 × 88 mm aspect ratio.",
    "Einzelkarte bitte ohne Anmerkungen und isolierte Transparenz exportieren.": "Export the single card without annotations or isolated transparency.",
    "Zwischenraum muss zwischen 0 und 4 mm liegen.": "Gap must be between 0 and 4 mm.",
    "MDFC-Seiten passen nicht zusammen.": "Front and back do not match.",
    "Keine druckfähige Karte.": "No printable cards.",
    "A4-Prüfung fehlgeschlagen.": "A4 validation failed.",
    "Unbekannte Bildquelle": "Unknown image source",
    "Bildquelle pausiert": "Image source paused",
    "Bildquelle zu groß oder leer": "Image source too large or empty",
    "KI aus": "No AI",
    "Automatik": "Automatic",
    "Fertige Karten platzieren": "Place finished cards",
    "Karten neu rendern": "Re-render cards",
    "Immer alle neu rendern": "Re-render all cards",
    "Bildquelle": "Source",
    "Geplanter Satz": "Typesetting",
    "KI": "AI",
    "Karte und Edition": "Card and printing",
    "Nr.": "No.",
    "Qualität": "Quality",
    "Hoch": "High",
    "Klein": "Low",
    "Mittel": "Medium",
    "Prüfen": "Review",
    "Bogen": "Sheet",
    "Rückseite": "Back",
    "Vorderseite": "Front",
    "Platz": "Slot",
    "Schrift": "Type",
    "Schriftkorrektur": "Type adjustment",
    "Skalierung": "Upscaling",
    "Feinschärfung": "Sharpening",
    "Schriftmaße": "Type metrics",
    "Wortlaut": "Wording",
    "Umbruch": "Line breaks",
    "Rasterebenen": "Raster layers",
    "Sonderrahmen": "Special frame",
    "Datei": "File",
    "Verfahren": "Method",
    "Ausgabe": "Printing",
    "Direkt": "Direct",
    "Druckvorlage": "Printed reference",
    "Typzeile": "Type line",
    "Name, Typzeile": "Name, type line",
    "Fertige Karte": "Finished card",
    "Projekt exportiert": "Project exported",
    "Einzel-PDF": "Single PDF",
    "unveränderte Farben": "unchanged colours",
    "Original beibehalten": "Keep original",
    "Projekt oder PDF": "Project or PDF",
    "Auswahl aus Protokoll": "Selection from report",
    "Auswahl in der A4-Vorschau": "Choice in A4 preview",
    "Ausgabe aus dem Dateinamen": "Printing from filename",
    "Druckbild abgeglichen": "Scan matched",
    "Artwork zugeordnet": "Artwork matched",
    "Eindeutiger Druck": "Unique printing",
    "Kein eindeutiges Druckbild": "Ambiguous scan",
    "Druck nicht gefunden": "Printing not found",
    "Druck gewählt": "Chosen printing",
    "nach Name": "By name",
    "Edition übernommen": "Printing applied",
    "Edition prüfen": "Check printing",
    "Einzelkarte": "Single card",
    "Ausgabe wählen": "Choose printing",
    "Ausgabe prüfen": "Check printing",
    "Nur Namenssuche": "Name lookup only",
    "Themenkarte": "Theme card",
    "Spielsteine zuerst": "Tokens first",
    "Rahmen prüfen": "Check frame",
    "Vorschlag nach Vorlage und Datum": "Sorted by layout and date",
    "Rahmenausschnitt": "Frame crop",
    "Ausschnitt": "Crop",
    "Eigene Datei": "Local file",
    "Rahmen + Motiv": "Frame with artwork",
    "Teil": "Partial",
    "Teilbild": "Partial image",
    "Motiv": "Artwork",
    "Lokal": "Local",
    "Suche unvollständig": "Incomplete search",
    "kein sicherer Treffer": "No verified match",
    "keine eindeutige Kennung": "No unique identifier",
    "Abgebrochen": "Cancelled",
    "Edition wählen": "Choose printing",
    "Bestand": "Existing",
    "Standardrahmen": "Standard frame",
    "Text + Fußzeile": "Text and footer",
    "Rasterdetails": "Raster details",
    "Überprüfen": "Review",
    "Automatisch": "Automatic",
    "Textliste": "Text list",
    "Motive": "Artwork",
    "ja": "yes",
    "nein": "no",
    "Zu viele Anfragen. Bitte später erneut versuchen.": "Too many requests. Try again later.",
    "Deck privat, nicht gefunden oder Zugriff abgelehnt. Freigabe prüfen.": "Deck is private, missing or access was denied. Check sharing settings.",
    "Deck momentan nicht erreichbar.": "Deck temporarily unavailable.",
    "Alternativ die Deckliste mit Set und Sammlernummer als Text importieren.": "Alternatively, import a text list with sets and collector numbers.",
    "Datei wählen": "Choose a file",
    "Keine Vorschau dieser Ausgabe": "No preview for this printing",
    "Name eingeben oder eine Illustration auswählen.": "Enter a name or choose artwork.",
    "Deckliste, einzelne Karte oder Ordner hinzufügen.": "Add a decklist, single card or folder.",
    "Druck geladen": "Printing loaded",
    "Druckliste": "Print queue",
    "Bildqualität": "Image quality",
    "Deckliste": "Decklist",
    "Karten": "Cards",
    "Karte": "Card",
    "Gerastert": "Rasterized",
    "Kartenname": "Card name",
    "Abstand": "Gap",
    "Auswahl prüfen": "Check the selection",
    "Fertig": "Done",
    "Text nicht lesbar": "Illegible text",
    "Vorschau": "Preview",
    "Eingabe": "Input",
    "Bild": "Image",
    "Übernehmen": "Apply",
    "Exportieren": "Export",
    "Farbprofil": "Colour profile",
    "Kein Bild": "No image",
    "Rahmen": "Frame",
    "Leeren": "Clear",
    "Raster": "Raster",
    "Platzierung": "Placement",
    "Bilder": "Images",
    "Hinweise": "Notes",
    "Illustration fehlt": "Illustration missing",
    "Keine Karte": "No card",
    "Titel": "Title",
    "Kartenordner": "Card folder",
}

# Engine keys stay stable for old queues. Match only known messages and their
# arguments, never run a word-by-word translator over card names or file paths.
_DYNAMIC = [
    (re.compile("(.+?)".join(re.escape(a) for a in key.split("{}"))), value)
    for key, value in TEXT.items()
    if "{}" in key
]
_PREFIX = [(key, val) for key, val in TEXT.items() if key.endswith(" ")]


def _fill(template, values):
    pieces = template.split("{}")
    return pieces[0] + "".join(arg + tail for arg, tail in zip(values, pieces[1:]))


def translate(value, depth=0):
    if not isinstance(value, str) or not value or depth > 3:
        return value
    if value in TEXT:
        return TEXT[value]
    if value.endswith(" schreiben …"):
        return "Writing " + value.removesuffix(" schreiben …") + "…"
    if value.startswith("PhotoCraft öffnet "):
        return "PhotoCraft is opening " + value.removeprefix("PhotoCraft öffnet ")
    if value.startswith("Gleiches Artwork in "):
        return value.replace("Gleiches Artwork in ", "Same art in ").replace(
            " Drucken · Auswahl prüfen", " printings · review the selection"
        )
    for marker in (
        "Zu viele Anfragen.",
        "Deck privat,",
        "Deck momentan",
        "Alternativ die Deckliste",
    ):
        if marker in value:
            for source, english in TEXT.items():
                if source.startswith(marker):
                    value = value.replace(source, english)
    for pattern, output in _DYNAMIC:
        if found := pattern.fullmatch(value):
            parts = found.groups()
            if output.startswith("Line ") or output.endswith("search by name."):
                parts = tuple(translate(part, depth + 1) for part in parts)
            return _fill(output, parts)
    if " · " in value:
        return " · ".join(translate(x, depth + 1) for x in value.split(" · "))
    for start, result in _PREFIX:
        if value.startswith(start):
            return result + value[len(start) :]
    if re.match(r"^Bogen \d+", value):
        return "Sheet " + value[6:]
    if re.match(r"^Platz \d+", value):
        return "Slot " + value[6:]
    if value.startswith("Teilmotiv "):
        return "Partial crop " + value[10:]
    if re.fullmatch(r"\d+ (Ausgaben|Drucke)", value):
        return value.split()[0] + " printings"
    return value


def report_key(key):
    if key.endswith(" Rückseite"):
        return translate(key.removesuffix(" Rückseite")) + " (back)"
    return translate(key)


def read_record(line):
    """Read both English and legacy reports. Paths are matched against the active folder."""
    pairs = (s.split(" = ", 1) for s in line.split("   |   ") if " = " in s)
    if line.startswith("Datei = "):
        return dict(pairs)
    if line.startswith("File = "):
        fields = {
            report_key(k): k
            for k in ("Datei", "Ausgabe", "Direkt", "Verfahren", "Prüfen", "Platz")
        }
        values = {
            translate(k): k for k in ("ja", "Fertige Karte", "Original beibehalten")
        }
        return {
            fields[k]: (values.get(v, v) if k in ("Direct", "Method") else v)
            for k, v in pairs
            if k in fields
        }
    return {}
