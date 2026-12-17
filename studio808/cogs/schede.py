"""Schede guidate: /presentati, /uscita e /cerco (moduli da compilare)."""

import logging
import time

import discord
from discord import app_commands, ui
from discord.ext import commands

from .. import config
from ..logic import contiene_invito, tronca, valida_url
from ..utilita import canale_per_chiave, e_staff, permessi_mancanti, rispondi

log = logging.getLogger("studio808.schede")

TIPI_SCELTI = [
    app_commands.Choice(name="Cantante", value="cantante"),
    app_commands.Choice(name="Producer", value="producer"),
    app_commands.Choice(name="Strumentista", value="strumentista"),
    app_commands.Choice(name="Mix/Mastering", value="mix-master"),
]

PERMESSI_SCHEDA = ("view_channel", "send_messages", "embed_links", "add_reactions", "read_message_history")


# ----------------------------------------------------------------------------
# Le schede (embed)
# ----------------------------------------------------------------------------


def scheda_presentazione(utente, nome, ruolo, generi, strumenti, link) -> discord.Embed:
    e = discord.Embed(title=f"👋 {tronca(nome, 60)}", description=tronca(ruolo, 200), color=config.COLORE)
    e.set_author(name=utente.display_name, icon_url=utente.display_avatar.url)
    e.set_thumbnail(url=utente.display_avatar.url)
    if generi:
        e.add_field(name="🎼 Generi", value=tronca(generi, 200), inline=True)
    if strumenti:
        e.add_field(name="🎛️ DAW e strumenti", value=tronca(strumenti, 200), inline=True)
    if link:
        e.add_field(name="🔗 La mia musica", value=link, inline=False)
    e.set_footer(text="Benvenuto/a in Studio 808!")
    return e


def scheda_uscita(utente, titolo, link, genere, descrizione, copertina) -> discord.Embed:
    e = discord.Embed(title=tronca(titolo, 200), url=link, color=config.COLORE)
    if descrizione:
        e.description = tronca(descrizione, 600)
    e.set_author(name=utente.display_name, icon_url=utente.display_avatar.url)
    if genere:
        e.add_field(name="🎼 Genere", value=tronca(genere, 100), inline=True)
    e.add_field(name="🎧 Ascolta", value=f"[Apri il link]({link})", inline=True)
    if copertina:
        e.set_image(url=copertina)
    e.set_footer(text="Nuova uscita · Studio 808")
    return e


def scheda_cerco(utente, tipo, titolo, descrizione, genere, compenso, contatto) -> discord.Embed:
    nome_tipo, emoji, _ = config.TIPI_CERCO[tipo]
    e = discord.Embed(
        title=f"{emoji} Cerco {nome_tipo}",
        description=f"**{tronca(titolo, 100)}**\n\n{tronca(descrizione, 1500)}",
        color=config.COLORE,
    )
    e.set_author(name=utente.display_name, icon_url=utente.display_avatar.url)
    if genere:
        e.add_field(name="🎼 Genere e riferimenti", value=tronca(genere, 200), inline=False)
    if compenso:
        e.add_field(name="💸 Compenso", value=tronca(compenso, 200), inline=True)
    e.add_field(
        name="📩 Contatto",
        value=tronca(contatto, 200) if contatto else f"Rispondi nel thread qui sotto o scrivi a {utente.mention}",
        inline=True,
    )
    e.set_footer(text="Rispondi nel thread qui sotto · Studio 808")
    return e


async def pubblica_scheda(interaction, chiave_canale, embed, reazioni=(), permessi_extra=()):
    """Pubblica l'embed nel canale giusto. Restituisce (messaggio, errore)."""
    guild = interaction.guild
    canale = canale_per_chiave(guild, chiave_canale)
    if canale is None:
        log.warning("Canale non trovato per la chiave %s", chiave_canale)
        return None, "Non trovo il canale giusto per questa scheda. Avvisa lo staff (`/bot-controllo`)."
    mancanti = permessi_mancanti(canale.permissions_for(guild.me), PERMESSI_SCHEDA + tuple(permessi_extra))
    if mancanti:
        return None, f"Non posso scrivere in {canale.mention}. Avvisa lo staff (`/bot-controllo`)."
    try:
        messaggio = await canale.send(embed=embed)
    except discord.HTTPException:
        log.exception("Invio della scheda non riuscito")
        return None, "Discord ha rifiutato la scheda: controlla di aver scritto link validi e riprova."
    for emoji in reazioni:
        try:
            await messaggio.add_reaction(emoji)
        except discord.HTTPException:
            break
    return messaggio, None


def _valore(campo) -> str:
    return (campo.component.value or "").strip()


# ----------------------------------------------------------------------------
# I moduli da compilare
# ----------------------------------------------------------------------------


