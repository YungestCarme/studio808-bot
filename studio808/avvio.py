"""Controlli prima dell'avvio.

Sul PC ci pensa avvia.bat a installare le librerie. Su un host remoto non c'è
nessuno a farlo: se manca discord.py (o è troppo vecchio) lo installa questo
file in una cartella del bot (.librerie), senza bisogno di permessi particolari.
Qui dentro non si importa discord: serve proprio a funzionare quando manca.
"""

import importlib
import importlib.metadata
import os
import re
import subprocess
import sys
from pathlib import Path

RADICE = Path(__file__).resolve().parent.parent
LIBRERIE = RADICE / ".librerie"
RICHIESTE = RADICE / "requirements.txt"
SPEC_BASE = "discord.py>=2.6,<3"
VERSIONE_MINIMA = (2, 6)
VERSIONE_TROPPO_NUOVA = (3, 0)


def _stampa(testo) -> None:
    print(testo, flush=True)


def versione_discord():
    """Versione di discord.py installata come tupla, per esempio (2, 7, 1); None se manca."""
    testo = None
    for nome in ("discord.py", "discord_py"):  # alcune versioni di Python normalizzano il nome diversamente
        try:
            testo = importlib.metadata.version(nome)
            break
        except importlib.metadata.PackageNotFoundError:
            continue
    if testo is None:
        return None
    numeri = []
    for pezzo in testo.split("."):
        trovato = re.match(r"\d+", pezzo)
        if not trovato:
            break
        numeri.append(int(trovato.group()))
    return tuple(numeri) or None


def dipendenze_ok() -> bool:
    versione = versione_discord()
    if versione is None:
        return False
    return VERSIONE_MINIMA <= versione[:2] < VERSIONE_TROPPO_NUOVA


def comando_pip(richieste=None, cartella=None) -> list:
    """Il comando che installa discord.py (e quel che serve) dentro la cartella .librerie."""
    richieste = RICHIESTE if richieste is None else Path(richieste)
    cartella = LIBRERIE if cartella is None else Path(cartella)
    cosa = ["-r", str(richieste)] if richieste.exists() else [SPEC_BASE]
    base = [sys.executable, "-m", "pip", "install", "-q", "--disable-pip-version-check", "--upgrade"]
    return base + ["--target", str(cartella)] + cosa


def _aggiungi_librerie() -> None:
    percorso = str(LIBRERIE)
    if LIBRERIE.is_dir() and percorso not in sys.path:
        sys.path.insert(0, percorso)
    importlib.invalidate_caches()


def _non_riuscito(scrivi) -> None:
    scrivi("Non riesco a installare discord.py da solo.")
    scrivi("Nelle impostazioni del server cerca «Additional Python Packages» (scheda Startup)")
    scrivi("e scrivi: discord.py   Poi premi Start di nuovo.")
    raise SystemExit(1)


def assicura_dipendenze(scrivi=_stampa, esegui=subprocess.call) -> None:
    """Se discord.py manca lo installa; se non ci riesce spiega cosa fare ed esce."""
    _aggiungi_librerie()
    if dipendenze_ok():
        return
    scrivi("Installo le librerie del bot (la prima volta ci vuole circa un minuto)...")
    os.environ.setdefault("PIP_ROOT_USER_ACTION", "ignore")  # niente avvisi che confondono nel pannello
    try:
        codice = esegui(comando_pip())
    except OSError:
        codice = 1
    _aggiungi_librerie()
    if codice != 0 or not dipendenze_ok():
        _non_riuscito(scrivi)
    scrivi("Librerie installate.")
