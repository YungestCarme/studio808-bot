"""Avvio del bot: collegamento a Discord, comandi e messaggi d'errore."""

import logging
import os
import sys
import time
from logging.handlers import RotatingFileHandler

import aiohttp
import discord
from discord import app_commands
from discord.ext import commands

from . import __version__, config
from .db import Database
from .token_store import dimentica_token, ottieni_token
from .utilita import rispondi

log = logging.getLogger("studio808")

ESTENSIONI = (
    "studio808.cogs.sfida",
    "studio808.cogs.strumenti",
    "studio808.cogs.schede",
    "studio808.cogs.producer",
    "studio808.cogs.community",
    "studio808.cogs.domanda",
    "studio808.cogs.beat",
    "studio808.cogs.quiz",
    "studio808.cogs.uscite",
    "studio808.cogs.social",
    "studio808.cogs.beat_settimana",
    "studio808.cogs.gestione",
)

# Su un host remoto (nessuno davanti allo schermo) il bot riprova da solo se la rete salta.
TENTATIVI_HOST = 30
ATTESA_HOST = 20  # secondi: cresce a ogni tentativo, fino a un massimo
ATTESA_MASSIMA = 300


def link_invito(application_id) -> str:
    return discord.utils.oauth_url(
        application_id, permissions=config.PERMESSI_BOT, scopes=("bot", "applications.commands")
    )


class Studio808Bot(commands.Bot):
    def __init__(self, db, interattivo=True):
        super().__init__(
            command_prefix=commands.when_mentioned,
            intents=discord.Intents.default(),
            help_command=None,
            allowed_mentions=discord.AllowedMentions.none(),
            activity=discord.Activity(type=discord.ActivityType.listening, name="i vostri beat"),
        )
        self.db = db
        self.interattivo = interattivo
        self._sincronizzati = set()
        self.tree.error(self.errore_comando)

    async def setup_hook(self):
        for estensione in ESTENSIONI:
            await self.load_extension(estensione)

    async def sincronizza(self, guild) -> int:
        """Aggiorna i comandi nel server (così compaiono subito scrivendo /)."""
        try:
            self.tree.copy_global_to(guild=guild)
            comandi = await self.tree.sync(guild=guild)
        except discord.Forbidden:
            print(f"! Non riesco ad aggiornare i comandi in «{guild.name}».")
            print(f"  Il bot è stato aggiunto senza il permesso dei comandi: riaggiungilo con il link in {config.INVITO_PATH.name}.")
            return 0
        except discord.HTTPException:
            log.exception("Aggiornamento dei comandi non riuscito")
            return 0
        self._sincronizzati.add(guild.id)
        return len(comandi)

    async def on_ready(self):
        invito = link_invito(self.application_id)
        try:
            config.INVITO_PATH.parent.mkdir(parents=True, exist_ok=True)
            config.INVITO_PATH.write_text(invito + "\n", encoding="utf-8")
        except OSError:
            pass
        print(f"Connesso come {self.user}.")
        if not self.guilds:
            print("")
            print("Il bot non è ancora in nessun server. Apri questo link nel browser per aggiungerlo:")
            print(invito)
            print("")
        for guild in self.guilds:
            if guild.id in self._sincronizzati:
                continue
            n = await self.sincronizza(guild)
            if n:
                print(f"Server «{guild.name}»: {n} comandi pronti.")
        if self.interattivo:
            print("Il bot è acceso! Lascia aperta questa finestra: se la chiudi, il bot si spegne.")
        else:
            print("Il bot è acceso.")

    async def on_guild_join(self, guild):
        n = await self.sincronizza(guild)
        print(f"Aggiunto al server «{guild.name}»: {n} comandi pronti.")

    async def errore_comando(self, interaction: discord.Interaction, errore: app_commands.AppCommandError):
        if isinstance(errore, (app_commands.MissingPermissions, app_commands.CheckFailure)):
            testo = "Questo comando è solo per lo staff."
        else:
            nome = interaction.command.qualified_name if interaction.command else "?"
            log.error("Errore nel comando /%s", nome, exc_info=errore)
            testo = "Ops, qualcosa non ha funzionato. Riprova tra poco; se succede ancora avvisa lo staff. 🙏"
        try:
            await rispondi(interaction, testo)
        except discord.HTTPException:
            pass


