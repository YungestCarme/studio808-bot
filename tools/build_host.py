"""Crea start.py: UN solo file che contiene tutto il bot, per gli host gratuiti (Wispbyte e simili).

Dentro c'e' uno zip (in base64) con bot.py, requirements.txt e il pacchetto studio808.
Al primo avvio i file si aprono da soli accanto a start.py; il token non e' incluso.

Uso (dalla cartella del repository):   python tools/build_host.py
Scrive start.py nella radice del repository. Lo zip e' riproducibile: stesso codice = stesso file
(e stessa "versione del pacchetto", che e' l'impronta dello zip).
"""
import base64
import hashlib
import io
import sys
import zipfile
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent  # la radice del repository
OUT = SRC / "start.py"
DATA_FISSA = (2026, 1, 1, 0, 0, 0)  # zip riproducibile: stesso codice = stesso file

MODELLO = '''# -*- coding: utf-8 -*-
"""STUDIO 808 BOT - file unico per host gratuiti (Wispbyte, SillyDev e simili).

COME SI USA
  1. Carica SOLO questo file sul server dell'host.
  2. Comando di avvio:  python start.py
  3. Nelle variabili del server (Environment Variables) aggiungi DISCORD_TOKEN
     con il token del bot. Il token NON e' scritto qui dentro.
  4. Premi Start.

Al primo avvio i file del bot si "aprono" da soli in questa cartella; ai prossimi
avvii non cambia niente. Non serve modificare nulla in questo file.
Versione del pacchetto: @@VERSIONE@@
"""

import os
import sys

VERSIONE = "@@VERSIONE@@"
PACCHETTO = (
@@PACCHETTO@@
)

if sys.version_info < (3, 10):
    print("Serve Python 3.10 o piu' recente.")
    print("Nelle impostazioni del server scegli Python 3.11 o piu' nuovo e premi Start.")
    sys.exit(1)

import base64
import io
import runpy
import zipfile

AQUI = os.path.dirname(os.path.abspath(__file__))
MARCATORE = os.path.join(AQUI, ".studio808-versione")


def stampa(testo):
    print(testo, flush=True)


def gia_estratto():
    try:
        with open(MARCATORE, encoding="utf-8") as f:
            versione = f.read().strip()
    except OSError:
        return False
    return versione == VERSIONE and os.path.exists(os.path.join(AQUI, "bot.py"))


def estrai():
    with zipfile.ZipFile(io.BytesIO(base64.b64decode(PACCHETTO))) as z:
        for nome in z.namelist():
            destinazione = os.path.normpath(os.path.join(AQUI, nome))
            if os.path.commonpath([AQUI, destinazione]) != AQUI:
                raise ValueError("percorso non valido: " + nome)
        z.extractall(AQUI)
    with open(MARCATORE, "w", encoding="utf-8") as f:
        f.write(VERSIONE + "\\n")


def main():
    if not gia_estratto():
        stampa("Preparo i file del bot...")
        try:
            estrai()
        except (OSError, ValueError, zipfile.BadZipFile) as errore:
            stampa("Non riesco a scrivere i file del bot in questa cartella: %s" % errore)
            return 1
    os.environ["STUDIO808_HOST"] = "1"  # dice al bot che qui nessuno risponde a domande
    os.environ.setdefault("PYTHONUNBUFFERED", "1")
    os.chdir(AQUI)
    if AQUI not in sys.path:
        sys.path.insert(0, AQUI)
    runpy.run_path(os.path.join(AQUI, "bot.py"), run_name="__main__")
    return 0


if __name__ == "__main__":
    sys.exit(main())
'''


def file_da_includere():
    elenco = [SRC / "bot.py", SRC / "requirements.txt"]
    elenco += sorted((SRC / "studio808").rglob("*.py"))
    return [p for p in elenco if "__pycache__" not in p.parts]


def crea_zip() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for p in file_da_includere():
            info = zipfile.ZipInfo(p.relative_to(SRC).as_posix(), DATA_FISSA)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            z.writestr(info, p.read_bytes())
    return buf.getvalue()


def main():
    dati = crea_zip()
    versione = hashlib.sha256(dati).hexdigest()[:12]
    b64 = base64.b64encode(dati).decode("ascii")
    righe = [b64[i : i + 96] for i in range(0, len(b64), 96)]
    blocco = "\n".join('    "%s"' % r for r in righe)
    testo = MODELLO.replace("@@VERSIONE@@", versione).replace("@@PACCHETTO@@", blocco)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(testo, encoding="utf-8", newline="\n")
    print("start.py: %d file inclusi, %.0f KB, versione %s" % (len(file_da_includere()), OUT.stat().st_size / 1024, versione))


if __name__ == "__main__":
    sys.exit(main())
