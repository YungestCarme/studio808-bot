"""Aiuti per lavorare con i server Discord: staff, canali e permessi."""

import discord

from . import config
from .logic import normalizza, trova_canale

NOMI_PERMESSI = {
    "view_channel": "Visualizza canale",
    "send_messages": "Invia messaggi",
    "embed_links": "Incorpora link",
    "attach_files": "Allega file",
    "add_reactions": "Aggiungi reazioni",
    "read_message_history": "Leggi la cronologia dei messaggi",
    "create_public_threads": "Crea thread pubblici",
    "send_messages_in_threads": "Invia messaggi nei thread",
}

_BASE = ("view_channel", "send_messages", "embed_links", "add_reactions", "read_message_history")
_CERCO = _BASE + ("create_public_threads", "send_messages_in_threads")

# Cosa deve poter fare il bot in ciascun canale
PERMESSI_PER_CANALE = {
    "beat-battle": _BASE + ("attach_files",),
    "presentazioni": _BASE,
    "nuove-uscite": _BASE,
    "social-post": _BASE,
    "beat-showcase": _BASE,
    "cerco-cantante": _CERCO,
    "cerco-producer": _CERCO,
    "cerco-strumentista": _CERCO,
    "mix-master": _CERCO,
}


# Cosa deve poter fare il bot nei canali facoltativi (feedback, vendita)
PERMESSI_FACOLTATIVI = {
    "feedback-beat": _CERCO + ("attach_files",),
    "feedback-producer": _CERCO + ("attach_files",),
    "feedback-voce": _CERCO + ("attach_files",),
    "vendita": _CERCO + ("attach_files",),
}


async def rispondi(interaction, testo: str, **kwargs):
    """Risponde in privato (visibile solo a chi ha usato il comando)."""
    if interaction.response.is_done():
        await interaction.followup.send(testo, ephemeral=True, **kwargs)
    else:
        await interaction.response.send_message(testo, ephemeral=True, **kwargs)


def e_staff(utente) -> bool:
    """Staff = amministratori, chi gestisce il server o i messaggi, o chi ha un ruolo staff."""
    perms = getattr(utente, "guild_permissions", None)
    if perms is not None and (perms.administrator or perms.manage_guild or perms.manage_messages):
        return True
    return any(r.name in config.RUOLI_STAFF for r in getattr(utente, "roles", []))


def canale_per_chiave(guild, chiave: str):
    """Trova nel server il canale di testo che corrisponde alla chiave (vedi config.CANALI)."""
    return trova_canale(guild.text_channels, config.CANALI[chiave])


def canali_del_server(guild):
    """Canali di testo e forum (per discord.py i forum non sono canali di testo)."""
    return list(guild.text_channels) + list(getattr(guild, "forums", None) or [])


def e_forum(canale) -> bool:
    """Un forum non si scrive con send(): ogni messaggio è un nuovo post."""
    return getattr(canale, "type", None) == discord.ChannelType.forum


def _cerca_pezzo(canali, pezzo: str):
    if pezzo.startswith("="):
        voluto = normalizza(pezzo[1:])
        return next((c for c in canali if voluto and normalizza(c.name) == voluto), None)
    return trova_canale(canali, pezzo)


def descrivi_pezzo(pezzo: str) -> str:
    return f"«{pezzo[1:]}» (nome esatto)" if pezzo.startswith("=") else f"«{pezzo}»"


def canale_facoltativo(guild, chiave: str):
    """Il canale facoltativo (vedi config.CANALI_FACOLTATIVI) o None se nel server non c'è."""
    canali = canali_del_server(guild)
    for pezzo in config.CANALI_FACOLTATIVI[chiave]:
        canale = _cerca_pezzo(canali, pezzo)
        if canale is not None:
            return canale
    return None


def canale_o_corrente(interaction, chiave: str):
    """Il canale facoltativo se esiste, altrimenti il canale in cui è stato scritto il comando."""
    return canale_facoltativo(interaction.guild, chiave) or interaction.channel


def canale_comandi(guild):
    """Il canale dove i membri usano i comandi (es. #comandi-bot), se esiste."""
    return trova_canale(guild.text_channels, config.CANALE_COMANDI)


def menzione_canale_comandi(guild):
    canale = canale_comandi(guild)
    return canale.mention if canale is not None else None


def controlla_comandi(guild):
    """(canale, i membri possono usare i comandi lì?). Canale None se non esiste."""
    canale = canale_comandi(guild)
    if canale is None:
        return None, False
    return canale, bool(canale.permissions_for(guild.default_role).use_application_commands)


def permessi_mancanti(permessi, richiesti):
    """Nomi (in italiano) dei permessi richiesti che mancano."""
    return [NOMI_PERMESSI[p] for p in richiesti if not getattr(permessi, p)]


def controlla_facoltativi(guild):
    """Per ogni canale facoltativo: (chiave, canale o None, permessi mancanti)."""
    risultato = []
    for chiave in config.CANALI_FACOLTATIVI:
        canale = canale_facoltativo(guild, chiave)
        if canale is None:
            risultato.append((chiave, None, []))
            continue
        mancanti = permessi_mancanti(canale.permissions_for(guild.me), PERMESSI_FACOLTATIVI[chiave])
        risultato.append((chiave, canale, mancanti))
    return risultato


def controlla_server(guild):
    """Per ogni canale usato dal bot: (chiave, canale o None, permessi mancanti)."""
    risultato = []
    for chiave in config.CANALI:
        canale = canale_per_chiave(guild, chiave)
        if canale is None:
            risultato.append((chiave, None, []))
            continue
        mancanti = permessi_mancanti(canale.permissions_for(guild.me), PERMESSI_PER_CANALE[chiave])
        risultato.append((chiave, canale, mancanti))
    return risultato
