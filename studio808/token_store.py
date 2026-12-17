"""Gestione del token del bot.

Il token è la "password" del bot: vive solo nel file .env di questa cartella,
lo scrive il programma quando lo incolli tu la prima volta. Non va mai
condiviso né mostrato in streaming.
"""

import getpass
import os
import re
from pathlib import Path

CHIAVE = "DISCORD_TOKEN"
_FORMA = re.compile(r"^[\w\-]{15,}\.[\w\-]{4,}\.[\w\-]{20,}$")


def pulisci_token(testo) -> str:
    """Toglie spazi, virgolette e prefissi messi per sbaglio (Bot ..., DISCORD_TOKEN=...)."""
    t = (testo or "").strip()
    if t.upper().startswith(CHIAVE + "="):
        t = t.split("=", 1)[1].strip()
    if t.lower().startswith("bot "):
        t = t[4:].strip()
    return t.strip("\"'` ")


def sembra_token(testo) -> bool:
    return bool(_FORMA.match(testo or ""))


def leggi_env(percorso) -> dict:
    percorso = Path(percorso)
    valori = {}
    if not percorso.exists():
        return valori
    for riga in percorso.read_text(encoding="utf-8-sig").splitlines():
        riga = riga.strip()
        if not riga or riga.startswith("#") or "=" not in riga:
            continue
        chiave, valore = riga.split("=", 1)
        valori[chiave.strip()] = valore.strip().strip("\"'")
    return valori


def carica_token(percorso, ambiente=None):
    """Cerca il token nella variabile d'ambiente DISCORD_TOKEN o nel file .env."""
    ambiente = os.environ if ambiente is None else ambiente
    t = pulisci_token(ambiente.get(CHIAVE, ""))
    if t:
        return t
    t = pulisci_token(leggi_env(percorso).get(CHIAVE, ""))
    return t or None


def salva_token(percorso, token) -> None:
    percorso = Path(percorso)
    altre = [
        riga
        for riga in (percorso.read_text(encoding="utf-8-sig").splitlines() if percorso.exists() else [])
        if not riga.strip().startswith(CHIAVE + "=")
    ]
    altre.append(f"{CHIAVE}={token}")
    percorso.write_text("\n".join(altre) + "\n", encoding="utf-8")
    try:
        percorso.chmod(0o600)
    except OSError:
        pass


def dimentica_token(percorso) -> None:
    percorso = Path(percorso)
    if not percorso.exists():
        return
    resto = [r for r in percorso.read_text(encoding="utf-8-sig").splitlines() if not r.strip().startswith(CHIAVE + "=")]
    if any(r.strip() for r in resto):
        percorso.write_text("\n".join(resto) + "\n", encoding="utf-8")
    else:
        percorso.unlink()


def chiedi_token(leggi=getpass.getpass, scrivi=print, tentativi: int = 3):
    """Chiede il token a voce (nascosto, così nessuno lo vede in streaming)."""
    scrivi("")
    scrivi("Incolla qui il token del bot e premi Invio.")
    scrivi("(Mentre incolli non vedrai nulla: è normale, serve a non mostrarlo a nessuno.)")
    for _ in range(tentativi):
        t = pulisci_token(leggi("Token: "))
        if sembra_token(t):
            return t
        scrivi("Questo non sembra un token del bot (è una riga lunga con due punti dentro). Riprova.")
    return None


def ottieni_token(percorso, interattivo: bool = True, leggi=getpass.getpass, scrivi=print):
    """Restituisce il token: lo cerca, se manca lo chiede e lo salva."""
    t = carica_token(percorso)
    if t:
        return t
    if not interattivo:
        return None
    t = chiedi_token(leggi=leggi, scrivi=scrivi)
    if t:
        salva_token(percorso, t)
        scrivi("Token salvato. La prossima volta non te lo chiedo più.")
    return t
