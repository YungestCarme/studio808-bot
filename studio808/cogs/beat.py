"""Beat e svago: /vendita, /licenze e /nome-artista."""

import logging
import re
import time

import discord
from discord import app_commands, ui
from discord.ext import commands

from .. import config
from ..contenuti import STILI_NOME, genera_nomi
from ..logic import contiene_invito, escapa_markdown, normalizza, tronca, valida_https
from ..utilita import canale_o_corrente, e_forum, e_staff, permessi_mancanti, rispondi

log = logging.getLogger("studio808.beat")

PERMESSI_VENDITA = ("view_channel", "send_messages", "embed_links", "add_reactions", "read_message_history")
BPM_MIN, BPM_MAX = 40, 300
_BPM = re.compile(r"^\s*(\d{2,3})\s*(?:bpm)?\s*$", re.IGNORECASE)

# Etichette dei forum di vendita: quale parola scritta nel prezzo porta a quale etichetta
PAROLE_ETICHETTE = (
    ("esclusiva", ("esclusiv", "exclusive")),
    ("gratis", ("gratis", "gratuit", "free")),
    ("stems", ("stem", "trackout", "multitraccia")),
    ("lease", ("lease", "licenza", "mp3", "wav")),
)

STILI_SCELTI = [app_commands.Choice(name=cfg["etichetta"], value=chiave) for chiave, cfg in STILI_NOME.items()]


# ----------------------------------------------------------------------------
# /vendita
# ----------------------------------------------------------------------------


def leggi_bpm(testo):
    """'140' o '140 bpm' -> 140. None se non è un numero ragionevole."""
    m = _BPM.match(testo or "")
    if not m:
        return None
    bpm = int(m.group(1))
    return bpm if BPM_MIN <= bpm <= BPM_MAX else None


def richiede_etichetta(forum) -> bool:
    return bool(getattr(getattr(forum, "flags", None), "require_tag", False))


def etichette_vendita(forum, prezzo):
    """Le etichette (Lease, Esclusiva, Gratis, Stems...) per il post nel forum, in base al prezzo scritto.

    Lista vuota = nessuna etichetta. None = il forum le pretende ma il bot non può usarne nessuna."""
    usabili = [t for t in getattr(forum, "available_tags", None) or [] if not getattr(t, "moderated", False)]
    per_nome = {normalizza(t.name): t for t in usabili}
    testo = (prezzo or "").lower()
    scelte = []
    for nome, parole in PAROLE_ETICHETTE:
        tag = per_nome.get(nome)
        if tag is not None and tag not in scelte and any(p in testo for p in parole):
            scelte.append(tag)
    obbligo = richiede_etichetta(forum)
    if not scelte and (testo.strip() or obbligo):
        # un prezzo senza altre parole è quasi sempre una lease
        predefinita = per_nome.get("lease") or (usabili[0] if obbligo and usabili else None)
        if predefinita is not None:
            scelte.append(predefinita)
    if obbligo and not scelte:
        return None
    return scelte[:5]


def scheda_vendita(utente, titolo, bpm, tonalita, prezzo, link) -> discord.Embed:
    e = discord.Embed(
        title=f"🛒 {tronca(titolo, 200)}",
        url=link,
        description=f"Beat in vendita da {utente.mention}",
        color=config.COLORE,
    )
    e.set_author(name=utente.display_name, icon_url=utente.display_avatar.url)
    e.add_field(name="⏱️ BPM", value=str(bpm), inline=True)
    if tonalita:
        e.add_field(name="🎹 Tonalità", value=escapa_markdown(tronca(tonalita, 40)), inline=True)
    e.add_field(name="💶 Prezzo", value=escapa_markdown(tronca(prezzo, 100)) if prezzo else "Scrivimi per un'offerta", inline=True)
    e.add_field(name="🎧 Ascolta e compra", value=f"[Apri il link]({link})", inline=False)
    e.set_footer(
        text="Pagamento e consegna si accordano tra producer e acquirente: Studio 808 non gestisce soldi. "
        "Diffida di richieste strane. Info sui tipi di licenza: /licenze"
    )
    return e