class PresentatiModal(ui.Modal, title="Presentati a Studio 808"):
    nome = ui.Label(text="Nome d'arte", component=ui.TextInput(max_length=40, placeholder="Il nome con cui firmi la musica"))
    ruolo = ui.Label(text="Cosa fai?", component=ui.TextInput(max_length=80, placeholder="Producer, beatmaker, cantante, DJ..."))
    generi = ui.Label(
        text="Che generi fai?",
        component=ui.TextInput(max_length=80, required=False, placeholder="Trap, hip hop, pop..."),
    )
    strumenti = ui.Label(
        text="DAW e strumenti",
        component=ui.TextInput(max_length=80, required=False, placeholder="Es. FL Studio, MPC, chitarra..."),
    )
    link = ui.Label(
        text="Link alla tua musica",
        description="Facoltativo: SoundCloud, YouTube, Spotify...",
        component=ui.TextInput(max_length=200, required=False, placeholder="https://..."),
    )

    def __init__(self, bot):
        super().__init__()
        self.bot = bot

    async def on_submit(self, interaction: discord.Interaction):
        nome, ruolo, generi, strumenti, link_testo = (
            _valore(self.nome), _valore(self.ruolo), _valore(self.generi), _valore(self.strumenti), _valore(self.link)
        )
        if contiene_invito(nome, ruolo, generi, strumenti, link_testo):
            await rispondi(interaction, "I link d'invito ad altri server non sono ammessi.")
            return
        link = valida_url(link_testo) if link_testo else None
        if link_testo and link is None:
            await rispondi(interaction, "Il link alla tua musica non sembra valido: deve iniziare con https://")
            return
        await interaction.response.defer(ephemeral=True)
        embed = scheda_presentazione(interaction.user, nome, ruolo, generi, strumenti, link)
        messaggio, errore = await pubblica_scheda(interaction, "presentazioni", embed, reazioni=("👋",))
        if errore:
            await rispondi(interaction, errore)
            return
        self.bot.db.segna_uso(interaction.user.id, "presentati")
        extra = ""
        if self.bot.db.profilo(interaction.user.id) is None:
            self.bot.db.salva_profilo(interaction.user.id, nome, ruolo, generi, strumenti, link or "")
            extra = " Ho salvato anche il tuo profilo (`/profilo vedi`): se non lo vuoi, cancellalo con `/profilo elimina`."
        await rispondi(interaction, f"Fatto! La tua presentazione è qui: {messaggio.jump_url}{extra}")

    async def on_error(self, interaction: discord.Interaction, error: Exception):
        log.error("Errore nel modulo /presentati", exc_info=error)
        await rispondi(interaction, "Ops, qualcosa non ha funzionato. Riprova tra poco. 🙏")


class UscitaModal(ui.Modal, title="Annuncia una nuova uscita"):
    titolo = ui.Label(text="Titolo del brano", component=ui.TextInput(max_length=100))
    link = ui.Label(
        text="Link per ascoltarlo",
        description="SoundCloud, YouTube, Spotify...",
        component=ui.TextInput(max_length=300, placeholder="https://..."),
    )
    genere = ui.Label(
        text="Genere",
        component=ui.TextInput(max_length=60, required=False, placeholder="Trap, hip hop, pop..."),
    )
    descrizione = ui.Label(
        text="Due righe su questa uscita",
        component=ui.TextInput(style=discord.TextStyle.paragraph, max_length=500, required=False),
    )
    copertina = ui.Label(
        text="Link alla copertina",
        description="Facoltativo: un link a un'immagine (.jpg o .png)",
        component=ui.TextInput(max_length=300, required=False, placeholder="https://..."),
    )

    def __init__(self, bot):
        super().__init__()
        self.bot = bot

    async def on_submit(self, interaction: discord.Interaction):
        titolo, link_testo, genere, descrizione, copertina_testo = (
            _valore(self.titolo), _valore(self.link), _valore(self.genere), _valore(self.descrizione), _valore(self.copertina)
        )
        if contiene_invito(titolo, link_testo, genere, descrizione):
            await rispondi(interaction, "I link d'invito ad altri server non sono ammessi.")
            return
        link = valida_url(link_testo)
        if link is None:
            await rispondi(interaction, "Il link per ascoltare il brano non sembra valido: deve iniziare con https://")
            return
        copertina = valida_url(copertina_testo) if copertina_testo else None
        if copertina_testo and copertina is None:
            await rispondi(interaction, "Il link della copertina non sembra valido: deve iniziare con https://")
            return
        await interaction.response.defer(ephemeral=True)
        embed = scheda_uscita(interaction.user, titolo, link, genere, descrizione, copertina)
        messaggio, errore = await pubblica_scheda(interaction, "nuove-uscite", embed, reazioni=("🔥", "👏"))
        if errore:
            await rispondi(interaction, errore)
            return
        self.bot.db.segna_uso(interaction.user.id, "uscita")
        await rispondi(interaction, f"Fatto! La tua uscita è online: {messaggio.jump_url}")

    async def on_error(self, interaction: discord.Interaction, error: Exception):
        log.error("Errore nel modulo /uscita", exc_info=error)
        await rispondi(interaction, "Ops, qualcosa non ha funzionato. Riprova tra poco. 🙏")


