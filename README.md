# ProxyCraft 0.7.0 · Proxyshop für PhotoCraft

## Druckbögen als Startfenster

**Druckbögen** ist der Hauptarbeitsbereich. Eine Druckliste kann aus Decklisten, einzelnen Karten und lokalen Dateien bestehen. Der Bogen startet leer, damit keine früheren Exporte versehentlich mitgedruckt werden. Über **Ordner …** oder beim Start mit `--source` lässt sich ein Kartenordner laden. **Leeren** entfernt nur die Einträge aus der Liste. Die Quelldateien bleiben erhalten.

1. Über **Deckliste …** (`Strg+O`) einen öffentlich abrufbaren [Archidekt](https://archidekt.com/)- oder [Moxfield](https://moxfield.com/)-Link einfügen, Text einfügen oder **Textdatei öffnen …** wählen. Bei privaten Decks oder gesperrtem Zugriff den Text aus dem Deckeditor exportieren, möglichst mit Setcode und Sammlernummer. Die App benötigt keine Anmeldedaten.
2. **Karten suchen** liest Hauptdeck und Commander ein. Sideboard und Spielsteine sind optional. Mit **Keine** und anschließendem Klick auf einzelne Zeilen lassen sich nur bestimmte Karten übernehmen. Die Anzahl je Zeile bleibt erhalten. Bei einer bestehenden Liste ist **Anhängen** vorausgewählt. Zum Ersetzen das Häkchen entfernen.
3. Mit **+ Karte** (`Strg+N`) oder einem Klick auf den nächsten freien Platz eine Karte suchen, Sprache und Anzahl einstellen und das gewünschte Motiv anklicken. Hier lässt sich auch eine einzelne Zeile wie `2 Sol Ring (CMM) 410` einfügen. **+ Dateien** ergänzt lokale Karten. **+1 Kopie** (`Strg+D`) und **Entfernen** (`Entf`) wirken auf die markierten Listenzeilen. Ein Klick auf eine Karte im Bogen öffnet die Galerie für genau diesen Platz.
4. Bei **offen** die noch fehlenden Ausgaben prüfen. **Druck-PDF erstellen** setzt die Karten mit der gewählten Auflösung neu. Auch ein Bogen mit nur einer oder drei Karten erhält Schnittmarken an den belegten Reihen und Spalten. Leere Plätze bleiben frei. Im Druckdialog **A4** und **100 % / tatsächliche Größe** wählen.
5. **Liste sichern …** (`Strg+S`) speichert die Reihenfolge mit Set, Sammlernummer und Sprache für den nächsten Import. Das Textformat unterstützt aufgelöste englische und deutsche Ausgaben. Es speichert keine eigenen Dateien, geänderten Texte oder separat gewählten Rückseiten. Die App weist auf solche Plätze hin.

### Ausgaben und Motive

Bei Decklinks liest die App die Druck-ID oder die Kombination aus Set und Sammlernummer. Sie prüft die Angaben gegen die Kartendaten und behält die gewählte Illustration bei. Bei Widersprüchen bleibt der Platz zur Prüfung offen. Bei reinen Kartennamen ist die Ausgabe ein Vorschlag. Die Galerie erlaubt jederzeit eine andere Wahl. Eine persönliche Bilddatei im lokalen Artwork-Ordner hat weiterhin Vorrang.

Für Karten mit Sonderrahmen bietet der Import bei geeigneten Motiven eine zusätzliche Option. **Standardrahmen als Ersatz** ist anfangs ausgeschaltet. Beim vollständigen Neusatz prüft die App die Vorlagen vor dem Rendern. Lässt sich ein Rahmen nicht sicher nachbilden, kannst du den Standardrahmen für passende Karten aktivieren oder eine andere Ausgabe wählen. Die Illustration bleibt an die gewählte Ausgabe gebunden. Der Bildausschnitt und der Rahmen können abweichen. **Bildqualität** zeigt die vorgesehene Vorlage.

### Textlisten

Pro Zeile eine Karte angeben. Ohne Zahl gilt eine Kopie. Die Sprache **en** oder **de** im Dialog gilt für Textzeilen ohne Sprachangabe. Beispiele für die Eingabe

```text
Deck
2 Sol Ring (CMM) 410
1x Lightning Bolt
1 [MH3:244] Fell the Profane
1 Arcane Signet (FRC) 20 [en]

Sideboard
1 Island
```

Die App liest UTF-8, UTF-16 mit Byte Order Mark und Windows-1252. Pro Import sind bis zu 1.000 Karten möglich. Öffentliche Links werden direkt beim jeweiligen Deckdienst abgerufen. Die Auflösung der Druckversionen kann einzelne Namen oder Kennungen an Scryfall senden. Ausgewählte Kartendaten liegen lokal unter `%LOCALAPPDATA%\ProxyshopPhotoCraft\Drucklisten`. Die App speichert dort weder den Decklink noch Kontodaten.

## Schrift und Wendekarten in 0.7.0

Das Programm prüft Namen, Typzeile, Regel- und Flavortext auf beiden Seiten einer modalen Wendekarte getrennt. Es misst auch helle Überschriften auf dunklem Grund. Hinweise zur Gegenseite zählen nicht als Zeilen im Regeltext. Im Protokoll stehen die Werte für Vorder- und Rückseite getrennt.

Bei englischen Originalausgaben kann die App die frühere Formulierung der Druckvorlage verwenden. Das betrifft zum Beispiel die Rückseite **Fell Mire** aus MH3. Für weitere Ausgaben kann unter `mtgjson` ein lokaler Ordner mit [MTGJSON-Setdateien](https://mtgjson.com/) wie `MH3.json` angegeben werden. Die App prüft Druck-ID, Seite, Sammlernummer und inhaltliche Übereinstimmung. Sie übernimmt eine alternative Formulierung erst nach Abgleich der Zeilen mit dem Referenzbild und der Textbox. Eigene Textänderungen bleiben erhalten.

## Bildsuche und Druckqualität

Unter **Druckbögen → Bildqualität** prüft ProxyCraft beide Seiten einer Wendekarte einzeln. **Zusätzliche Bildquellen prüfen** schaltet die Onlinesuche ein oder aus. Im Einzelkartenfenster heißt derselbe Schalter **Bildsuche**. Die Auswahl der Edition, Sprache und Kartenseite bleibt erhalten.

1. Als Referenz dient das Motiv der gewählten Druckversion. Bei gleichem Ausschnitt bevorzugt ProxyCraft die PNG-Datei von [Scryfall](https://scryfall.com/) gegenüber dem komprimierten JPEG. Bei Sonderrahmen kann das Bild direkt aus der Kartenansicht stammen.
2. Die Suche vergleicht größere Illustrationen von [MTGPics](https://www.mtgpics.com/), [Art of MTG](https://www.artofmtg.com/), [Original Magic Art](https://www.originalmagicart.store/) und ausgewählten Künstlerportfolios wie [Raoul Vitale](https://www.raoulvitaleart.com/commercialetc/). Die App prüft die Künstlerangabe, Bildmerkmale, Farben und den Bildausschnitt. Bei unsicherer Übereinstimmung bleibt die Referenz erhalten.
3. **Teil** bedeutet, dass die größere Illustration nur einen Teil des gedruckten Motivs abdeckt. Die Prozentzahl gibt den Flächenanteil an. Die App übernimmt die fehlenden Ränder aus der Referenz derselben Kartenseite. Die Pixelmaße beschreiben das zusammengesetzte Bild.
4. **Hoch** ab 600 ppi und **Mittel** ab 400 ppi sind Schätzungen für das Standardbildfenster vor der KI-Skalierung. Der Wechsel von JPEG zu PNG allein erhöht die Auflösung nicht. Der Wert von 2400 ppi im Druckdialog betrifft die fertig gesetzte Karte. Das Auftragsprotokoll führt **Bildquelle** und **Skalierung** getrennt auf.

**Lokale Motive …** öffnet den Ordner `%LOCALAPPDATA%\ProxyshopPhotoCraft\Artworks`. Dateien nach Setcode und Sammlernummer benennen, etwa `znr-264.png` für die Vorderseite und `znr-264-back.png` für die Rückseite. Die lokale Suche unterstützt PNG, JPEG, WebP und TIFF. Eine ausdrücklich gewählte eigene Illustration hat Vorrang.

Die Bildsuche lädt keine lokalen Bilder oder Decklisten hoch. Sie ruft öffentliche Kartenkennungen und für die Galerien zuvor bei Scryfall geprüfte Kartentitel ab. Erfolgreiche Treffer speichert sie lokal. Nach einer vollständigen Suche ohne Treffer prüft die App dieselbe Ausgabe nach 24 Stunden erneut. Bei einem Verbindungsfehler bleibt die Suche wiederholbar. `--no-art-search` und der ältere Schalter `--no-mtgpics` deaktivieren die zusätzlichen Onlinequellen. Die Basisdaten und Referenzbilder können weiterhin Scryfall benötigen.

## Titel und Sonderrahmen

Bei Doctor Doom, King of Latveria (PMEI 2026-26) verdeckt die Kapuze auch im Einzelkarten- und A4-PDF die entsprechenden Buchstaben. Der Name bleibt als vollständiger Text auswählbar.

## Immer alle neu rendern

Bei jedem Start sind **2400 ppi** und im Fenster **Druckbögen** unter **Rendering** der Modus **Immer alle neu rendern** vorausgewählt. Für andere Aufträge lassen sich beide Einstellungen ändern. Die Kommandozeile unterstützt auch `--no-render-all` für die bisherige Automatik und `--dpi` für die Auflösung.

- Die Galerie zeigt weiterhin Vorschaubilder. Beim Neusatz wird kein fertiges Kartenbild als Ersatz eingefügt. Kann der Rahmen nicht sicher rekonstruiert werden, erscheint im Protokoll ein Hinweis. Dann eine andere Ausgabe wählen.
- Bei passenden Token-, Verzauberungs- und Klassenrahmen werden die Textzeilen am Druckbild gemessen und als Textebenen gesetzt. Das Motiv wird separat eingesetzt. Rahmen, Symbole, Trennlinien und Fußzeile können aus der gewählten Edition als Bildbestandteile erhalten bleiben. Das gilt auch für Sonderausgaben wie Perplex (RAV 217). Bei randlosen Karten kann das Motiv mit dem Rahmen verbunden bleiben.

- Bereits gewählte Editionen bleiben erhalten. Auch frühere Direktplatzierungen werden neu gerendert. Einträge ohne Edition aus einem alten Protokoll durchlaufen die Erkennung erneut.
- Bei mehrfach verwendeten Illustrationen vergleicht die App das Druckbild einschließlich Rahmen, Set-Symbol und Sammlernummer. Bei großen Serien ist der Vergleich begrenzt. Über **offen** lässt sich die nächste unklare Edition auswählen.
- Die App prüft alle Plätze vor dem Rendern. Ohne eindeutige Ausgabe ist eine Auswahl nötig, auch für einzelne PDFs und Projekte ohne Editionskennung. Für eine unveränderte Übernahme bearbeiteter Projekte ist der Modus **Fertige Karten platzieren** vorgesehen.
- Scheitert eine Karte beim Rendern, bleiben die erfolgreichen Einzeldateien und das Protokoll erhalten. Es entsteht keine unvollständige Druck-PDF.

## Kartenschriften in 0.5.4

Moderne Karten verwenden Beleren Proxy Bold für Name, Typzeile und Stärke/Widerstand. Regeltext steht in Plantin MT Pro Regular, Flavortext und Erinnerungstext in Plantin MT Pro Italic. Die Fußzeile verwendet Beleren Small Caps für Künstlernamen und Gotham Medium für Sammlernummer, Set und Sprache. Für einzelne fehlende Zeichen im Künstlernamen kann die PDF eine Ersatzschrift einsetzen. Manasymbole einschließlich der MDFC-Hinweise verwenden Proxyglyph und bleiben mit ihren Effekten im Bild.

Die Retro-Vorlage normal-classic behält ihre eigenen Schriften. Der Name steht in Magic:the Gathering, die Typzeile und der Künstlername in Plantin MT Pro, Stärke/Widerstand in Plantin MT Pro Bold. Die Mitte der Fußzeile zeigt wieder den Künstler und darunter Sammlernummer und Set in Gotham Medium. Diese Angaben folgen dem Proxyshop-Layout und können von der gedruckten Edition abweichen. Fertige Bilddateien und rein gerasterte Sonderlayouts behalten ihre vorhandene Schrift.

## Spielsteine in 0.5.3

In der Einzelkarte und in der A4-Galerie findet „Treasure“ die Spielsteine und die gleichnamige Jumpstart-Themenkarte. „Treasure Token“, „Token: Treasure“ oder „Schatz-Spielstein“ zeigen nur Spielsteine. In der Galerie reicht dazu ein Klick auf **Nur Tokens**. Bei Namen wie „Shapeshifter“ bleiben reguläre Karten ebenfalls verfügbar. Fehlen deutsche Spielsteine, versucht die Suche englische Ausgaben. Die Ausgabe zeigt das Sprachkürzel.

Bei bekannten Token-Namen im Dateinamen vergleicht die Automatik das Bild lokal mit bis zu acht aktuellen Token-Vorschauen, einer Themenkarte und bis zu vier weiteren Drucken desselben Motivs. Weitere Ausgaben bleiben in der Galerie wählbar. Fertige Karten behalten in der Automatik ihre Originalauflösung. Bei doppelseitigen Tokens wird nur die gesuchte Seite übernommen. Die Token-Schrift bleibt Teil des Bildes.

## Schnittmarken in 0.5.2

Zwischen benachbarten Karten zeigen kurze weiße Striche die Schnittkanten. Bei 0 mm Abstand entsteht an den inneren Kreuzungen ein gemeinsames Schnittkreuz. Mit Zwischenraum werden beide Schnittkanten separat markiert. Jeder Strich ist 1,15 mm lang und 0,10 mm breit, bei nur 0,1 mm Abstand 0,06 mm breit. Die grauen Außenmarken bleiben erhalten. Die weißen Marken erscheinen in der Vorschau und als Vektoren in der Druck-PDF. MDFC-Rückseiten bleiben frei von Marken.

Diese Version von [Proxyshop](https://github.com/Investigamer/Proxyshop) nutzt PhotoCraft über dessen lokale CLI. Die ursprüngliche Photoshop-Anwendung bleibt über `main.py` verfügbar.

## Schriftbild in 0.5.1

Bei modernen Standard- und Universes-Beyond-Karten gleicht die App Namen und Typzeile mit den Buchstabenkonturen auf dem Bild der gewählten Edition ab. Bei hinreichender Übereinstimmung korrigiert sie Breite, Höhe und Position der bearbeitbaren Schrift. Bei unsicherem Treffer bleibt die Vorlage maßgeblich. Das Protokoll nennt die angepassten Überschriften unter **Schriftmaße**.

Der Regelsatz berücksichtigt kursive Fähigkeitswörter und Erinnerungstext auch um eingebettete Manasymbole herum. Bei passenden Zeilen wird die Schriftbreite um höchstens drei Prozent nachjustiert. Unbearbeitete englische Standard- und Universes-Beyond-Texte erhalten typografische Anführungszeichen und Apostrophe. Die App verwendet weiterhin die mitgelieferten Schriften Beleren Proxy und Plantin MT Pro. Abweichungen zur gedruckten Edition bleiben möglich. Für bereits exportierte Bilder die gewünschte Edition laden und **Karten neu rendern** wählen.

## ProxyCraft 0.5.0 · Druckbögen und Wendekarten

Die Desktop-App öffnet die A4-Ansicht. Links stehen Druckliste, Suche und Editionen. In der Mitte zeigt jeder Bogen die Motive vor dem Rendern. Rechts stehen Drucklayout, Auflösung und Upscayl. **Einzelkarten-Editor** öffnet den Editor. Über **Druckbögen** oder durch Schließen des Editors geht es zur bestehenden Auswahl zurück. Die Kommandozeilenoptionen `--source` und `--selection` öffnen einen Kartenordner und ein dazugehöriges Protokoll.

**MDFC separat & beidseitig** sammelt modale doppelseitige Karten mit dem Layout `modal_dfc` in einer eigenen PDF. Je neun Karten entstehen zwei Seiten, zuerst die Vorderseiten und danach die passenden Rückseiten derselben Edition. Der Schalter **Zu den MDFCs** springt zur Vorschau. Die Positionen werden je Reihe von links nach rechts getauscht. Schrift und Motive bleiben aufrecht. Bei einem Fehler an einer Seite bleibt das ganze Paar aus der PDF und steht im Protokoll zur Prüfung.

1. Jede MDFC einmal hinzufügen. **Automatik** kann eine fertige Kartenseite mit einer neu erzeugten Gegenseite kombinieren. Die Bilderkennung benötigt den lokalen Bildindex. Bei PDF und Projekt den Proxyshop-Dateinamen oder eine explizite Ausgabe verwenden. Bei unklarer Zuordnung die Karte anklicken und die Edition auswählen. **Fertige Karten platzieren** übernimmt Dateien ohne automatische Paarerkennung.
2. **Druck-PDF erstellen** erzeugt für MDFCs zusätzlich zu den normalen Bögen `MDFC-A4.pdf` oder bei getrennter Ausgabe ein zweiseitiges PDF je Wendepaar. Die Rückseite bekommt 2 mm Reserve rundum. Auf diesen Bögen ist der Abstand dafür fest auf 4 mm gesetzt. Das Endformat bleibt 63 × 88 mm.
3. Hochformat A4 mit 100 % ohne Seitenanpassung drucken. Für den manuellen Druck Seite 1 drucken, das Blatt wie eine Buchseite an der langen Kante wenden und Seite 2 auf die freie Seite drucken. Die Oberkante bleibt oben. Einzugsrichtung am eigenen Gerät zuerst mit einem markierten Testblatt kontrollieren. Für jedes weitere Paar wiederholen. Nur an den Marken vorne schneiden.

## Zeilenumbrüche der gewählten Ausgabe

Bei modernen Standard-, Universes-Beyond- und MDFC-Vorlagen misst die App die Textzeilen im Referenzbild der gewählten Edition. Sie prüft mögliche Wortumbrüche mit den Breiten der verwendeten Schriften und gleicht die Zeilen in PhotoCraft ab. Manasymbole und feste Absätze bleiben erhalten. Wenn die Druckfassung des Regeltexts nicht sicher zugeordnet werden kann, lässt sich der Flavortext separat abgleichen.

Für neue Umbrüche im Ordner **Karten neu rendern** wählen. Bestehende Bilder, PDFs und direkt übernommene Projekte behalten ihren Satz. Bei fehlender Referenz, unsicherer Zuordnung oder im Editor geändertem Text verwendet die App den automatischen Umbruch. Im Protokoll steht unter **Umbruch**, welche Methode verwendet wurde. Sonderlayouts mit eigener Texterkennung bleiben davon unabhängig.

## Hybrid-PDF und Trennlinien

Beim Einzelexport entstehen PNG, eine Karten-PDF mit 63 × 88 mm Endformat und auf Wunsch ein .pcraft-Projekt. **PDF öffnen** zeigt die letzte Einzelkarte. Mit `--png-only` erzeugt die Kommandozeile nur ein PNG. Bei **Druckbögen** landet der Text direkt im Druckbogen. Für einen Ordner mit flachen Kartenbildern **Karten neu rendern** wählen und die Editionen in der Vorschau prüfen. Bei vorhandenen PhotoCraft-Projekten kann die Automatik die Textebenen direkt übernehmen.

Proxyshop liest Zeilen, Schriftstile und Zeichenpositionen aus PhotoCraft. Es exportiert den Hintergrund ohne die übernommenen Ebenen und setzt den sichtbaren Text mit eingebetteten Schriftuntergruppen ins PDF. Manakosten mit Schlagschatten, eingebettete Manasymbole und Set-Symbole bleiben in der gerenderten Bildebene. Für Zeichen in gemischten Textzeilen verwendet die App die unveränderten Positionen aus PhotoCraft. Die Set-Symbole von MSH und MSC erhalten bei einfarbiger SVG-Quelle dunkle Buchstaben auf dem Grund der jeweiligen Seltenheit. Bei modernen Vorlagen mit Divider-Ebene erscheint die Trennlinie nur zwischen Regel- und Flavortext.

Zum Ändern der Schrift im PDF ist ein PDF-Editor mit den passenden lokal installierten Schriften sinnvoll. Für größere Änderungen und neue Umbrüche das .pcraft-Projekt benutzen. Bilder ohne Textebenen, Originalansichten und einzelne nicht unterstützte Ebenen bleiben gerastert. Das Protokoll weist beim Neusatz auf solche Fälle hin. Importierte Karten-PDFs werden ohne erneute Vinylkorrektur platziert.

**Goldrahmen in 0.3.2** – Bei mehrfarbigen Karten in der Vorlage `UniversesBeyond.psd` verwendet PhotoCraft die goldene Fläche für die Seiten und das Textfeld. Bei zweifarbigen legendären Karten bleibt die Krone zweifarbig. Hybridkarten und Länder behalten ihre bisherigen Farben. Bereits exportierte Bilder und Bögen lassen sich durch erneutes Rendern aktualisieren.

## Installation unter Windows

1. PhotoCraft mit CLI installieren. Getestet mit PhotoCraft 0.24.6 und Python 3.12 mit Tk. Falls die CLI außerhalb von Program Files und PATH liegt, die Umgebungsvariable `PHOTOCRAFT_CLI` setzen.
2. Im Repository `python -m pip install -r requirements-photocraft.txt` ausführen und die benötigten Schriften aus `fonts` installieren. Dazu gehören Beleren Proxy, Plantin MT Pro, Proxyglyph und für Retro-Karten Magic:the Gathering.
3. Eigene Proxyshop-PSDs unter `templates` ablegen oder über **Vorlagenordner** auswählen. Die unterstützten Vorlagen messen 3264 × 4440 Pixel bei 1200 ppi. Eigene PSDs benötigen passende Ebenennamen.
4. Zum Start `python photocraft.py` aufrufen. Unter Windows lassen sich lokale Pfade über `%LOCALAPPDATA%\ProxyshopPhotoCraft\settings.json` einstellen. Ein Beispiel für eine optionale Konfiguration folgt hier.

```json
{
  "templates": ["D:/Proxyshop/templates"],
  "mtgjson": "D:/MTGJSON/AllSetFiles",
  "symbols": "D:/Proxyshop/src/img/symbols/set",
  "upscayl": "D:/Upscayl/resources"
}
```

## Ordner & A4

1. Über **Ordner …** den Eingabeordner öffnen. Sprache und Einzelkartenbeschnitt sind über **Einzelkarten-Editor** erreichbar. Die Liste wird nach Dateinamen mit natürlicher Zahlenfolge sortiert. **Unterordner** schließt weitere Verzeichnisse ein. Auftragsordner werden übersprungen.
2. **Automatik** platziert fertige Kartenbilder direkt. Für andere Motive ermittelt sie eine Ausgabe. **Fertige Karten platzieren** überspringt reine Motive. **Karten neu rendern** baut auch bestehende Kartenbilder mit den Daten ihrer Edition neu auf. Eigene Bildbearbeitungen sind dabei nicht Teil des Neuaufbaus. Für dieselbe Edition sind der Proxyshop-Dateiname oder `Name [SET] {Nummer}.jpg` am zuverlässigsten.
3. Mit den Pfeilen durch die A4-Bögen blättern. Eine Karte anklicken oder die Listenzeile doppelt anklicken. Kartennamen bei Bedarf ergänzen. Ein Klick in der Bildergalerie wählt die gezeigte Originalausgabe für genau diesen Platz und veranlasst einen neuen Export. Außerhalb des Modus **Immer alle neu rendern** verwendet **Direkt** eine fertige Eingabekarte unverändert, **Zurücksetzen** stellt die Ordnerautomatik wieder her. Die Galerie zeigt Referenzen vor dem Rendern. Orange markierte Dateien prüfen, grün markierte haben eine eigene Auswahl.
4. **Abstand** von 0 bis 4 mm einstellen. Bei 0 mm haben benachbarte Karten eine gemeinsame Schnittlinie. Das 3 × 3-Raster mit 63 × 88 mm Endformat bleibt mittig. **Vinyl** reduziert kräftiges Cyan und Blau nur für Bilder im Druck-PDF. Einzelkarten-PDFs behalten ihre Farben und Vektoren. Die Vorschau zeigt die Eingabemotive ohne diese Korrektur.
5. Mit **Druck-PDF erstellen** starten. Pro Auftrag entsteht ein eigener Unterordner mit einer mehrseitigen PDF oder mit **PDF je Bogen** einzelnen PDFs. Neue PNGs und optional bearbeitbare Projekte liegen unter `Karten`. Fertige Eingaben bleiben an ihrem Speicherort. `Protokoll.txt` nennt die Eingaben, Platzierung und Fehler. Bei unsicherer Erkennung im Modus **Karten neu rendern** wird ein fertiges Kartenbild im Originalformat übernommen und als **Original** protokolliert. Uneindeutige reine Motive oder defekte Dateien werden übersprungen. Die nachfolgenden Plätze rücken dann auf. **Stopp** hält nach dem laufenden Arbeitsschritt an und lässt fertige Ergebnisse bestehen.
6. Über **PDF öffnen** das Ergebnis prüfen und bei **100 % / tatsächliche Größe** auf A4 drucken. Keine Seitenanpassung. Die App sendet keine Druckaufträge.

Über **Protokoll laden …** lässt sich nach Wahl des ursprünglichen Eingabeordners eine frühere `Protokoll.txt` öffnen. Die App übernimmt die Edition und Kartenseite der zugeordneten Dateien. Eigene Textänderungen oder zusätzliche Illustrationen sind im Protokoll nicht enthalten.

Eingaben sind PNG, JPEG, TIFF, BMP, WebP, einzelne Scryfall-Karten als JSON, PhotoCraft-Projekte und einseitige Karten-PDFs im Verhältnis 63 × 88. Für die PDF-Vorschau wird optional `pdftoppm` im PATH verwendet. Gleichnamige PDF-, .pcraft- und PNG-Dateien zählen nur einmal. Die Automatik bevorzugt bei zeitgleichem Export die PDF, danach das Projekt. Eine mehr als zwei Sekunden neuere Bearbeitung hat Vorrang. Beim Neurendern wird die dazugehörige PNG zur Erkennung verwendet. Hochauflösende Aufträge brauchen ausreichend freien Speicher für die temporären, verlustfrei komprimierten Karten und das PDF.

## Schrift und Druckformat

- Der Desktop exportiert standardmäßig im Endformat. Bei 1200 ppi sind das 2976 × 4157 Pixel, bei 2400 ppi 5953 × 8315 Pixel. **Mit Beschnitt** behält die größere Arbeitsfläche der Vorlage bei. Das A4-Modul erkennt beide Formate. Die Python-Schnittstelle und die Kommandozeile behalten den bisherigen Beschnitt als Vorgabe.
- Moderne PSD-Layouts erhalten weiße Textebenen für die verfügbaren Künstler- und Editionsangaben sowie die Copyrightzeile. Die Fußzeile ist eine Annäherung. Lizenzzeilen, ältere Drucke und mehrsprachige Ausgaben können abweichen. Retro-Layouts nutzen diese moderne Zeile nicht.
- Bei passenden randlosen Karten mit weißer Schrift prüft die Automatik Zeilenpositionen und Wortbreiten am Bild der gewählten Edition. Name, Typ, Regelzeilen, gegebenenfalls Flavourtext und Stärke/Widerstand werden bei passender Geometrie in PhotoCraft bearbeitbar. Geprüft mit den englischen Doctor-Doom-Drucken PMEI 2026-26, LMAR 7, MSC 6 und MSC 880. Symbole und Fußzeile bleiben dort Bestandteil des Referenzbilds. Nur die ausdrückliche Auswahl **Originalbild** im Einzelkartenfenster exportiert die vollständige gerasterte Ausgabe. In der Stapelliste kennzeichnet **Raster** die entsprechende Ausgabe.

## Karte erstellen

- **Erkennen** sucht anhand des Kartennamens. **Bild erkennen** vergleicht eine Illustration lokal mit einem Bildindex. Ein Dateiname im Format `Karte [SET] {123}.png` liefert direkt die Edition. **Als Motiv** setzt eine eigene Illustration bei der ausgewählten Karte ein.
- Bei mehreren Drucken bevorzugt die Suche eine passende bearbeitbare Vorlage und reguläre Ausgaben, dann das Erscheinungsdatum. Bei gleichem Artwork in mehreren Sets bitte die Vorauswahl prüfen. Alternativ sind Setcode und Nummer direkt wählbar. Bei Doppelkarten eine Seite pro Export auswählen.
- Die Vorschau zeigt vor dem Export die Referenz und danach das Ergebnis. In der automatischen Auswahl bestimmen Layout, Rahmengeneration, Effekte, Karten- und Editionstyp die Vorlage. Die App verwendet das lokale Set-Symbol in der passenden Seltenheit oder färbt die Scryfall-Silhouette ein.
- **Upscayl · Auto 2×** vergrößert kleine Illustrationen auf die doppelte Breite und Höhe. Große Bilder bleiben unverändert. Bei fehlendem Upscayl oder Fehlern übernimmt PhotoCraft die Skalierung. **Upscayl · 2×** und **Upscayl · 4×** erzwingen den jeweiligen Faktor. **KI aus** deaktiviert die KI-Vergrößerung. Auf der Kommandozeile stehen `--upscale auto`, `2x`, `4x` und `off` zur Wahl. High Fidelity in Upscayl 2.15 rechnet intern mit 4× und gibt das Bild im gewählten Maßstab aus. Die Auflösung der Karte bleibt unabhängig davon einstellbar. KI kann Bilddetails verändern.
- Der Regler verändert Pixelzahl und Auflösungsangabe bei konstantem Druckformat. Mit Beschnitt gilt die bisherige Größe. 1200 ppi ergeben 3264 × 4440 Pixel, 2400 ppi ergeben 6528 × 8880 Pixel. Die tatsächliche Druckerauflösung hängt vom Gerät ab. Außerhalb von 1200 ppi werden die Rahmenschichten für die Skalierung zusammengefasst. Texte bleiben bei unterstützten PSDs als Textebenen erhalten. Die PNG-Datei ist immer flach.
- Das optionale PhotoCraft-Projekt benötigt zusätzlichen Speicherplatz. Die App erstellt temporäre Arbeitskopien. Die PSD-Originale werden nicht verändert. Vorhandene Exporte werden nicht überschrieben.

## Vorlagen und Grenzen

Unterstützt werden normal, normal-extended, normal-classic, UniversesBeyond, snow, miracle, mutate, tf-front/back, mdfc-front/back sowie pw mit drei oder vier Fähigkeiten. Die Ausgabe basiert auf Scryfall-Daten und den installierten Vorlagen. Typografie, Wortlaut, Sammelnummern, Sonderzeichen und Grafiken können von der gedruckten Karte abweichen. Die ursprünglichen Platzhalter für die Fußzeile werden ausgeblendet. Bitte Rechte und erforderliche Urheberangaben der verwendeten Werke beachten.

Für fehlende oder komplexe Rahmen verwendet **Originalbild** das Bild der ausgewählten Ausgabe mit gerasterter Schrift. Dabei werden keine editierbaren Texte erfunden. Eine eigene Illustration kann nur bei sicher erkanntem rechteckigem Bildfenster eingesetzt werden. Bei randlosen Karten bleibt das Originalmotiv erhalten. Eine hohe Ausgabeauflösung stellt keine fehlenden Bilddetails wieder her.

## Datenquellen

[Kartendaten und Referenzen von Scryfall](https://scryfall.com/). Eigene Bilddateien bleiben lokal. Suchbegriffe, Editionskennungen und erkannte Karten-IDs werden für den Abruf übermittelt. Der lokale Bildvergleich verwendet den separat geladenen [ManaMesh-Index von KarimLeexz](https://github.com/KarimLeexz/ManaMesh/tree/72c99fefa47f480e5c1a93a4fe885d49e1c26458) mit 70.574 Einträgen. Der Index enthält nicht jede Ausgabe. Zuschnitt, starke Bearbeitung und gemeinsam verwendete Illustrationen können eine Zuordnung verhindern. Bildindex, Cache, Illustrationen, zusätzliche Schriften, Modelle und PSDs werden durch dieses Update nicht mitgeliefert.

## Kommandozeile und Tests

```powershell
python photocraft.py --name "Arcane Signet" --out out/signet.png --dpi 2400 --upscale auto
python photocraft.py --card photocraft_demo.json --art src/img/test.jpg --out out/demo.png --png-only
python photocraft.py --deck "Druckliste.txt"
python -m unittest -v test_photocraft test_photocraft_pdf test_photocraft_batch test_photocraft_wrap test_photocraft_quality test_photocraft_decks test_photocraft_ui
```

Der Quellcode steht unter der [MPL 2.0](LICENSE.md). Für Drittinhalte gelten die jeweiligen Bedingungen.

---

## Original Proxyshop documentation (Photoshop)

<div align="center" markdown="1" style="font-size: large;">

![Showcase Image](src/img/cover-photo.png)
Proxyshop is a Photoshop automation app that generates high-quality Magic the Gathering card renders. 
Inspired by Chilli-Axe's [original Photoshop automation scripts](https://github.com/chilli-axe/mtg-photoshop-automation).
If you need help with this app or wish to troubleshoot an issue, [please join our discord](https://discord.gg/magicproxies)!


![Photoshop](https://img.shields.io/badge/photoshop-CC_2017+-informational?style=plastic)
![Python](https://img.shields.io/badge/python-3.10_|_3.11_|_3.12-blue?style=plastic)
[![Discord](https://img.shields.io/discord/889831317066358815?style=plastic&label=discord&color=brightgreen)](https://discord.gg/magicproxies)
![GitHub commit activity (branch)](https://img.shields.io/github/commit-activity/m/MrTeferi/Proxyshop?style=plastic&label=commits&color=brightgreen)
[![Patreon](https://img.shields.io/endpoint.svg?url=https%3A%2F%2Fshieldsio-patreon.vercel.app%2Fapi%3Fusername%3Dmpcfill%26type%3Dpatrons&style=plastic&color=red&logo=none)](https://patreon.com/mpcfill)
[![GitHub](https://img.shields.io/github/license/MrTeferi/Proxyshop?color=red&style=plastic)](https://github.com/MrTeferi/Proxyshop/blob/main/LICENSE)

</div>

# 🛠️ Requirements
- Photoshop (2017-2024 Supported)
- Windows (currently incompatible with Mac/Linux)
- [The Photoshop templates](https://drive.google.com/drive/u/1/folders/1moEdGmpAJloW4htqhrdWZlleyIop_z1W) (Can be downloaded in the app)
- Required fonts (included in `fonts/`):
    - **Beleren Proxy Bold** — For Card Name, Typeline, Power/Toughness
    - **Proxyglyph** — For mana symbols, a fork of Chilli's NDPMTG font
    - **Plantin MT Pro** — For rules text, install **all** variants included
    - **Beleren Smallcaps** — For Artist credit line and miscellaneous
    - **Gotham Medium** — For collector text
- Optional (but recommended) fonts:
    - **Magic The Gathering** — Required by Classic template
    - **Matrix Bold** — Required by Colorshifted template
    - **Mana** — For various additional card symbols

<!-- TODO: Add citations for the source of various fonts. -->

# 🚀 Setup Guide
1. Download the [latest release](https://github.com/MrTeferi/MTG-Proxyshop/releases), extract it to a folder of your choice.
2. Install the fonts included in the `fonts/` folder, please note that `Proxyglyph` may need to be updated in future releases.
3. Place card arts for cards you wish to render in the `art/` folder. These arts should be named according to the card (see [Art File Naming](#-art-file-naming) for more info).
4. Launch `Proxyshop.exe`. Click the **Update** button. Proxyshop will load templates available to download, grab what you want.
5. Hit **Render All** to render every card art in the `art/` folder. Hit **Render Target** to render one or more specific card arts.
6. You can also drag art images or folders containing art images onto the Proxyshop app, Proxyshop will automatically start rendering those cards.
7. During the render process the console at the bottom will display the current progress and prompt you if any failures occur.

# 🎨 Art File Naming
- Art file types currently supported are: `jpg`, `jpeg`, `jpf`, `png`, `tif`, and `webp`. **NOTE**: `webp` requires Photoshop 2022+.
- Art files should be named after **real Magic the Gathering cards** and should be named as accurately as possible, e.g. `Damnation.jpg`.
- Proxyshop supports several optional tags when naming your art files, to give you more control over how the card is rendered!
    - **Set** `[SET]` — Forces Photoshop to render a version of that card from a **specific MTG expansion** matching the given **set code**. This tag is **not** case sensitive, so both "set" and "SET" will work.
    ```
    Damnation [TSR].jpg
    ```
    - **Collector Number** `{num}` — Only works if **Set** tag was also provided, render a version of that card with the exact **set code** and **number** combination. This is particularly useful in cases where a set has multiple versions of the same card, for example Secret Lair (SLD) has 3 different versions of **Brainstorm**.
    ```
    Brainstorm [SLD] {175}.jpg
    ```
    - **Artist Name** `(Artist Name)` — When filling in the artist name, Proxyshop will override the name present in the Scryfall data with the name you provide. This change is **purely cosmetic** and does not affect how the card is fetched, nor does it conflict with other tags.
    ```
    Brainstorm [SLD] {175} (Rusty Shackleford).jpg
    ```
    - **Creator Name** `$Creator Name` — This tag is not widely supported by Proxyshop's default templates. This tag allows you to insert your preferred name as a user/designer/creator, and if the template supports the **creator name feature** this text will be placed on a specified text layer. Can be used as a kind of signature for your work. **NOTE**: This tag **MUST** be placed at the **VERY END** of the art file name.
    ```
    Brainstorm [SLD] {175}$My Creator Name.jpg
    ```

# 💻 Using the Proxyshop GUI

### Render Cards Tab
- The main tab for rendering authentic Magic the Gathering cards.
- **Render All**: Renders a card image using each art image found in the `art/` folder.
- **Render Target**: Opens file select in Photoshop, renders a card image using each art image you select.
- **Global Settings**: Opens a settings panel used to change app-wide options for:
    - **Main settings**: Affects template behavior, can be modified for individual templates. When you click the ⚙️ icon next to a template, a config file is generated for **that** template which overrides these settings.
    - **System settings**: Affects the entire application and cannot be changed for individual templates.
- The set of tabs below these buttons represent **template types**, e.g. Normal, MDFC, Transform, etc.
    - **Template types** represent different kinds of templates which require different frame elements or different rendering techniques.
    - If the **Normal** tab is active, and you click on a template button, that template becomes selected for the **Normal** template type. Cards which match the **Normal** type will now render using that template. 
    - That template **DOES NOT** become selected for other types. For example, if **Borderless** is selected in the **Normal** tab, but **Normal** is selected in the **MDFC** tab. Cards that match the **MDFC** type will render using **Normal MDFC**.
- Next to each template in the template list there are two icons:
    - ⚙️ Lets you change the **Main Settings** for this template, some templates will also have their own specially designed settings you can change as well.
    - 🧹 Deletes the separate config file generated for this template, effectively returning this template back to default settings. Ensures **Main Settings** for this template are governed by the **Global Settings** panel.
- The dark grey area below the templates selector is the **Console**, this is where status messages will be displayed tracking render progress and other user actions.
- To the right of the **Console** are some useful buttons:
    - 📌 Pins the Proxyshop window, so it remains above all other running programs
    - 📷 Takes a screenshot of the Proxyshop window, saves to: `out/screenshots/`
    - 🌍 Opens your default web browser, navigating to Proxyshop's GitHub page
    - ❔ Opens your default web browser, navigating to our community Discord server
    - **Continue**: Becomes active when app is waiting for a user response, either when manual editing is enabled or an error has occurred.
    - **Cancel**: Becomes active when cards are being rendered, can cancel the render operation at any time or if an error occurs.
    - **Update**: Opens the **Updater** panel which allows you to download new templates and update existing ones.

### Custom Creator Tab
- This tab controls the custom card creator.
- This feature is currently considered **experimental beta** and may have issues.
- You can currently render **Normal**, **Planeswalker**, or **Saga** cards, just fill in the appropriate data and hit **Render Custom**.
- More features and card types will be added in the near future.

### Tools Tab
- This tab contains a growing list of helpful tools and utilities.
- **Render All Showcases**: Generates a bordered showcase image for each card image in the `out/` folder, showcases will be placed in `out/showcase/`.
- **Render Target Showcase**: Opens a file select in Photoshop, generates a bordered showcase image for each card image you select.
- **Compress Renders**: This tool reduces the size of card images stored in the `out/` folder. The settings are:
    - **Quality**: JPEG save quality of the compressed image, supports a number between 1 and 100. (**Recommended**: 95-99)
    - **Optimize**: Enables Pillow's automatic "optimize" flag. Lowers filesize by a small margin for no discernible downside. (**Recommended**: On)
    - **800 DPI**: Downscales card images above 800 DPI to a maximum of 800 DPI. Most Proxyshop templates are 1200 DPI which is much higher than anyone really needs. Most printing services do not print above 800 DPI. (**Recommended**: On)

# 🐍 Setup Guide (Python Environment)
Setting up the Python environment for Proxyshop is intended for advanced users, contributors, and anyone who wants to 
get their hands dirty making a plugin or custom template for the app! This guide assumes you already have Python installed.
See the badge above for supported Python versions.
1. Install Poetry with pipx.
    ```bash
    # Install pipx and poetry
    python -m pip install --user pipx
    python -m pipx ensurepath
    pipx install poetry
    ```
2. Clone Proxyshop somewhere on your system, we'll call this the ***root directory***.
    ```bash
    git clone https://github.com/MrTeferi/Proxyshop.git
    ```
3. Navigate to the **root directory** and install the project environment.
    ```bash
    cd proxyshop
    poetry install
    ```
4. Install the fonts included in the `fonts/` folder. Do not delete these after install, some are used by the GUI.
5. Create a folder called `art` in the root directory. This is where you place art images for cards you wish to render.
6. Run the app.
    ```bash
    # OPTION 1) Execute via poetry
    poetry run main.py
    
    # OPTION 2) Enter the poetry environment, then execute with cli
    poetry shell
    proxyshop gui
    ```
7. Refer to the [usage guide](#-using-the-proxyshop-gui) for navigating the GUI.

# 💾 Download Templates Manually
If you wish to download the templates manually, visit [this link](https://drive.google.com/drive/u/1/folders/1sgJ3Xu4FabxNgDl0yeI7OjDZ7fqlI4p3). These archives must be extracted to the `/templates` 
directory. The archives found within the **Investigamer** and **SilvanMTG** drive folders must be extracted to 
`/plugins/Investigamer/templates` and `/plugins/SilvanMTG/templates` respectively.


# 💌 How can I support Proxyshop?
Feel free to [join our discord](http://discord.gg/magicproxies) and participate in the `#Proxyshop` channel where we are constantly brainstorming and 
testing new features, dropping beta releases, and sharing new plugins and templates. Also, please consider supporting 
[our Patreon](http://patreon.com/mpcfill) which pays for S3 + Cloudfront hosting of Proxyshop templates and allows us the freedom to work on the app, 
as well as other applications like MPC Autofill, MTG Art Downloader, and more! If Patreon isn't your thing, you can also buy 
me a coffee [via Paypal](https://www.paypal.com/donate/?hosted_button_id=D96NBC6ZAJ8H6). Thanks so much to our awesome supporters!

# ❓ FAQ
<details markdown="1">
<summary style="font-size: large;">
  How do I change the set symbol to something else?
</summary>

In settings, change "Default Symbol" to the set code of the symbol you want, and enable "Force Default Symbol".
If you wish to add a totally custom symbol, here's the process:
- Head over to `src/img/symbols/` and create a folder named according a new custom code.
- Add your custom SVG symbols to the folder you created, name each file according to the first letter of its rarity (capitalized).
- Set that symbol as "Default Symbol" and enabled "Force Default Symbol". You're good to go!

</details>

<details markdown="1">
<summary style="font-size: large;">
  How do I completely hide the set symbol?
</summary>

In Global Settings, or settings for a specific template, change "Symbol Render Mode" to None. This disables the expansion symbol altogether.
  
</details>
<details markdown="1">
<summary style="font-size: large;">
  How do I hide a layer in a Proxyshop template, so it doesn't appear in rendered cards?
</summary>
  
In the Photoshop template of your choice, change the opacity to 0 on the layer you wish to hide.
You can use this method to hide anything. This is safer than just disabling the layer's visibility because layers
may be forcibly enabled and disabled by the app, it's also safer than deleting the layer because that
may cause errors on some templates.
  
</details>
<details markdown="1">
<summary style="font-size: large;">
  Where is a good place to find high quality MTG art?
</summary>
  
Your best resource is going to be [MTG Pics](https://mtgpics.com), to improve art quality even more you can look into upscaling with Topaz/Chainner/ESRGAN.
On our [discord](https://discord.gg/magicproxies) we provide a lot of resources for learning how to upscale art easily and effectively.
For mass downloading art, view my other project: [MTG Art Downloader](https://github.com/MrTeferi/MTG-Art-Downloader)
  
</details>
<details markdown="1">
<summary style="font-size: large;">
  The app stops when trying to enter text and Photoshop becomes unresponsive!
</summary>
  
There is a known [bug](https://github.com/MrTeferi/MTG-Proxyshop/issues/9) where Photoshop crashes when trying to enter too much text into a text box, it should be fixed but could theoretically happen on some plugin templates that don't make the text box big enough.
The best way to fix this is to open the template in Photoshop and expand the bottom edge of the Rules text boxes (creature and noncreature).
  
</details>
<details markdown="1">
<summary style="font-size: large;">
  Required value is missing / RPC server not responding.
</summary>

This can sometimes be one of the more rare but obnoxious errors that occur on some systems. Sometimes the root cause is unknown, but it can
usually be fixed. Try these options in order until something works:

- Ensure there is only **ONE** installation of Photoshop on your computer. Having two versions of Photoshop installed at the same time can prevent making a connection to the app. If you have more than one installed, uninstall **all** versions of Photoshop and reinstall one version. You must uninstall all of them **first**, just removing one likely won't fix the issue.
- Ensure that your Photoshop application was installed using an actual installer. **Portable installations** of Photoshop do not work with Proxyshop, since Windows needs to know where it is located.
- Close Photoshop and Proxyshop, then run both Photoshop and Proxyshop as Administrator, try rendering something.
- Close both of them, then hold ALT + CTRL + SHIFT while launching Photoshop, then launch Proxyshop, try again.
- Restart your computer, then start both and try again.
- If you have a particularly over-defensive antivirus software running that may be interfering with Proxyshop 
connecting to Photoshop, such as Avast, Norton, etc. close your antivirus software, relaunch both, and try again. You might also try disabling Windows Defender.
- If there's a chance your Photoshop installation could be damaged, corrupted, or otherwise messed up in some way, it is recommended to completely uninstall Photoshop and install the latest version you have access to. 
Generally, Proxyshop works best with newer versions of Photoshop. If using an in-authentic version of Photoshop, verify it is of high quality and uses a real installer.
- If all of these fail to fix the issue, please join our Discord (linked at the top) and provide the error log from `logs/error.txt` in
your Proxyshop directory, so we can help find the cause :)

</details>
<details markdown="1">
<summary style="font-size: large;">
  Mana Cost, Rules, or other text is huge and not scaling down?
</summary>

- In Photoshop go to **Edit** > **Preferences** > **Units & Rulers**.
- Set **Rulers** to **Pixels**
- Set **Type** to **Points**
- The issue should be fixed.

</details>
<details markdown="1">
<summary style="font-size: large;">
  Photoshop is busy!
</summary>

This error occurs when Photoshop is not responding to commands because it is busy.
To prevent this error, you must ensure Photoshop is in a neutral state when you run Proxyshop or render a card:

- There should be no dialog boxes or settings menus open in Photoshop. The normal tool panels are fine.
- There should be no tools performing tasks, for example having text highlighted for editing with the text tool.
- Ideally Photoshop should be launched fresh, with no documents open.

</details>
<details markdown="1">
<summary style="font-size: large;">
  I'm getting some other error!
</summary>

In your proxyshop directory, look for a folder named `logs`, inside that folder you should see `error.txt`, check the last error log in that file. If the error isn't obvious, join our Discord and feel free to ask for help in the #Proxyshop channel.

</details>

# ✨ Credits
- Our [amazing Patreon supporters](https://www.patreon.com/mpcfill) who literally keep this project going.
- Chilli Axe for his outstanding [MTG Photoshop Automation](https://github.com/chilli-axe/mtg-photoshop-automation) project that Proxyshop was inspired by, and for producing many of the base PSD templates that have been modified to work with Proxyshop.
- Additional template and asset support from:
    - SilvanMTG
    - Nelynes
    - Trix are for Scoot
    - FeuerAmeise
    - michayggdrasil
    - Warpdandy
    - MaleMPC
    - Vittorio Masia
    - iDerp
    - Tupinambá (Pedro Neves)
- Andrew Gioia for his various font projects which have been of use for Proxyshop in the past.
- John Prime, Haven King, and members of [CCGHQ](https://www.slightlymagic.net/forum/viewtopic.php?f=15&t=7010) for providing expansion symbol SVG's.
- Hal and the other contributors over at [Photoshop Python API](https://github.com/loonghao/photoshop-python-api).
- Wizards of the Coast and all the talented artists who make Magic the Gathering a reality.
- Countless others who have provided help and other assets to the community that made various features possible.
- All contributors to the code base.
