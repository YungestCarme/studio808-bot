"""Community: /feedback (con voti), /profilo e /eventi."""

import logging
import time
from datetime import datetime, timezone

import discord
from discord import app_commands, ui
from discord.ext import commands

from .. import config
from ..logic import contiene_invito, e_audio, escapa_markdown, tronca, valida_https
from ..utilita import canale_facoltativo, e_staff, permessi_mancanti, rispondi

log = logging.getLogger("studio808.community")

PERMESSI_INVIO = ("view_channel", "send_messages", "embed_links", "read_message_history")
TIPI_FEEDBACK_SCELTE = [app_commands.Choice(name=nome, value=chiave) for chiave, (nome, _) in config.TIPI_FEEDBACK.items()]

# ----------------------------------------------------------------------------
# /feedback: il brano, i pulsanti per votare e un thread per i commenti
# ----------------------------------------------------------------------------

SCELTE_FEEDBACK = (
    ("fuoco", "🔥", "Spacca"),
    ("cuore", "💜", "Mi piace"),
    ("lavoro", "🔧", "Da rifinire"),
)
_ID_VOTO = "s808:feedback:"


def costruisci_feedback(utente, titolo, link, domanda, tipo=None) -> discord.Embed:
    intro = (
        "Dai un ascolto e lascia un parere sincero ma gentile **nel thread qui sotto**: "
        "di' cosa funziona e cosa cambieresti. Poi vota con i pulsanti.\n"
        "🔥 spacca · 💜 mi piace · 🔧 da rifinire"
    )
    e = discord.Embed(
        title=f"🎧 {tronca(titolo, 200)}",
        url=link,
        description=f"**{tipo}**\n{intro}" if tipo else intro,
        color=config.COLORE,
    )
    e.set_author(name=utente.display_name, icon_url=utente.display_avatar.url)
    if domanda:
        e.add_field(name="❓ Cosa vorrei sapere", value=escapa_markdown(tronca(domanda, 300)), inline=False)
    if link:
        e.add_field(name="🔗 Ascolta", value=f"[Apri il link]({link})", inline=False)
    e.set_footer(text="Feedback · Studio 808")
    return e


class _BottoneVoto(ui.Button):
    def __init__(self, chiave, emoji, nome, quanti):
        etichetta = f"{nome} · {quanti}" if quanti else nome
        super().__init__(style=discord.ButtonStyle.secondary, label=etichetta, emoji=emoji, custom_id=_ID_VOTO + chiave)
        self.chiave = chiave

    async def callback(self, interaction: discord.Interaction):
        db = interaction.client.db
        messaggio = interaction.message
        post = db.feedback(messaggio.id) if messaggio is not None else None
        if post is None:
            await rispondi(interaction, "Non trovo più questo post: è troppo vecchio per votarlo.")
            return
        if interaction.user.id == post["autore_id"]:
            await rispondi(interaction, "Non puoi votare il tuo brano 😄 Aspetta i pareri degli altri!")
            return
        db.vota_feedback(messaggio.id, interaction.user.id, self.chiave)
        await interaction.response.edit_message(view=FeedbackView(db.voti_feedback(messaggio.id)))


class FeedbackView(ui.View):
    """I tre pulsanti sotto un brano. Funzionano anche dopo un riavvio del bot (timeout=None)."""

    def __init__(self, voti=None):
        super().__init__(timeout=None)
        voti = voti or {}
        for chiave, emoji, nome in SCELTE_FEEDBACK:
            self.add_item(_BottoneVoto(chiave, emoji, nome, voti.get(chiave, 0)))


# ----------------------------------------------------------------------------
# /profilo
# ----------------------------------------------------------------------------


def _valore(campo) -> str:
    return (campo.component.value or "").strip()


def scheda_profilo(utente, riga) -> discord.Embed:
    e = discord.Embed(title=f"🎧 {tronca(riga['nome'], 60)}", color=config.COLORE)
    if riga["ruolo"]:
        e.description = escapa_markdown(tronca(riga["ruolo"], 200))
    e.set_author(name=utente.display_name, icon_url=utente.display_avatar.url)
    e.set_thumbnail(url=utente.display_avatar.url)
    if riga["generi"]:
        e.add_field(name="🎼 Generi", value=escapa_markdown(tronca(riga["generi"], 200)), inline=True)
    if riga["strumenti"]:
        e.add_field(name="🎛️ DAW e strumenti", value=escapa_markdown(tronca(riga["strumenti"], 200)), inline=True)
    if riga["link"]:
        e.add_field(name="🔗 La mia musica", value=riga["link"], inline=False)
    e.set_footer(text="Profilo Studio 808 · aggiornato")
    e.timestamp = datetime.fromtimestamp(riga["aggiornato_il"], tz=timezone.utc)
    return e


