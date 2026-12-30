# ProxyCraft 1.1 · Anleitung

[Startseite](../README.md) · [English guide](guide.md) · [Entwicklung und Kommandozeile](development.md)

## Den ersten Bogen drucken

1. Lade die [Windows-Version für x64](https://github.com/RadicalRoc/ProxyCraft/releases/latest) herunter und entpacke den gesamten ZIP-Ordner. Lass `_internal` neben `ProxyCraft.exe` liegen. Starte die EXE.
2. Über die Weltkugel **EN** oder **DE** oben rechts wechselst du die Sprache. Die Kartensprache wählst du bei der Ausgabe separat. **Hilfe → Updates und Verknüpfung** legt eine Desktop-Verknüpfung an.
3. **Beispielbogen laden** öffnet drei Testkarten für Maßstab, Farbe und Schrift. Das geht offline und ohne zusätzliche Programme. Ziehe eine Karte auf ein freies Feld. Wähle **Druck-PDF erstellen** und anschließend **PDF öffnen**.
4. Drucke A4 hochkant mit **100 % / Tatsächliche Größe**. Schalte „An Seite anpassen“ aus. Die Messstrecke auf der ersten Karte sollte genau 50 mm lang sein.

Das Hauptfenster startet mit einem leeren Bogen. Über **Dateien**, **Ordner** oder per Drag-and-drop kannst du bereits fertige Karten platzieren. Öffne dafür zuerst **Neusatz** und wähle **Fertige Karten platzieren**. PNG, JPEG, TIFF, WebP, BMP und Einzelkarten-PDFs im Verhältnis 63 × 88 mm funktionieren ohne Neusatz. Eine fertige PDF behält ihre Farben und Texte bei. Ein A4-Bogen mit mehreren Karten ist keine Einzelkarte.

## Auf dem Druckbogen arbeiten

- **Druckliste** links zeigt anfangs deine zuletzt geöffneten Projekte. Mit `Strg+F` suchst du später nach Karten, Sets oder Sammlernummern. Hinter den drei Punkten findest du Unterordner, Protokolle und den Listenexport. Die kleinen Vorschaubilder stammen aus bereits geladenen Karten oder dem lokalen Speicher. Beim Scrollen lädt die Liste keine neuen Bilder aus dem Netz.
- **Vorschau** in der Mitte zeigt auch bei einer einzelnen Karte die Schnittmarken. Über die Symbole neben dem Projektnamen blendest du die Seitenleisten ein oder aus. Mit dem Mausrad oder `Bild auf` und `Bild ab` blätterst du durch die Bögen. Eine einzeln ausgewählte Karte folgt dem sichtbaren Bogen. Eine Mehrfachauswahl bleibt erhalten. Bei Wendekarten öffnen **Vergleich**, **Motiv** und **Schrift** auf dem Rückseitenbogen die Rückseite der ausgewählten Karte.
- **Einstellungen** rechts enthält **Drucklayout**, **Neusatz**, **Farbe & Qualität** und **Ausgabe**. Klicke auf eine Überschrift, um den Bereich zu öffnen oder zu schließen. Bei geringer Fensterhöhe ist **Neusatz** zunächst eingeklappt. Mit dem Mausrad erreichst du weitere Optionen.
- **Zoom** funktioniert mit `Strg` und dem Mausrad von 75 % bis 300 %. Halte das Mausrad gedrückt, um den Ausschnitt zu verschieben. Ein Klick auf die Prozentzahl oder `Strg+0` passt den Bogen wieder ein. Druckgröße und Positionen im PDF bleiben unverändert.
- Mit **F10** öffnest du das Menü. Navigiere mit den Pfeiltasten und bestätige mit `Enter`. `Esc` schließt das Menü. Der Stift oben rechts öffnet den Einzelkarten-Editor. Für einen Druck mit Schnittmarken genügt **+ Karte** direkt in der Druckliste.

Überschriften verwenden Beleren Proxy. Für Fließtext nutzt ProxyCraft lokal verfügbares Plantin MT Pro, sonst ebenfalls Beleren Proxy. Das gilt auch für die eingebauten Testdrucke. Windows steuert die Titelleisten und die Dateiauswahl.

## Neusatz einrichten

Für Karten aus Decklisten oder der Namenssuche öffne **Hilfe → Neusatz einrichten**.

- Installiere [PhotoCraft mit CLI](https://photocraft.im/download). Getestet wurde Version 0.24.6. Falls nötig, wähle `photocraft-cli.exe` aus. Die Umgebungsvariable `PHOTOCRAFT_CLI` hat Vorrang.
- Wähle den Ordner mit deinen passenden [Proxyshop](https://github.com/Investigamer/Proxyshop)-Vorlagen. Für den Einstieg brauchst du `normal.psd`, für Wendekarten und Sonderrahmen weitere Vorlagen mit passenden Ebenennamen. Die Standardvorlagen messen 3264 × 4440 Pixel bei 1200 ppi.
- Installiere die für deine Vorlagen benötigten Schriften auch für PhotoCraft. Über **Prüfen** siehst du, welche Dateien fehlen. Bei Bedarf kannst du den Schriftenordner angeben. Häufig gebraucht werden Beleren, Plantin MT Pro und Proxyglyph.
- Optional kannst du den `resources`-Ordner von Upscayl angeben. Im Automatikmodus kann PhotoCraft selbst skalieren.
- Speichere die Einstellungen. Probiere zunächst eine einzelne Karte mit **Vorschau**. Bei **Immer alle neu rendern** hält ProxyCraft an, falls die Ausgabe oder der Rahmen unklar ist. Für geeignete Karten kannst du ausdrücklich einen Standardrahmen als Ersatz erlauben. Die Illustration gehört weiterhin zur gewählten Ausgabe.

Der [Einzelkarten-Editor](single-card.png) zeigt beim Start die erfundene Beispielkarte Cloud Navigator. Die Vorschau funktioniert offline. Für den Export brauchst du die lokale Rendering-Einrichtung.

Das Windows-Paket enthält die Oberflächenschrift Beleren Proxy. Für PhotoCraft, die PSD-Vorlagen und die übrigen Kartenschriften brauchst du eigene lokale Dateien. Die höhere Ausgabeauflösung allein kann fehlende Details in der Bildquelle nicht wiederherstellen.

## Druckliste zusammenstellen

**Deckliste** (`Strg+O`) liest öffentliche [Archidekt](https://archidekt.com/)- und [Moxfield](https://moxfield.com/)-Links, eingefügten Text und Textdateien. Bei privaten Decks oder gesperrtem Zugriff nimm einen Textexport mit Setcode und Sammlernummer. Die App benötigt keine Anmeldedaten.

```text
Deck
2 Sol Ring (CMM) 410
1x Lightning Bolt
1 [MH3:244] Fell the Profane
1 Arcane Signet (FRC) 20 [en]

Sideboard
1 Island
```

1. **Karten suchen** liest Hauptdeck und Commander. Wähle bei Bedarf weitere Bereiche aus. Für drei bestimmte Karten kannst du erst alle abwählen und dann die gewünschten Zeilen markieren. Prüfe auch die Mengen.
2. Druck-ID oder Set und Sammlernummer bestimmen die Ausgabe. Bei reinen Kartennamen erhältst du einen Vorschlag. Prüfe offene Einträge und wähle bei Bedarf die Ausgabe selbst. `[de]` und `[en]` legen die Kartensprache fest.
3. **+ Karte** (`Strg+N`) oder ein Klick auf einen freien Platz öffnet die Galerie. Eine bestehende Karte kannst du durch Anklicken ändern. **Projekt → Passende Spielsteine suchen** schlägt verknüpfte Spielsteine zur Auswahl vor.
4. Ziehe Karten an ihre Position. Ein belegter Zielplatz tauscht die Karten. Über **Bearbeiten → Auf Bogen und Platz verschieben** wählst du den Vorderseitenbogen und einen Platz im 3×3-Raster. Vor **Platzieren** siehst du, ob zwei Karten tauschen. Einseitige und beidseitige Bögen werden getrennt gezählt. Mit `Strg+Z` machst du den Schritt rückgängig. **Bögen automatisch anordnen** gibt reservierte Plätze frei. `Strg+Z` und `Strg+Y` machen Änderungen rückgängig oder wiederholen sie.

## Nur Änderungen nachdrucken

- Speichere mit `Strg+S` ein `.proxycraft`-Projekt. Enthalten sind die gewählten Ausgaben, mitgebrachte Dateien, eigene Motive, Ausschnitte, Textänderungen, Platzierung, Druckeinstellungen, offene Aufträge und der Druckverlauf. Für einen erneuten Neusatz können Vorlagen, Schriften, Online-Referenzen und PhotoCraft weiterhin erforderlich sein. Unter den drei Punkten neben **Druckliste** schreibt **Liste sichern** die Druckliste als Text.
- Bestätige erst nach dem tatsächlichen Ausdruck unter **Druck → Letzten Auftrag als gedruckt bestätigen**, was du gedruckt hast. Alternativ markierst du einzelne Exemplare oder das ganze Projekt. Speichere danach erneut. Ein PDF-Export zählt nicht als physischer Druck.
- **Deck aktualisieren** (`Strg+R`) lädt den gemerkten Link oder nimmt eine neue Liste entgegen. Prüfe die Änderungen vor der Übernahme. Gleiche Ausgaben behalten ihre Bearbeitungen. Mehrere Exemplare werden einzeln gezählt.
- **Änderungen** vergleicht mit den bestätigten Drucken oder, falls noch keine vorliegen, mit dem PDF-Verlauf. Im Menü **Druck** kannst du beide Vergleiche getrennt öffnen. Drucke nur die neuen und geänderten Karten nach. Entfernte Karten brauchen keinen Platz. Bei einer reinen Änderung der Druckereinstellungen wählst du die gewünschten Nachdrucke selbst aus.
- **Projekt → Zuletzt geöffnet** zeigt gespeicherte Projekte. **Letzte Sitzung wiederherstellen** lädt die separate automatische Sicherung. Speichere vor dem Weitergeben ausdrücklich unter einem eigenen Namen. Ein Projekt kann private Texte, Bilder und Decklinks enthalten. Mit **Decklink vergessen** entfernst du den gespeicherten Link.

## Schriften, Motive und Rückseiten

**Vergleich** (`F6`) zeigt Referenz und Neusatz nebeneinander oder mit Schieberegler. Beide Seiten lassen sich gemeinsam bis auf 800 % vergrößern. Wenn vorhanden, verwendet die Ansicht den letzten Export. Sonst berechnet sie eine Vorschau. **Text** springt zum Textfeld. **Markieren** zeigt auffällige Bereiche.

**Gestaltung → Schrift aller Karten prüfen** sucht nach abweichenden Umbrüchen und Schriftgrößen sowie möglichem Beschnitt. Bei textlosen Karten und ungewöhnlichen Rahmen ist oft eine Sichtprüfung nötig. **Schrift** bearbeitet die gewählte Seite. Auf unterstützten Rahmen kannst du Größe, Zeilenabstand und Versatz einstellen und **Vorschau aktualisieren**. Null bei Größe oder Abstand aktiviert die Automatik.

**Motiv** (`F7`) zeigt die verfügbaren Quellen und die Größe des Ausschnitts vor dem Hochskalieren. Ziehe ein eigenes Motiv hinein, stelle den Ausschnitt ein und wähle **Motiv übernehmen**. Du kannst bevorzugte Illustrationen für die jeweilige Ausgabe speichern und sperren. **Schwache Motive neu suchen** prüft gezielt Teilmotive und Bilder unter deiner Qualitätsgrenze. Ein besserer Treffer wird zur Auswahl angeboten.

Unter **Gestaltung** kannst du den **Deckstil** ändern, bei geeigneten Karten moderne Rahmen verwenden, Flavortext ausblenden und Standardländer vereinheitlichen. Eigene Rückseiten gelten für eine Auswahl oder das Deck. Eine spielbare Kartenrückseite hat Vorrang.

## Export und Drucker

| Profil | Auflösung | Einsatz |
| --- | ---: | --- |
| Vorschau | 450 ppi | Schnelle Kontrolle ohne externes Hochskalieren |
| Druck | 1200 ppi | Kompakte Bilddaten, mit eigenständigen Textebenen bei unterstützten Karten |
| Maximum | 2400 ppi | Verlustfreie Bildkompression im Bogen und nach Möglichkeit geschichtete PhotoCraft-Projekte |

**Druck-PDF erstellen** exportiert alle Karten. **Auswahl drucken** (`Strg+P`) exportiert die markierten Exemplare. Explizit gesetzte Plätze bleiben reserviert, die übrigen werden aufgefüllt. Leere Seiten entfallen. Schnittmarken gibt es auch für einzelne Karten. Bei unterbrochenen Aufträgen hilft **Druck → Auftrag fortsetzen**. Wenn der Render-Cache aktiv ist, können unveränderte Ergebnisse wiederverwendet werden.

Wendekarten erhalten eine eigene PDF. Ungerade Seiten sind Vorderseiten, gerade Seiten die passenden Rückseiten. Drucke im Hochformat bei 100 % und wende **über die lange Kante**. Oben bleibt oben. Die Spalten werden für die Rückseite vertauscht. Der Abstand beträgt 4 mm, die Reserve hinten 2 mm. Schneide nach den Marken auf der Vorderseite.

### Kalibrieren

1. Klicke auf das Druckersymbol neben **Einstellungen** und wähle Vinyl, Fotopapier oder Normalpapier. Erzeuge den zweiseitigen Testbogen und drucke ihn mit den geplanten Einstellungen.
2. Miss beide 100-mm-Strecken, trage die Messwerte ein und wähle pro Messung einmal **Berechnen**. Breite und Höhe lassen sich getrennt von 98 bis 102 % anpassen.
3. Betrachte den Bogen von hinten gegen das Licht. Bewege die Ringe zu den Kreuzen. Positives X verschiebt nach rechts, positives Y nach unten. Möglich sind je ±3 mm.
4. Prüfe Helligkeit, Kontrast und Sättigung mit den Farbfeldern. Ein Drucker-ICC-Profil erfordert vollständigen Neusatz und deaktivierte Vinylkorrektur. Vermeide doppelte Farbkorrektur.
5. **Nur im Projekt** übernimmt die Werte für diesen Auftrag. **Speichern und anwenden** sichert ein wiederverwendbares Profil. Auf Wunsch kannst du es als Standard setzen. Drucke vor dem ganzen Deck einen zweiten Testbogen.

## Lokale Daten und Updates

Die Einstellungen bleiben zur Kompatibilität in `%LOCALAPPDATA%\ProxyshopPhotoCraft`. Eigene Motive im Unterordner `Artworks` können etwa `znr-264.png` oder `znr-264-back.png` heißen. Das Auftragsprotokoll kann lokale Dateipfade enthalten.

Decklinks, Kartendaten und Bildsuche fragen die jeweiligen Onlinedienste ab. Lokale Bilddateien werden nicht hochgeladen. Die zusätzliche Artwork-Suche ist separat schaltbar. Die [Quellenliste](guide.md#data-and-artwork) nennt die Dienste.

Über **Hilfe → Updates und Verknüpfung** kannst du die [GitHub-Veröffentlichungen](https://github.com/RadicalRoc/ProxyCraft/releases) prüfen. Die tägliche Prüfung beim Start ist optional. Vor der Installation ist deine Bestätigung erforderlich. Nach Prüfung von Dateigröße und SHA-256-Prüfsumme landet die neue Version in einem eigenen Ordner unter `%LOCALAPPDATA%\Programs\ProxyCraft`. Vorhandene Versionen bleiben erhalten.