class VenditaModal(ui.Modal, title="Metti un beat in vendita"):
    titolo = ui.Label(text="Titolo del beat", component=ui.TextInput(max_length=80))
    bpm = ui.Label(text="BPM", component=ui.TextInput(max_length=7, placeholder="Es. 140"))
    tonalita = ui.Label(
        text="Tonalità",
        component=ui.TextInput(max_length=30, required=False, placeholder="Es. F# minore"),
    )
    prezzo = ui.Label(
        text="Prezzo",
        description="Facoltativo: se non lo scrivi, i compratori ti contattano",
        component=ui.TextInput(max_length=80, required=False, placeholder="Es. lease 29 € · esclusiva 150 €"),
    )
    link = ui.Label(
        text="Link per ascoltarlo e comprarlo",
        description="Il tuo negozio (BeatStars, Airbit...), YouTube o SoundCloud",
        component=ui.TextInput(max_length=300, placeholder="https://..."),
    )

    def __init__(self, bot):
        super().__init__()
        self.bot = bot

    async def on_submit(self, interaction: discord.Interaction):
        titolo, bpm_testo, tonalita, prezzo, link_testo = (
            self.titolo.component.value.strip(),
            self.bpm.component.value,
            (self.tonalita.component.value or "").strip(),
            (self.prezzo.component.value or "").strip(),
            self.link.component.value.strip(),
        )
        if contiene_invito(titolo, tonalita, prezzo, link_testo):
            await rispondi(interaction, "I link d'invito ad altri server non sono ammessi.")
            return
        bpm = leggi_bpm(bpm_testo)
        if bpm is None:
            await rispondi(interaction, f"I BPM devono essere un numero tra {BPM_MIN} e {BPM_MAX} (es. 140).")
            return
        link = valida_https(link_testo)
        if link is None:
            await rispondi(interaction, "Il link non sembra valido: deve iniziare con https://")
            return

        await interaction.response.defer(ephemeral=True)
        guild, utente = interaction.guild, interaction.user
        canale = canale_o_corrente(interaction, "vendita")
        if permessi_mancanti(canale.permissions_for(guild.me), PERMESSI_VENDITA):
            await rispondi(interaction, f"Non posso scrivere in {canale.mention}. Avvisa lo staff (`/bot-controllo`).")
            return
        scheda = scheda_vendita(utente, titolo, bpm, tonalita, prezzo, link)
        nel_forum = e_forum(canale)
        try:
            if nel_forum:
                etichette = etichette_vendita(canale, prezzo)
                if etichette is None:
                    await rispondi(interaction, f"Il forum {canale.mention} vuole un'etichetta ma non posso usarne nessuna. Avvisa lo staff.")
                    return
                post = await canale.create_thread(name=tronca(titolo, 100), embed=scheda, applied_tags=etichette)
                messaggio, vai_a = post.message, post.thread.jump_url
            else:
                messaggio = await canale.send(embed=scheda)
                vai_a = messaggio.jump_url
        except discord.HTTPException:
            log.exception("Invio della scheda di vendita non riuscito")
            await rispondi(interaction, "Discord ha rifiutato la scheda: controlla i link e riprova.")
            return
        try:
            await messaggio.add_reaction("🔥")
        except discord.HTTPException:
            pass
        if not nel_forum:  # nel forum il post è già la discussione
            try:
                await messaggio.create_thread(name=f"💬 {tronca(titolo, 90)}", auto_archive_duration=1440)
            except discord.HTTPException:
                log.warning("Non riesco a creare il thread per le domande sul beat")
        self.bot.db.segna_uso(utente.id, "vendita")
        await rispondi(interaction, f"Fatto! Il tuo beat è online: {vai_a}")

    async def on_error(self, interaction: discord.Interaction, error: Exception):
        log.error("Errore nel modulo /vendita", exc_info=error)
        await rispondi(interaction, "Ops, qualcosa non ha funzionato. Riprova tra poco. 🙏")


# ----------------------------------------------------------------------------
# /licenze
# ----------------------------------------------------------------------------


def costruisci_licenze() -> discord.Embed:
    e = discord.Embed(
        title="📜 Le licenze dei beat, in breve",
        description=(
            "Quando si compra un beat di solito non si compra il beat: si compra una **licenza**, "
            "cioè il permesso di usarlo a certe condizioni. I nomi cambiano da negozio a negozio, "
            "ma i tipi sono questi:"
        ),
        color=config.COLORE,
    )
    e.add_field(
        name="🎧 MP3 lease · non esclusiva",
        value="File MP3 senza tag vocale e uso con limiti (per esempio un tetto di stream o di copie). Il beat resta in vendita: lo possono usare anche altri. È la più economica.",
        inline=False,
    )
    e.add_field(
        name="🎚️ WAV lease · non esclusiva",
        value="Come la precedente, ma con il file WAV in qualità piena e di solito limiti più alti.",
        inline=False,
    )
    e.add_field(
        name="🧩 Trackout (stems) · non esclusiva",
        value="Ricevi anche le tracce separate (batteria, basso, melodia...) per mixare con calma tu o il tuo fonico.",
        inline=False,
    )
    e.add_field(
        name="♾️ Unlimited · comunque non esclusiva",
        value="Niente tetti di stream o di copie, ma il beat può restare in vendita anche per altri. «Unlimited» non vuol dire «esclusiva».",
        inline=False,
    )
    e.add_field(
        name="🔒 Esclusiva",
        value="Sei l'unico ad avere la licenza e il beat esce dal negozio. Costa di più, e conviene mettere per iscritto cosa succede a diritti e incassi.",
        inline=False,
    )
    e.add_field(
        name="💶 Ordine di grandezza dei prezzi",
        value="Nei negozi internazionali, come riferimento: lease MP3/WAV circa 20–50 $, con stems circa 75–150 $, esclusiva da circa 300 $. I prezzi li decidi tu!",
        inline=False,
    )
    e.add_field(
        name="💡 Prima di comprare o vendere",
        value=(
            "• Leggi cosa include: file, limiti di stream o copie, YouTube con monetizzazione, concerti.\n"
            "• Mettete per iscritto chi prende cosa (per i conti c'è `/split`).\n"
            "• Controlla di avere i diritti su ogni campione usato nel beat."
        ),
        inline=False,
    )
    e.set_footer(text="Guida generale: non è consulenza legale. Per accordi importanti chiedi a un professionista.")
    return e