class ProfiloModal(ui.Modal, title="Il tuo profilo Studio 808"):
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

    def __init__(self, bot, esistente=None):
        super().__init__()
        self.bot = bot
        if esistente is not None:
            self.nome.component.default = esistente["nome"]
            self.ruolo.component.default = esistente["ruolo"]
            self.generi.component.default = esistente["generi"] or None
            self.strumenti.component.default = esistente["strumenti"] or None
            self.link.component.default = esistente["link"] or None

    async def on_submit(self, interaction: discord.Interaction):
        nome, ruolo, generi, strumenti, link_testo = (
            _valore(self.nome), _valore(self.ruolo), _valore(self.generi), _valore(self.strumenti), _valore(self.link)
        )
        if contiene_invito(nome, ruolo, generi, strumenti, link_testo):
            await rispondi(interaction, "I link d'invito ad altri server non sono ammessi.")
            return
        link = valida_https(link_testo) if link_testo else ""
        if link_testo and link is None:
            await rispondi(interaction, "Il link alla tua musica non sembra valido: deve iniziare con https://")
            return
        self.bot.db.salva_profilo(interaction.user.id, nome, ruolo, generi, strumenti, link)
        await rispondi(interaction, "Profilo salvato! 🎉 Lo vedi con `/profilo vedi`; gli altri membri possono guardarlo scegliendo il tuo nome.")

    async def on_error(self, interaction: discord.Interaction, error: Exception):
        log.error("Errore nel modulo /profilo", exc_info=error)
        await rispondi(interaction, "Ops, qualcosa non ha funzionato. Riprova tra poco. 🙏")


# ----------------------------------------------------------------------------
# /eventi
# ----------------------------------------------------------------------------

MAX_EVENTI = 5


def costruisci_eventi(eventi, adesso: datetime | None = None) -> discord.Embed:
    """I prossimi eventi del server (quelli in corso per primi)."""
    adesso = adesso or datetime.now(timezone.utc)
    validi = [
        ev for ev in eventi
        if ev.status in (discord.EventStatus.scheduled, discord.EventStatus.active)
        and (ev.status == discord.EventStatus.active or ev.start_time >= adesso)
    ]
    validi.sort(key=lambda ev: (ev.status != discord.EventStatus.active, ev.start_time))
    e = discord.Embed(title="📅 Prossimi eventi di Studio 808", color=config.COLORE)
    if not validi:
        e.description = "Al momento non ci sono eventi in programma. Torna a controllare presto! 👀"
        return e
    for ev in validi[:MAX_EVENTI]:
        ts = int(ev.start_time.timestamp())
        in_corso = ev.status == discord.EventStatus.active
        righe = ["🔴 **In corso adesso!**" if in_corso else f"<t:{ts}:F> · <t:{ts}:R>"]
        dove = ev.channel.mention if getattr(ev, "channel", None) else getattr(ev, "location", None)
        if dove:
            righe.append(f"📍 {dove}")
        righe.append(f"[Apri l'evento]({ev.url})")
        e.add_field(name=f"{'🎙️' if in_corso else '📅'} {tronca(ev.name, 200)}", value="\n".join(righe), inline=False)
    altri = len(validi) - MAX_EVENTI
    e.set_footer(text=(f"…e altri {altri} in programma. " if altri > 0 else "") + "Apri l'evento e premi «Interessato» per un promemoria.")
    return e


# ----------------------------------------------------------------------------
# I comandi
# ----------------------------------------------------------------------------