class _SenzaAvvisiVoce(logging.Filter):
    """Il bot non usa la voce: nascondo gli avvisi di discord.py che confonderebbero."""

    def filter(self, record):
        return "voice will NOT be supported" not in record.getMessage()


def configura_log():
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    formato = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s", "%d/%m %H:%M:%S")
    radice = logging.getLogger()
    radice.setLevel(logging.INFO)
    for gestore in list(radice.handlers):
        radice.removeHandler(gestore)
    console = logging.StreamHandler()
    console.setLevel(logging.WARNING)
    console.setFormatter(formato)
    console.addFilter(_SenzaAvvisiVoce())
    file = RotatingFileHandler(config.LOG_PATH, maxBytes=500_000, backupCount=2, encoding="utf-8")
    file.setFormatter(formato)
    radice.addHandler(console)
    radice.addHandler(file)
    logging.getLogger("discord").setLevel(logging.WARNING)


def esegui_bot(token, interattivo, crea_bot=None, dormi=None) -> int:
    """Fa partire il bot. Sul PC si ferma al primo problema; su un host riprova da solo."""
    crea_bot = crea_bot or Studio808Bot
    dormi = dormi or time.sleep
    db = Database(config.DB_PATH)
    tentativi = 1 if interattivo else TENTATIVI_HOST
    for numero in range(1, tentativi + 1):
        bot = crea_bot(db, interattivo=interattivo)
        try:
            bot.run(token, log_handler=None)
        except discord.LoginFailure:
            print("")
            if interattivo:
                print("Discord non accetta questo token. Probabilmente è sbagliato o è stato resettato.")
                print("Ho cancellato quello salvato: rilancia avvia.bat e incolla il token nuovo")
                print("(sul sito per sviluppatori: la tua applicazione -> Bot -> Reset Token).")
                dimentica_token(config.ENV_PATH)
            else:
                print("Discord non accetta il token messo in DISCORD_TOKEN: è sbagliato o è stato resettato.")
                print("Sul sito per sviluppatori: la tua applicazione -> Bot -> Reset Token.")
                print("Incolla il token nuovo nella variabile DISCORD_TOKEN e premi Start di nuovo.")
            return 1
        except (aiohttp.ClientError, OSError):
            log.info("Non riesco a collegarmi a Discord", exc_info=True)  # i dettagli vanno solo in data/bot.log
            motivo = "non riesco a collegarmi a Discord"
        except Exception:
            if interattivo:
                raise
            log.exception("Il bot si è fermato per un errore")
            motivo = "il bot si è fermato per un errore, i dettagli sono in data/bot.log"
        else:
            print("Bot spento. A presto! 👋")
            return 0

        if numero >= tentativi:
            print("")
            if interattivo:
                print("Non riesco a collegarmi a Discord. Controlla che il PC sia connesso a internet e riprova.")
            else:
                print(f"Ho provato {tentativi} volte e non ha funzionato ({motivo}). Premi Start per riprovare.")
            return 1
        attesa = min(ATTESA_HOST * numero, ATTESA_MASSIMA)
        print(f"Collegamento non riuscito ({motivo}). Riprovo tra {attesa} secondi...")
        dormi(attesa)
    return 1


def main() -> int:
    for flusso in (sys.stdout, sys.stderr):
        try:
            # a righe: sul pannello di un host le scritte compaiono subito
            flusso.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
        except (AttributeError, ValueError):
            pass
    configura_log()
    print(f"=== Studio 808 Bot v{__version__} ===")

    # start.py (host remoto) imposta STUDIO808_HOST: lì nessuno può rispondere a una domanda
    # e il pannello simula un terminale, quindi isatty() da solo non basta.
    interattivo = bool(sys.stdin) and sys.stdin.isatty() and not os.environ.get("STUDIO808_HOST")
    token = ottieni_token(config.ENV_PATH, interattivo=interattivo)
    if not token:
        if interattivo:
            print("Senza il token del bot non posso partire. Rilancia avvia.bat e incolla il token.")
        else:
            print("Manca il token del bot. Nelle impostazioni del server, tra le variabili")
            print("(Environment Variables), aggiungi DISCORD_TOKEN con il token del bot e premi Start di nuovo.")
        return 1
    return esegui_bot(token, interattivo)