class CercoModal(ui.Modal, title="Cerco una collaborazione"):
    titolo = ui.Label(
        text="Titolo dell'annuncio",
        component=ui.TextInput(max_length=80, placeholder="Es. Cerco voce per un pezzo trap"),
    )
    descrizione = ui.Label(
        text="Cosa stai cercando?",
        component=ui.TextInput(
            style=discord.TextStyle.paragraph,
            max_length=800,
            placeholder="Racconta il progetto, lo stile e a che punto sei...",
        ),
    )
    genere = ui.Label(
        text="Genere e riferimenti",
        component=ui.TextInput(max_length=150, required=False, placeholder="Es. trap melodica"),
    )
    compenso = ui.Label(
        text="Compenso",
        description="Collaborazione gratuita, a percentuale o pagata?",
        component=ui.TextInput(max_length=100, required=False),
    )
    contatto = ui.Label(
        text="Come contattarti",
        description="Se lasci vuoto, ti si risponde nel thread",
        component=ui.TextInput(max_length=100, required=False),
    )

    def __init__(self, bot, tipo: str):
        super().__init__()
        self.bot = bot
        self.tipo = tipo

    async def on_submit(self, interaction: discord.Interaction):
        titolo, descrizione, genere, compenso, contatto = (
            _valore(self.titolo), _valore(self.descrizione), _valore(self.genere), _valore(self.compenso), _valore(self.contatto)
        )
        if contiene_invito(titolo, descrizione, genere, compenso, contatto):
            await rispondi(interaction, "I link d'invito ad altri server non sono ammessi.")
            return
        await interaction.response.defer(ephemeral=True)
        _, _, chiave_canale = config.TIPI_CERCO[self.tipo]
        embed = scheda_cerco(interaction.user, self.tipo, titolo, descrizione, genere, compenso, contatto)
        messaggio, errore = await pubblica_scheda(
            interaction, chiave_canale, embed, reazioni=("👀",),
            permessi_extra=("create_public_threads", "send_messages_in_threads"),
        )
        if errore:
            await rispondi(interaction, errore)
            return
        try:
            await messaggio.create_thread(name=f"💬 {tronca(titolo, 90)}", auto_archive_duration=1440)
        except discord.HTTPException:
            log.warning("Non riesco a creare il thread per le risposte")
        self.bot.db.segna_uso(interaction.user.id, "cerco")
        await rispondi(interaction, f"Fatto! Il tuo annuncio è online: {messaggio.jump_url}")

    async def on_error(self, interaction: discord.Interaction, error: Exception):
        log.error("Errore nel modulo /cerco", exc_info=error)
        await rispondi(interaction, "Ops, qualcosa non ha funzionato. Riprova tra poco. 🙏")


# ----------------------------------------------------------------------------
# I comandi
# ----------------------------------------------------------------------------


class SchedeCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    def _attesa(self, utente, tipo: str) -> int:
        if e_staff(utente):
            return 0
        return self.bot.db.secondi_di_attesa(utente.id, tipo, config.LIMITI[tipo])

    async def _blocca_se_presto(self, interaction, tipo: str) -> bool:
        attesa = self._attesa(interaction.user, tipo)
        if attesa:
            quando = int(time.time()) + attesa
            await rispondi(interaction, f"Hai già pubblicato da poco: potrai rifarlo <t:{quando}:R>.")
            return True
        return False

    @app_commands.command(name="presentati", description="Presentati alla community con una scheda")
    @app_commands.guild_only()
    async def presentati(self, interaction: discord.Interaction):
        if await self._blocca_se_presto(interaction, "presentati"):
            return
        await interaction.response.send_modal(PresentatiModal(self.bot))

    @app_commands.command(name="uscita", description="Annuncia una tua nuova uscita")
    @app_commands.guild_only()
    async def uscita(self, interaction: discord.Interaction):
        if await self._blocca_se_presto(interaction, "uscita"):
            return
        await interaction.response.send_modal(UscitaModal(self.bot))

    @app_commands.command(name="cerco", description="Cerca un cantante, un producer o una collaborazione")
    @app_commands.describe(tipo="Chi stai cercando?")
    @app_commands.choices(tipo=TIPI_SCELTI)
    @app_commands.guild_only()
    async def cerco(self, interaction: discord.Interaction, tipo: app_commands.Choice[str]):
        if await self._blocca_se_presto(interaction, "cerco"):
            return
        await interaction.response.send_modal(CercoModal(self.bot, tipo.value))


async def setup(bot):
    await bot.add_cog(SchedeCog(bot))