class CommunityCog(commands.Cog):
    profilo = app_commands.Group(name="profilo", description="Il tuo profilo da producer o cantante", guild_only=True)

    def __init__(self, bot):
        self.bot = bot

    async def cog_load(self):
        # i pulsanti dei vecchi post continuano a funzionare anche dopo un riavvio
        self.bot.add_view(FeedbackView())

    # ------------------------------------------------------------- feedback

    @app_commands.command(name="feedback", description="Posta un tuo brano o beat e chiedi un parere alla community")
    @app_commands.describe(
        tipo="Che cosa vuoi far ascoltare? Il post va nel canale feedback giusto",
        titolo="Il titolo del brano o del beat",
        link="Link per ascoltarlo (SoundCloud, YouTube, Drive...)",
        file="Oppure allega il file audio (mp3, wav...)",
        domanda="Cosa vuoi sapere? (es. com'è il mix dell'808?)",
    )
    @app_commands.choices(tipo=TIPI_FEEDBACK_SCELTE)
    @app_commands.guild_only()
    async def feedback(
        self,
        interaction: discord.Interaction,
        tipo: app_commands.Choice[str],
        titolo: app_commands.Range[str, 1, 100],
        link: str | None = None,
        file: discord.Attachment | None = None,
        domanda: app_commands.Range[str, 1, 300] | None = None,
    ):
        await interaction.response.defer(ephemeral=True)
        guild, utente = interaction.guild, interaction.user
        titolo = titolo.strip()
        if not link and not file:
            await rispondi(interaction, "Mandami almeno un link al brano oppure allega un file audio. 🎧")
            return
        url = None
        if link:
            url = valida_https(link)
            if url is None:
                await rispondi(interaction, "Quel link non sembra valido: deve iniziare con https://")
                return
        if file is not None:
            if not e_audio(file.filename, file.content_type):
                await rispondi(interaction, "Il file deve essere audio (mp3, wav, ogg, flac, m4a...).")
                return
            if file.size > guild.filesize_limit:
                await rispondi(interaction, "Il file è troppo grande per questo server: mandami il link invece.")
                return
        if contiene_invito(titolo, link, domanda):
            await rispondi(interaction, "I link d'invito ad altri server non sono ammessi.")
            return
        if not e_staff(utente):
            attesa = self.bot.db.secondi_di_attesa(utente.id, "feedback", config.LIMITI["feedback"])
            if attesa:
                await rispondi(interaction, f"Hai già chiesto un parere da poco: potrai rifarlo <t:{int(time.time()) + attesa}:R>.")
                return

        etichetta, chiave_canale = config.TIPI_FEEDBACK[tipo.value]
        canale = canale_facoltativo(guild, chiave_canale) or interaction.channel
        richiesti = PERMESSI_INVIO + (("attach_files",) if file is not None else ())
        if permessi_mancanti(canale.permissions_for(guild.me), richiesti):
            await rispondi(interaction, f"Non posso scrivere in {canale.mention}. Avvisa lo staff (`/bot-controllo`).")
            return

        embed = costruisci_feedback(utente, titolo, url, domanda, etichetta)
        try:
            argomenti = {"embed": embed, "view": FeedbackView()}
            if file is not None:
                argomenti["file"] = await file.to_file()
            messaggio = await canale.send(**argomenti)
        except discord.HTTPException:
            log.exception("Invio del feedback non riuscito")
            await rispondi(interaction, "Discord ha rifiutato il messaggio (forse il file è troppo grande). Prova con un link.")
            return
        self.bot.db.crea_feedback(messaggio.id, canale.id, utente.id, titolo)
        try:
            await messaggio.create_thread(name=f"💬 {tronca(titolo, 90)}", auto_archive_duration=1440)
        except discord.HTTPException:
            log.warning("Non riesco a creare il thread dei feedback")
        self.bot.db.segna_uso(utente.id, "feedback")
        await rispondi(interaction, f"Fatto! Il tuo brano è online: {messaggio.jump_url}")

    # --------------------------------------------------------------- profilo

    @profilo.command(name="modifica", description="Crea o cambia il tuo profilo")
    async def profilo_modifica(self, interaction: discord.Interaction):
        await interaction.response.send_modal(ProfiloModal(self.bot, self.bot.db.profilo(interaction.user.id)))

    @profilo.command(name="vedi", description="Guarda il tuo profilo o quello di un altro membro")
    @app_commands.describe(utente="Di chi? (se non scegli, il tuo)", pubblico="Mostra il profilo a tutti nel canale")
    async def profilo_vedi(self, interaction: discord.Interaction, utente: discord.Member | None = None, pubblico: bool = False):
        scelto = utente or interaction.user
        if scelto.bot:
            await rispondi(interaction, "I bot non hanno un profilo. 🤖")
            return
        riga = self.bot.db.profilo(scelto.id)
        if riga is None:
            if scelto.id == interaction.user.id:
                await rispondi(interaction, "Non hai ancora un profilo: creane uno con `/profilo modifica`.")
            else:
                await rispondi(interaction, f"{scelto.display_name} non ha ancora un profilo.")
            return
        await interaction.response.send_message(embed=scheda_profilo(scelto, riga), ephemeral=not pubblico)

    @profilo.command(name="elimina", description="Cancella il tuo profilo")
    async def profilo_elimina(self, interaction: discord.Interaction):
        if self.bot.db.elimina_profilo(interaction.user.id):
            await rispondi(interaction, "Fatto: il tuo profilo è stato cancellato. Puoi crearne uno nuovo quando vuoi.")
        else:
            await rispondi(interaction, "Non avevi un profilo salvato.")

    # ---------------------------------------------------------------- eventi

    @app_commands.command(name="eventi", description="I prossimi eventi del server")
    @app_commands.describe(pubblico="Mostra l'elenco a tutti nel canale")
    @app_commands.guild_only()
    async def eventi(self, interaction: discord.Interaction, pubblico: bool = False):
        await interaction.response.defer(ephemeral=not pubblico)
        try:
            eventi = await interaction.guild.fetch_scheduled_events()
        except discord.Forbidden:
            await rispondi(interaction, "Non riesco a leggere gli eventi del server. Avvisa lo staff.")
            return
        except discord.HTTPException:
            log.exception("Lettura degli eventi non riuscita")
            await rispondi(interaction, "Discord non mi ha dato gli eventi. Riprova tra poco. 🙏")
            return
        await interaction.followup.send(embed=costruisci_eventi(eventi), ephemeral=not pubblico)


async def setup(bot):
    await bot.add_cog(CommunityCog(bot))
