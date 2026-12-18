"""Beat della settimana: ogni domenica sera il bot mette in evidenza il beat più apprezzato del canale showcase.

Come funziona: i membri postano i loro beat in #beat-showcase e mettono una reazione (🔥, ❤️, 💯) a quelli che
piacciono. Alla domenica il bot guarda gli ultimi 7 giorni, sceglie il beat con più voti (persone diverse
dall'autore, ognuna conta una volta sola) e gli risponde con un messaggio di complimenti.
Il bot non legge il contenuto dei messaggi (non ha i permessi «privilegiati»): conta solo le reazioni.
"""

import logging
import time
from dataclasses import dataclass
from datetime import datetime, timezone

import discord
from discord import app_commands
from discord.ext import commands, tasks

from .. import calcoli, config
from ..utilita import canale_per_chiave, e_staff, permessi_mancanti, rispondi

log = logging.getLogger("studio808.beat_settimana")

PERMESSI_BEAT_SETTIMANA = ("view_channel", "send_messages", "embed_links", "read_message_history")
GIORNI_SETTIMANA = ("lunedì", "martedì", "mercoledì", "giovedì", "venerdì", "sabato", "domenica")
TIPI_MESSAGGIO = (discord.MessageType.default, discord.MessageType.reply)

# Chiavi nell'archivio (tabella impostazioni)
K_ATTIVA = "beat_sett_attiva"  # "0" = spenta; se manca è accesa
K_ULTIMO = "beat_sett_ultimo"  # + ":" + id del server: l'ultima domenica già gestita
K_EVIDENZIATI = "beat_sett_evidenziati"  # id dei messaggi già messi in evidenza (non vincono due volte)
K_ESITO = "beat_sett_esito"  # una riga che racconta com'è andata l'ultima volta
MAX_EVIDENZIATI = 60
CANDIDATI_DA_CONTROLLARE = 8  # i beat con più reazioni, di cui conto i votanti uno per uno


@dataclass
class Candidato:
    messaggio: object
    autore_id: int
    voti: int  # persone diverse (bot e autore esclusi)
    creato: float  # quando è stato postato (timestamp)


@dataclass
class Esito:
    riuscito: bool
    testo: str
    link: str | None = None


# ----------------------------------------------------------------------------
# Funzioni semplici (si possono provare senza Discord)
# ----------------------------------------------------------------------------


def _pulita(emoji) -> str:
    # Discord a volte aggiunge alle emoji un carattere invisibile (selettore di variante): lo ignoro
    return str(emoji).replace("\ufe0f", "")


def e_voto(emoji) -> bool:
    """La reazione conta come voto?"""
    return _pulita(emoji) in {_pulita(e) for e in config.BEAT_SETTIMANA_EMOJI}


def momento_giusto(
    adesso: float,
    giorno: int = config.BEAT_SETTIMANA_GIORNO,
    ora: int = config.BEAT_SETTIMANA_ORA,
    finestra_ore: int = config.BEAT_SETTIMANA_FINESTRA_ORE,
):
    """(è il momento di pubblicare?, data di oggi in Italia). Vale nel giorno scelto, dall'ora scelta e per le
    ore successive, ma non oltre la mezzanotte (così dopo un riavvio parte comunque, ma non il giorno dopo)."""
    locale = calcoli.ora_roma(adesso)
    trascorsi = locale.hour * 60 + locale.minute - ora * 60
    return locale.weekday() == giorno and 0 <= trascorsi < finestra_ore * 60, locale.date().isoformat()


def scegli_vincitore(candidati, minimo: int = config.BEAT_SETTIMANA_VOTI_MINIMI):
    """Il candidato con più voti (almeno `minimo`). A parità vince il beat postato per primo."""
    validi = [c for c in candidati if c.voti >= minimo]
    if not validi:
        return None
    return min(validi, key=lambda c: (-c.voti, c.creato))


def testo_voti(n: int) -> str:
    return "1 voto" if n == 1 else f"{n} voti"


def costruisci_evidenza(autore_id: int, voti: int, link: str, canale_menzione: str) -> discord.Embed:
    emoji = config.BEAT_SETTIMANA_EMOJI[0]
    e = discord.Embed(title="🏆 Beat della settimana", color=config.COLORE_ORO)
    e.description = (
        f"Complimenti <@{autore_id}>! Il tuo è il beat più apprezzato degli ultimi {config.BEAT_SETTIMANA_GIORNI} giorni: "
        f"**{testo_voti(voti)}** dalla community {emoji}\n\n"
        f"🎧 [Vai al beat]({link})"
    )
    e.add_field(
        name="💡 Vuoi il tuo momento?",
        value=f"Posta il tuo beat in {canale_menzione} e raccogli {emoji}: ogni domenica sera premio il più apprezzato.",
        inline=False,
    )
    e.set_footer(text="Studio 808 · Beat della settimana")
    return e


