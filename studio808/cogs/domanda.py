"""Domanda del giorno: ogni giorno il bot lancia una domanda sulla musica nel canale scelto dallo staff."""

import logging
import time

import discord
from discord import app_commands
from discord.ext import commands, tasks

from .. import calcoli, config
from ..contenuti import DOMANDE_GIORNO, scegli_indice
from ..utilita import e_staff, permessi_mancanti, rispondi

log = logging.getLogger("studio808.domanda")

PERMESSI_DOMANDA = ("view_channel", "send_messages", "embed_links", "add_reactions", "read_message_history")
EMOJI_SCELTE = ("1️⃣", "2️⃣")

# Chiavi nell'archivio (tabella impostazioni)
K_ATTIVA = "domanda_attiva"
K_CANALE = "domanda_canale"
K_ORA = "domanda_ora"
K_ULTIMO = "domanda_ultimo_giorno"
K_USATE = "domanda_usate"


def costruisci_domanda(domanda) -> discord.Embed:
    descrizione = f"**{domanda.testo}**"
    if domanda.scelte:
        descrizione += "\n\n" + "\n".join(f"{emoji} {scelta}" for emoji, scelta in zip(EMOJI_SCELTE, domanda.scelte))
        piede = "Vota con le reazioni e raccontaci perché · Studio 808"
    else:
        piede = "Rispondi qui sotto: ci piace leggerti! · Studio 808"
    e = discord.Embed(title="💬 Domanda del giorno", description=descrizione, color=config.COLORE)
    e.set_footer(text=piede)
    return e


def ora_giusta(adesso: float, ora_scelta: int, finestra_ore: int = config.FINESTRA_DOMANDA_ORE):
    """(è il momento di pubblicare?, giorno di oggi in Italia). Vale da `ora_scelta` e per le ore successive,
    ma non oltre la mezzanotte (così dopo un riavvio la domanda parte comunque, ma non il giorno dopo)."""
    locale = calcoli.ora_roma(adesso)
    trascorsi = locale.hour * 60 + locale.minute - ora_scelta * 60
    return 0 <= trascorsi < finestra_ore * 60, locale.date().isoformat()


