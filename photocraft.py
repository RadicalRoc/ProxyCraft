"""Proxyshop for PhotoCraft – Windows GUI and CLI."""
import argparse
import json
import os
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import quote
from urllib.request import Request, urlopen

from photocraft_engine import CLI, ROOT, render, validate


def lookup(code, number, language):
    code, number, language = (s.strip().lower() for s in (code, number, language))
    if not re.fullmatch(r"[a-z0-9]{2,8}", code) or not re.fullmatch(r"[\w★+-]{1,14}", number):
        raise ValueError("Set und Sammlernummer prüfen.")
    if language not in ("de", "en"):
        raise ValueError("Sprache muss de oder en sein.")
    url = f"https://api.scryfall.com/cards/{code}/{quote(number)}/{language}"
    request = Request(url, headers={"Accept": "application/json", "User-Agent": "Proxyshop-PhotoCraft/0.1"})
    with urlopen(request, timeout=20) as response:
        card = json.load(response)
    if (card["set"], card["collector_number"].lower(), card["lang"]) != (code, number, language):
        raise ValueError("Scryfall hat eine andere Ausgabe zurückgegeben.")
    validate(card)
    return card


def gui(template, folder):
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    root = tk.Tk()
    root.title("Proxyshop  ·  PhotoCraft")
    root.minsize(700, 545)
    root.columnconfigure(0, weight=1)
    root.rowconfigure(0, weight=1)
    pane = ttk.Frame(root, padding=18)
    pane.grid(sticky="nsew")
    pane.columnconfigure(1, weight=1)
    pane.rowconfigure(5, weight=1)
    pool = ThreadPoolExecutor(max_workers=1)
    status = tk.StringVar(value="Demo bereit. Für eigene Karten Kartendaten und Illustration wählen.")
    psd, art, dest = [tk.StringVar(value=str(p)) for p in (template, ROOT / "src/img/test.jpg", folder)]
    layered = tk.BooleanVar(value=True)
    data = {}
    busy = False

    def choose(var, kind):
        if kind == "folder":
            path = filedialog.askdirectory()
        else:
            formats = {"psd": "*.psd", "art": "*.jpg *.jpeg *.png *.tif *.tiff *.webp"}
            path = filedialog.askopenfilename(filetypes=[(kind.upper(), formats[kind])])
        if path:
            var.set(path)

    ttk.Label(pane, text="Proxyshop   /   PhotoCraft", font=("Segoe UI", 17, "bold")).grid(
        row=0, columnspan=3, sticky="w", pady=(0, 10))
    for row, (title, var, kind) in enumerate([
        ("Vorlage", psd, "psd"), ("Illustration", art, "art"), ("Ausgabe", dest, "folder")
    ], 1):
        ttk.Label(pane, text=title).grid(row=row, column=0, sticky="w")
        ttk.Entry(pane, textvariable=var).grid(row=row, column=1, sticky="ew", padx=8, pady=3)
        ttk.Button(pane, text="Wählen …", command=lambda v=var, k=kind: choose(v, k)).grid(row=row, column=2)

    bar = ttk.Frame(pane)
    bar.grid(row=4, columnspan=3, sticky="ew", pady=(14, 8))
    code, number, lang = tk.StringVar(), tk.StringVar(), tk.StringVar(value="en")
    for title, var in (("Set", code), ("Nr.", number)):
        ttk.Label(bar, text=title).pack(side="left")
        ttk.Entry(bar, textvariable=var, width=8).pack(side="left", padx=(4, 10))
    ttk.Combobox(bar, textvariable=lang, values=["en", "de"], state="readonly", width=4).pack(
        side="left", padx=(0, 10))
    editor = tk.Text(pane, font=("Segoe UI", 11), wrap="word", height=12,
                     width=65, padx=10, pady=8, undo=True)
    editor.grid(row=5, columnspan=3, sticky="nsew")
    fields = ("name", "mana_cost", "type_line", "oracle_text", "power", "toughness", "flavor_text")

    def populate(card):
        nonlocal data
        data = dict(card)
        editor.delete("1.0", "end")
        shown = {k: card[k] for k in (*fields, "printed_name", "printed_type_line", "printed_text") if k in card}
        editor.insert("1.0", json.dumps(shown, indent=2, ensure_ascii=False))
        status.set(f"{card['name']}   ·   {card.get('set', 'Lokal').upper()} {card.get('collector_number','')}")

    def load_file():
        path = filedialog.askopenfilename(filetypes=[("Kartendaten", "*.json")])
        if path:
            try:
                card = json.loads(Path(path).read_text("utf-8-sig"))
                validate(card)
                populate(card)
            except Exception as exc:
                messagebox.showerror("Kartendaten", str(exc))

    def run(job, callback, title):
        nonlocal busy
        if busy:
            return
        busy = True
        status.set(title)
        for widget in (fetch, load, start, editor):
            widget.configure(state="disabled")
        progress.start(15)
        task = pool.submit(job)

        def poll():
            nonlocal busy
            if not task.done():
                root.after(150, poll)
                return
            busy = False
            progress.stop()
            for widget in (fetch, load, start, editor):
                widget.configure(state="normal")
            try:
                callback(task.result())
            except Exception as exc:
                status.set("Vorgang fehlgeschlagen.")
                messagebox.showerror("Proxyshop", str(exc))
        root.after(150, poll)

    def download():
        args = code.get(), number.get(), lang.get()
        run(lambda: lookup(*args), populate, "Lade Kartendaten von Scryfall …")

    def done(paths):
        status.set("Gespeichert   ·   " + paths[0].name)
        if len(paths) == 2 and messagebox.askyesno("Fertig", "Projekt in PhotoCraft öffnen?"):
            subprocess.Popen([str(Path(CLI).with_name("photocraft.exe")), str(paths[1])])
        elif os.name == "nt":
            os.startfile(str(paths[0].parent))

    def export():
        try:
            card = {k: v for k, v in data.items() if k not in fields and not k.startswith("printed_")}
            card.update(json.loads(editor.get("1.0", "end")))
            validate(card)
            if Path(art.get()) == ROOT / "src/img/test.jpg" and card["name"] != "Cloud Navigator":
                raise ValueError("Bitte zuerst eine eigene Illustration wählen.")
            prefix = " ".join(str(card.get(k, "")) for k in ("set", "collector_number", "lang", "name"))
            stem = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", prefix.strip())[:110].strip(". ")
            path = Path(dest.get()) / f"{stem}.png"
            index = 1
            while path.exists() or path.with_suffix(".pcraft").exists():
                index += 1
                path = Path(dest.get()) / f"{stem} ({index}).png"
            args = card, psd.get(), art.get(), path, layered.get()
            run(lambda: render(*args), done, "PhotoCraft rendert …")
        except Exception as exc:
            messagebox.showerror("Eingabe prüfen", str(exc))

    fetch = ttk.Button(bar, text="Von Scryfall laden", command=download)
    fetch.pack(side="left")
    load = ttk.Button(bar, text="JSON öffnen …", command=load_file)
    load.pack(side="left", padx=8)
    ttk.Checkbutton(pane, variable=layered, text="Bearbeitbares PhotoCraft-Projekt zusätzlich zum PNG speichern").grid(
        row=6, columnspan=3, sticky="w", pady=8)
    progress = ttk.Progressbar(pane, mode="indeterminate")
    progress.grid(row=7, columnspan=3, sticky="ew", pady=4)
    ttk.Label(pane, textvariable=status, wraplength=480).grid(row=8, columnspan=2, sticky="w")
    start = ttk.Button(pane, text="Karte erstellen", command=export)
    start.grid(row=8, column=2, pady=6)
    populate(json.loads((ROOT / "photocraft_demo.json").read_text("utf-8")))
    root.protocol("WM_DELETE_WINDOW", lambda: root.bell() if busy else root.destroy())
    root.mainloop()
    pool.shutdown()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--template", type=Path, default=ROOT / "templates/normal.psd")
    parser.add_argument("--folder", type=Path, default=ROOT / "out")
    parser.add_argument("--card", type=Path)
    parser.add_argument("--art", type=Path)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--png-only", action="store_true")
    args = parser.parse_args()
    if not any((args.card, args.art, args.out)):
        gui(args.template, args.folder)
        return
    if not all((args.card, args.art, args.out)):
        parser.error("--card, --art und --out bitte zusammen angeben")
    try:
        card = json.loads(args.card.read_text("utf-8-sig"))
        render(card, args.template, args.art, args.out, not args.png_only, print)
    except Exception as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