# ----------------------------------------------------------------------------
# Il bot
# ----------------------------------------------------------------------------


class BeatSettimanaCog(commands.Cog):
    gestione = app_commands.Group(
        name="beat-settimana",
        description="Il beat della settimana (solo staff)",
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

    def accesa(self) -> bool:
        return self.db.leggi_impostazione(K_ATTIVA) != "0"

    # ---------------------------------------------------------- staff

    async def _solo_staff(self, interaction) -> bool:
        if e_staff(interaction.user):
            return True
        await rispondi(interaction, "Questo comando è solo per lo staff.")
        return False

    @gestione.command(name="stato", description="Guarda come funziona il beat della settimana")
    async def stato(self, interaction: discord.Interaction):
        if not await self._solo_staff(interaction):
            return
        await rispondi(interaction, self.testo_stato(interaction.guild))

    @gestione.command(name="accendi", description="Accendi il beat della settimana")
    async def accendi(self, interaction: discord.Interaction):
        if not await self._solo_staff(interaction):
            return
        self.db.scrivi_impostazione(K_ATTIVA, 1)
        await rispondi(interaction, "Beat della settimana acceso: " + self.quando())

    @gestione.command(name="spegni", description="Ferma il beat della settimana")
    async def spegni(self, interaction: discord.Interaction):
        if not await self._solo_staff(interaction):
            return
        self.db.scrivi_impostazione(K_ATTIVA, 0)
        await rispondi(interaction, "Beat della settimana spento. Per riaccenderlo usa `/beat-settimana accendi`.")

    @gestione.command(name="pubblica-ora", description="Metti subito in evidenza il beat più votato degli ultimi 7 giorni")
    async def pubblica_ora(self, interaction: discord.Interaction):
        if not await self._solo_staff(interaction):
            return
        await interaction.response.defer(ephemeral=True)
        esito = await self.pubblica(interaction.guild, time.time())
        if esito.riuscito:
            await rispondi(
                interaction,
                f"Fatto! Ho messo in evidenza il beat: {esito.link}\nL'appuntamento automatico della domenica resta com'era.",
            )
        else:
            await rispondi(interaction, esito.testo)

    def quando(self) -> str:
        giorno = GIORNI_SETTIMANA[config.BEAT_SETTIMANA_GIORNO]
        return f"ogni {giorno} alle **{config.BEAT_SETTIMANA_ORA:02d}:00** (ora italiana)."

    def testo_stato(self, guild) -> str:
        canale = canale_per_chiave(guild, "beat-showcase")
        dove = canale.mention if canale is not None else f"⚠️ nessun canale con «{config.CANALI['beat-showcase']}» nel nome"
        stato = "🟢 Accesa" if self.accesa() else "⚪ Spenta"
        emoji = " ".join(config.BEAT_SETTIMANA_EMOJI)
        return (
            f"{stato} · {self.quando().rstrip('.')} · canale {dove}\n"
            f"Guardo i beat degli ultimi {config.BEAT_SETTIMANA_GIORNI} giorni: servono almeno "
            f"{config.BEAT_SETTIMANA_VOTI_MINIMI} voti ({emoji}), e il voto dell'autore non conta.\n"
            f"Ultima volta: {self.db.leggi_impostazione(K_ESITO) or 'ancora nessuna'}"
        )

    # ------------------------------------------------------- pubblicazione

    async def raccogli_candidati(self, canale, adesso: float):
        """I beat degli ultimi giorni con abbastanza reazioni, con il conto preciso dei votanti."""
        dopo = datetime.fromtimestamp(adesso - config.BEAT_SETTIMANA_GIORNI * 86400, tz=timezone.utc)
        gia_fatti = set(self.db.leggi_lista(K_EVIDENZIATI))
        preliminari = []
        async for m in canale.history(limit=config.BEAT_SETTIMANA_MESSAGGI_MAX):
            if m.created_at < dopo:
                break  # dal più nuovo al più vecchio: da qui in poi sono tutti troppo vecchi
            if m.author.bot or m.id in gia_fatti or getattr(m, "type", discord.MessageType.default) not in TIPI_MESSAGGIO:
                continue
            reazioni = sum(r.count for r in m.reactions if e_voto(r.emoji))
            if reazioni >= config.BEAT_SETTIMANA_VOTI_MINIMI:  # meno di così non possono arrivare al minimo
                preliminari.append((reazioni, m))
        preliminari.sort(key=lambda x: -x[0])
        candidati = []
        for _, m in preliminari[:CANDIDATI_DA_CONTROLLARE]:
            votanti = set()
            for r in m.reactions:
                if not e_voto(r.emoji):
                    continue
                async for utente in r.users():
                    if not utente.bot and utente.id != m.author.id:
                        votanti.add(utente.id)
            candidati.append(Candidato(m, m.author.id, len(votanti), m.created_at.timestamp()))
        return candidati

    async def pubblica(self, guild, adesso: float) -> Esito:
        """Mette in evidenza il beat più apprezzato. Non solleva errori: racconta com'è andata nell'Esito."""
        canale = canale_per_chiave(guild, "beat-showcase")
        if canale is None:
            return Esito(False, f"Non trovo un canale con «{config.CANALI['beat-showcase']}» nel nome.")
        mancanti = permessi_mancanti(canale.permissions_for(guild.me), PERMESSI_BEAT_SETTIMANA)
        if mancanti:
            return Esito(False, f"Il bot non ha tutti i permessi in {canale.mention}: manca {', '.join(mancanti)}.")
        try:
            vincitore = scegli_vincitore(await self.raccogli_candidati(canale, adesso))
        except discord.HTTPException:
            log.exception("Lettura dei beat non riuscita")
            return Esito(False, "Discord non mi ha lasciato leggere i messaggi del canale. Riprova tra poco.")
        if vincitore is None:
            return Esito(
                False,
                f"Nessun beat con almeno {config.BEAT_SETTIMANA_VOTI_MINIMI} voti negli ultimi "
                f"{config.BEAT_SETTIMANA_GIORNI} giorni: stavolta niente.",
            )
        beat = vincitore.messaggio
        embed = costruisci_evidenza(vincitore.autore_id, vincitore.voti, beat.jump_url, canale.mention)
        try:
            # una risposta al beat: si vede subito di quale si parla e l'autore riceve l'avviso (solo lui)
            nuovo = await beat.reply(
                embed=embed,
                mention_author=True,
                allowed_mentions=discord.AllowedMentions(everyone=False, roles=False, users=False, replied_user=True),
            )
        except discord.HTTPException:
            # il beat non si può citare (per esempio è stato cancellato): lo scrivo nel canale
            try:
                nuovo = await canale.send(
                    content=f"<@{vincitore.autore_id}>",
                    embed=embed,
                    allowed_mentions=discord.AllowedMentions(
                        everyone=False, roles=False, users=[discord.Object(id=vincitore.autore_id)]
                    ),
                )
            except discord.HTTPException:
                log.exception("Invio del beat della settimana non riuscito")
                return Esito(False, "Discord ha rifiutato il messaggio. Riprova tra poco.")
        ricordati = self.db.leggi_lista(K_EVIDENZIATI)
        ricordati.append(beat.id)
        self.db.scrivi_lista(K_EVIDENZIATI, ricordati[-MAX_EVIDENZIATI:])
        return Esito(True, f"🏆 <@{vincitore.autore_id}> con {testo_voti(vincitore.voti)}", nuovo.jump_url)

    async def controlla(self, adesso: float):
        """Se è domenica all'ora giusta (e non l'ho già fatto), mette in evidenza il beat della settimana."""
        if not self.accesa():
            return
        giusto, oggi = momento_giusto(adesso)
        if not giusto:
            return
        for guild in list(self.bot.guilds):
            chiave = f"{K_ULTIMO}:{guild.id}"
            if self.db.leggi_impostazione(chiave) == oggi:
                continue
            # segno la domenica prima: se qualcosa va storto non riprovo ogni minuto, riprovo domenica prossima
            self.db.scrivi_impostazione(chiave, oggi)
            esito = await self.pubblica(guild, adesso)
            self.db.scrivi_impostazione(K_ESITO, f"{oggi}: {esito.testo}")
            if not esito.riuscito:
                log.info("Beat della settimana non pubblicato: %s", esito.testo)

    @tasks.loop(seconds=60)
    async def controllo(self):
        try:
            await self.controlla(time.time())
        except Exception:
            log.exception("Errore nel controllo del beat della settimana")

    @controllo.before_loop
    async def prima_del_controllo(self):
        await self.bot.wait_until_ready()


async def setup(bot):
    await bot.add_cog(BeatSettimanaCog(bot))