# ----------------------------------------------------------------------------
# /nome-artista
# ----------------------------------------------------------------------------


def costruisci_nomi(stile: str, nomi) -> discord.Embed:
    e = discord.Embed(
        title=f"🎤 Idee di nome d'arte · {STILI_NOME[stile]['etichetta']}",
        description="\n".join(f"• **{escapa_markdown(n)}**" for n in nomi),
        color=config.COLORE,
    )
    e.set_footer(text="Prima di sceglierne uno, cerca che non esista già su Spotify, Instagram e YouTube. 🔎")
    return e


class NomiView(ui.View):
    """Il pulsante «Altri nomi» sotto l'elenco: lo può premere solo chi ha lanciato il comando."""

    def __init__(self, stile, parola, autore_id, interazione=None):
        super().__init__(timeout=600)
        self.stile, self.parola, self.autore_id = stile, parola, autore_id
        self._interazione = interazione

    @ui.button(label="Altri nomi", emoji="🎲", style=discord.ButtonStyle.primary)
    async def altri(self, interaction: discord.Interaction, bottone: ui.Button):
        if interaction.user.id != self.autore_id:
            await rispondi(interaction, "Questo pulsante è di chi ha lanciato il comando: scrivi `/nome-artista` anche tu!")
            return
        nomi = genera_nomi(self.stile, self.parola)
        await interaction.response.edit_message(embed=costruisci_nomi(self.stile, nomi), view=self)

    async def on_timeout(self):
        if self._interazione is not None:
            try:
                await self._interazione.edit_original_response(view=None)
            except discord.HTTPException:
                pass


class BeatCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @app_commands.command(name="vendita", description="Metti un tuo beat in vendita con una scheda")
    @app_commands.guild_only()
    async def vendita(self, interaction: discord.Interaction):
        if not e_staff(interaction.user):
            attesa = self.bot.db.secondi_di_attesa(interaction.user.id, "vendita", config.LIMITI["vendita"])
            if attesa:
                await rispondi(interaction, f"Hai già pubblicato un beat da poco: potrai rifarlo <t:{int(time.time()) + attesa}:R>.")
                return
        await interaction.response.send_modal(VenditaModal(self.bot))

    @app_commands.command(name="licenze", description="I tipi di licenza dei beat spiegati in breve")
    @app_commands.describe(pubblico="Mostra la guida a tutti nel canale")
    async def licenze(self, interaction: discord.Interaction, pubblico: bool = False):
        await interaction.response.send_message(embed=costruisci_licenze(), ephemeral=not pubblico)

    @app_commands.command(name="nome-artista", description="Idee per un nome d'arte")
    @app_commands.describe(
        stile="Che atmosfera deve avere?",
        parola="Facoltativo: una parola da usare nei nomi (il tuo nome, una passione...)",
        pubblico="Mostra l'elenco a tutti nel canale",
    )
    @app_commands.choices(stile=STILI_SCELTI)
    async def nome_artista(
        self,
        interaction: discord.Interaction,
        stile: app_commands.Choice[str],
        parola: app_commands.Range[str, 1, 20] | None = None,
        pubblico: bool = False,
    ):
        if parola and contiene_invito(parola):
            await rispondi(interaction, "Scegli un'altra parola, per favore. 🙂")
            return
        parola = parola.strip() if parola else None
        nomi = genera_nomi(stile.value, parola)
        vista = NomiView(stile.value, parola, interaction.user.id, interaction)
        await interaction.response.send_message(embed=costruisci_nomi(stile.value, nomi), view=vista, ephemeral=not pubblico)


async def setup(bot):
    await bot.add_cog(BeatCog(bot))