class DomandaCog(commands.Cog):
    gestione = app_commands.Group(
        name="domanda-gestione",
        description="Gestisci la domanda del giorno (solo staff)",
        guild_only=True,
        default_permissions=discord.Permissions(manage_messages=True),
    )

    def __init__(self, bot):
        self.bot = bot
        self.db = bot.db

    async def cog_load(self):
        self.controllo.start()

    async def cog_unload(self):
        self.controllo.cancel()

    # ---------------------------------------------------------- staff

    async def _solo_staff(self, interaction) -> bool:
        if e_staff(interaction.user):
            return True
        await rispondi(interaction, "Questo comando è solo per lo staff.")
        return False

    @gestione.command(name="imposta", description="Scegli il canale e l'ora (italiana) della domanda del giorno")
    @app_commands.describe(canale="Dove pubblicare la domanda", ora="A che ora (0-23, ora italiana). Se non scrivi nulla: le 18")
    async def imposta(
        self,
        interaction: discord.Interaction,
        canale: discord.TextChannel,
        ora: app_commands.Range[int, 0, 23] = config.ORA_DOMANDA,
    ):
        if not await self._solo_staff(interaction):
            return
        mancanti = permessi_mancanti(canale.permissions_for(interaction.guild.me), PERMESSI_DOMANDA)
        if mancanti:
            await rispondi(interaction, f"Il bot non ha tutti i permessi in {canale.mention}: manca {', '.join(mancanti)}.")
            return
        self.db.scrivi_impostazione(K_CANALE, canale.id)
        self.db.scrivi_impostazione(K_ORA, ora)
        self.db.scrivi_impostazione(K_ATTIVA, 1)
        await rispondi(
            interaction,
            f"Fatto! Ogni giorno alle **{ora:02d}:00** (ora italiana) pubblico una domanda in {canale.mention}. "
            "Per provarne una subito usa `/domanda-gestione invia-ora`.",
        )

    @gestione.command(name="stato", description="Guarda come è impostata la domanda del giorno")
    async def stato(self, interaction: discord.Interaction):
        if not await self._solo_staff(interaction):
            return
        await rispondi(interaction, self.testo_stato())

    @gestione.command(name="spegni", description="Ferma la domanda del giorno")
    async def spegni(self, interaction: discord.Interaction):
        if not await self._solo_staff(interaction):
            return
        self.db.scrivi_impostazione(K_ATTIVA, 0)
        await rispondi(interaction, "Domanda del giorno spenta. Per riaccenderla usa `/domanda-gestione imposta`.")

    @gestione.command(name="invia-ora", description="Pubblica subito una domanda nel canale scelto")
    async def invia_ora(self, interaction: discord.Interaction):
        if not await self._solo_staff(interaction):
            return
        canale_id = self.db.leggi_impostazione(K_CANALE)
        if canale_id is None:
            await rispondi(interaction, "Prima scegli il canale con `/domanda-gestione imposta`.")
            return
        await interaction.response.defer(ephemeral=True)
        errore = await self.pubblica(int(canale_id))
        if errore:
            await rispondi(interaction, errore)
            return
        await rispondi(interaction, "Fatto, domanda pubblicata! La domanda automatica di oggi resta com'era.")

    def testo_stato(self) -> str:
        canale_id = self.db.leggi_impostazione(K_CANALE)
        if canale_id is None:
            return "La domanda del giorno non è ancora impostata: usa `/domanda-gestione imposta`."
        acceso = self.db.leggi_impostazione(K_ATTIVA) == "1"
        ora = int(self.db.leggi_impostazione(K_ORA, config.ORA_DOMANDA))
        ultimo = self.db.leggi_impostazione(K_ULTIMO)
        usate = len(self.db.leggi_lista(K_USATE))
        return (
            f"{'🟢 Accesa' if acceso else '⚪ Spenta'} · canale <#{canale_id}> · ogni giorno alle {ora:02d}:00 (ora italiana)\n"
            f"Ultima domanda automatica: {ultimo or 'ancora nessuna'}\n"
            f"Domande usate finora: {usate} su {len(DOMANDE_GIORNO)} (poi si ricomincia)."
        )

    # ------------------------------------------------------- pubblicazione

    async def _canale(self, channel_id):
        canale = self.bot.get_channel(channel_id)
        if canale is None:
            try:
                canale = await self.bot.fetch_channel(channel_id)
            except (discord.NotFound, discord.Forbidden):
                return None
        return canale

    async def pubblica(self, channel_id):
        """Pubblica una domanda. Restituisce un messaggio d'errore, oppure None se è andato tutto bene."""
        canale = await self._canale(channel_id)
        if canale is None:
            return "Non trovo più il canale scelto: impostalo di nuovo con `/domanda-gestione imposta`."
        if permessi_mancanti(canale.permissions_for(canale.guild.me), PERMESSI_DOMANDA):
            return f"Il bot non può scrivere in {canale.mention}: controlla i permessi (`/bot-controllo`)."
        indice, usate = scegli_indice(len(DOMANDE_GIORNO), self.db.leggi_lista(K_USATE))
        domanda = DOMANDE_GIORNO[indice]
        try:
            messaggio = await canale.send(embed=costruisci_domanda(domanda))
        except discord.HTTPException:
            log.exception("Invio della domanda del giorno non riuscito")
            return "Discord ha rifiutato il messaggio. Riprova tra poco."
        self.db.scrivi_lista(K_USATE, usate)
        for emoji in EMOJI_SCELTE[: len(domanda.scelte)]:
            try:
                await messaggio.add_reaction(emoji)
            except discord.HTTPException:
                break
        return None

    async def controlla(self, adesso: float):
        """Se è l'ora (e oggi non l'ho già fatto), pubblica la domanda del giorno."""
        if self.db.leggi_impostazione(K_ATTIVA) != "1":
            return
        canale_id = self.db.leggi_impostazione(K_CANALE)
        if canale_id is None:
            return
        ora = int(self.db.leggi_impostazione(K_ORA, config.ORA_DOMANDA))
        giusta, oggi = ora_giusta(adesso, ora)
        if not giusta or self.db.leggi_impostazione(K_ULTIMO) == oggi:
            return
        # segno il giorno prima: se qualcosa va storto non riprovo ogni minuto, riprovo domani
        self.db.scrivi_impostazione(K_ULTIMO, oggi)
        errore = await self.pubblica(int(canale_id))
        if errore:
            log.warning("Domanda del giorno non pubblicata: %s", errore)

    @tasks.loop(seconds=60)
    async def controllo(self):
        try:
            await self.controlla(time.time())
        except Exception:
            log.exception("Errore nel controllo della domanda del giorno")

    @controllo.before_loop
    async def prima_del_controllo(self):
        await self.bot.wait_until_ready()


async def setup(bot):
    await bot.add_cog(DomandaCog(bot))
