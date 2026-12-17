"""Piccole funzioni di aiuto senza Discord dentro (facili da testare)."""

import os
import re
from urllib.parse import urlparse

ESTENSIONI_AUDIO = {".mp3", ".wav", ".ogg", ".flac", ".m4a", ".aac", ".opus"}

_INVITO = re.compile(r"(discord\.gg|discord(?:app)?\.com/invite)/", re.IGNORECASE)


def normalizza(testo: str) -> str:
    """Tiene solo lettere e numeri, in minuscolo: '🥁・Beat-Battle' -> 'beatbattle'."""
    return "".join(c for c in (testo or "").lower() if c.isalnum())


def trova_canale(canali, chiave: str):
    """Cerca tra i canali quello il cui nome corrisponde (o contiene) la chiave."""
    voluto = normalizza(chiave)
    if not voluto:
        return None
    contiene = None
    for canale in canali:
        nome = normalizza(canale.name)
        if nome == voluto:
            return canale
        if contiene is None and voluto in nome:
            contiene = canale
    return contiene


def valida_url(testo, max_len: int = 300):
    """Restituisce l'URL pulito se sembra valido (http/https), altrimenti None."""
    if not testo:
        return None
    t = testo.strip()
    if t.startswith("<") and t.endswith(">"):
        t = t[1:-1].strip()
    if not t or len(t) > max_len or re.search(r"\s", t):
        return None
    try:
        p = urlparse(t)
    except ValueError:
        return None
    if p.scheme not in ("http", "https"):
        return None
    if not p.netloc or "." not in p.netloc:
        return None
    return t


def valida_https(testo, max_len: int = 300):
    """Come valida_url, ma accetta solo link che iniziano con https://."""
    url = valida_url(testo, max_len)
    if url is None or not url.lower().startswith("https://"):
        return None
    return url


_HOST_INSTAGRAM = ("instagram.com", "www.instagram.com", "m.instagram.com")
_TIPI_POST_INSTAGRAM = {"p": "p", "reel": "reel", "reels": "reel", "tv": "tv"}
_CODICE_INSTAGRAM = re.compile(r"[A-Za-z0-9_-]{5,40}")
_PROFILO_INSTAGRAM = re.compile(r"[A-Za-z0-9._]{1,30}")


def valida_post_instagram(testo):
    """Il link pulito di un post, reel o video di Instagram, oppure None se non lo è.

    Accetta anche i link copiati con «Condividi» (/nome/p/CODICE, /share/reel/CODICE) e toglie tutto
    quello che viene dopo il codice (?igsh=... e simili sono codici di tracciamento personali).
    Un link al profilo, alle storie o di un altro sito non va bene.
    """
    url = valida_https(testo)
    if url is None:
        return None
    try:
        p = urlparse(url)
        porta = p.port
    except ValueError:
        return None
    if (p.hostname or "").lower() not in _HOST_INSTAGRAM or p.username or p.password or porta not in (None, 443):
        return None
    parti = [s for s in p.path.split("/") if s]
    if len(parti) >= 2 and parti[0].lower() in _TIPI_POST_INSTAGRAM:
        prefisso, tipo, codice = None, parti[0].lower(), parti[1]
    elif len(parti) >= 3 and parti[1].lower() in _TIPI_POST_INSTAGRAM:
        prefisso, tipo, codice = parti[0], parti[1].lower(), parti[2]
        if prefisso.lower() != "share" and not _PROFILO_INSTAGRAM.fullmatch(prefisso):
            return None
    else:
        return None
    if not _CODICE_INSTAGRAM.fullmatch(codice):
        return None
    tipo = _TIPI_POST_INSTAGRAM[tipo]
    if prefisso is not None and prefisso.lower() == "share":
        return f"https://www.instagram.com/share/{tipo}/{codice}/"
    return f"https://www.instagram.com/{tipo}/{codice}/"


def contiene_invito(*testi) -> bool:
    """True se uno dei testi contiene un invito ad un altro server Discord."""
    return any(t and _INVITO.search(t) for t in testi)


def e_audio(nome_file, content_type) -> bool:
    """True se il file allegato sembra un file audio."""
    if content_type and content_type.lower().startswith("audio/"):
        return True
    if not nome_file:
        return False
    return os.path.splitext(nome_file.lower())[1] in ESTENSIONI_AUDIO


_DA_ESCAPARE = re.compile(r"([\\*_~`|>#<\[\]()])")


def escapa_markdown(testo) -> str:
    """Rende innocuo il testo scritto dagli utenti (niente grassetti, link nascosti o menzioni finte)."""
    return _DA_ESCAPARE.sub(r"\\\1", testo or "")


def tronca(testo, n: int) -> str:
    """Accorcia il testo a n caratteri aggiungendo '…' se serve."""
    testo = (testo or "").strip()
    if len(testo) <= n:
        return testo
    return testo[: n - 1].rstrip() + "…"


def graduatoria(voti: dict):
    """Ordina {utente: voti} dal più votato. A pari voti stessa posizione (1, 1, 3...).

    A pari voti resta l'ordine di arrivo del dizionario.
    Restituisce una lista di (utente, voti, posizione).
    """
    ordinati = sorted(voti.items(), key=lambda kv: -kv[1])
    risultato = []
    posizione = 0
    precedente = None
    for i, (utente, n) in enumerate(ordinati, start=1):
        if n != precedente:
            posizione = i
            precedente = n
        risultato.append((utente, n, posizione))
    return risultato


def link_messaggio(guild_id: int, channel_id: int, message_id: int) -> str:
    return f"https://discord.com/channels/{guild_id}/{channel_id}/{message_id}"


def decimale(valore: float, cifre: int = 1) -> str:
    """Numero con la virgola, come si scrive in italiano."""
    return f"{valore:.{cifre}f}".replace(".", ",")


def durata_leggibile(secondi: float) -> str:
    s = int(max(0, secondi))
    if s < 60:
        return "1 secondo" if s == 1 else f"{s} secondi"
    minuti = s // 60
    if minuti < 60:
        return "1 minuto" if minuti == 1 else f"{minuti} minuti"
    ore, minuti = divmod(minuti, 60)
    parti = ["1 ora" if ore == 1 else f"{ore} ore"]
    if minuti:
        parti.append("1 minuto" if minuti == 1 else f"{minuti} minuti")
    return " e ".join(parti)
