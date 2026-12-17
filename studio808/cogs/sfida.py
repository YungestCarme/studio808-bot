"""Sfida della settimana: tema, beat in gara, voti con 🔥 e vincitore."""

import asyncio
import logging
import time
from dataclasses import dataclass

import discord
from discord import app_commands
from discord.ext import commands, tasks

from .. import config, music
from ..db import SfidaGiaAperta
from ..logic import contiene_invito, e_audio, escapa_markdown, graduatoria, link_messaggio, tronca, valida_url
from ..utilita import canale_per_chiave, e_staff, menzione_canale_comandi, permessi_mancanti, rispondi

log = logging.getLogger("studio808.sfida")

MEDAGLIE = {1: "🥇", 2: "🥈", 3: "🥉"}
PERMESSI_ANNUNCIO = ("view_channel", "send_messages", "embed_links", "add_reactions", "read_message_history", "attach_files")


@dataclass
class Esito:
    classifica: list
    vincitori: list
    pubblicato: bool


# ----------------------------------------------------------------------------
# Messaggi (funzioni semplici, così si possono provare senza Discord)
# ----------------------------------------------------------------------------


def costruisci_annuncio(tema, dettagli, premio, scade_il, canale_comandi=None) -> discord.Embed:
    e = discord.Embed(title="🏆 Sfida della settimana", color=config.COLORE)
    testo = f"**{tema}**"
    if dettagli:
        testo += f"\n{dettagli}"
    e.description = testo
    e.add_field(name="📅 Scadenza", value=f"<t:{scade_il}:F> (<t:{scade_il}:R>)", inline=False)
    if premio:
        e.add_field(name="🎁 Premio", value=tronca(premio, 300), inline=False)
    dove = f"Vai in {canale_comandi} e scrivi" if canale_comandi else "Scrivi"
    e.add_field(
        name="🎧 Come partecipare",
        value=(
            f"{dove} `/sfida partecipa` e incolla il link del tuo beat (SoundCloud, YouTube, Drive...) "
            "oppure allega il file audio.\n"
            "Un beat a testa: se ne mandi un altro, sostituisce il primo."
        ),
        inline=False,
    )
    e.add_field(
        name=f"{config.EMOJI_VOTO} Come votare",
        value=f"Metti {config.EMOJI_VOTO} sui beat che ti piacciono. Il voto sul tuo beat non conta.",
        inline=False,
    )
    e.set_footer(text="Studio 808 · Beat battle")
    return e


def costruisci_risultati(tema, premio, classifica, link_beat, in_ritardo=False) -> discord.Embed:
    e = discord.Embed(title="🏁 Sfida conclusa!", color=config.COLORE_ORO)
    testo = f"Tema: **{tema}**\n"
    if not classifica:
        testo += "\nQuesta volta nessun beat in gara. Ci riproviamo alla prossima sfida!"
    else:
        righe = []
        for utente, voti, posizione in classifica[:10]:
            medaglia = MEDAGLIE.get(posizione, f"{posizione}.")
            righe.append(f"{medaglia} <@{utente}> — **{voti}** {config.EMOJI_VOTO} · [ascolta]({link_beat[utente]})")
        testo += "\n" + "\n".join(righe)
    e.description = testo
    if premio and any(posizione == 1 and voti > 0 for _, voti, posizione in classifica):
        e.add_field(name="🎁 Premio", value=tronca(premio, 300), inline=False)
    if in_ritardo:
        e.set_footer(text="Risultati calcolati in ritardo: il bot era spento alla scadenza.")
    else:
        e.set_footer(text="Studio 808 · Beat battle")
    return e


def testo_vincitori(vincitori, ci_sono_beat: bool):
    if vincitori:
        menzioni = " ".join(f"<@{u}>" for u, _ in vincitori)
        if len(vincitori) == 1:
            return f"🎉 Complimenti {menzioni}, hai vinto la sfida!"
        return f"🎉 Pari merito! Complimenti a {menzioni}!"
    if ci_sono_beat:
        return f"Nessun voto per i beat: stavolta niente vincitore. Votate di più la prossima volta! {config.EMOJI_VOTO}"
    return None


async def conta_voti(messaggio, autore_id: int) -> int:
    """Conta i 🔥 dei membri su un beat (esclusi i bot e l'autore stesso)."""
    for reazione in messaggio.reactions:
        if str(reazione.emoji) == config.EMOJI_VOTO:
            votanti = set()
            async for utente in reazione.users():
                if not utente.bot and utente.id != autore_id:
                    votanti.add(utente.id)
            return len(votanti)
    return 0


# ----------------------------------------------------------------------------
# I comandi
# ----------------------------------------------------------------------------


class SfidaCog(commands.Cog):
    sfida = app_commands.Group(name="sfida", description="La sfida della settimana", guild_only=True)
    gestione = app_commands.Group(
        name="sfida-gestione",
        description="Gestisci la sfida (solo staff)",
        guild_only=True,
        default_permissions=discord.Permissions(manage_messages=True),
    )

    def __init__(self, bot):
        self.bot = bot
        self.db = bot.db
        self._lock = asyncio.Lock()

    async def cog_load(self):
        self.controllo.start()

    async def cog_unload(self):
        self.controllo.cancel()

    async def _canale(self, channel_id):
        canale = self.bot.get_channel(channel_id)
        if canale is None:
            try:
                canale = await self.bot.fetch_channel(channel_id)
            except (discord.NotFound, discord.Forbidden):
                return None
        return canale

    # --------------------------------------------------------- per tutti

    @sfida.command(name="partecipa", description="Partecipa alla sfida con il tuo beat")
    @app_commands.describe(
        link="Link al tuo beat (SoundCloud, YouTube, Drive...)",
        file="Oppure allega il file audio (mp3, wav...)",
        titolo="Il titolo del tuo beat (facoltativo)",
    )
    async def partecipa(
        self,
        interaction: discord.Interaction,
        link: str | None = None,
        file: discord.Attachment | None = None,
        titolo: str | None = None,
    ):
        await interaction.response.defer(ephemeral=True)
        guild = interaction.guild
        utente = interaction.user
        adesso = int(time.time())

        sfida = self.db.sfida_aperta(guild.id)
        if sfida is None or adesso >= sfida["scade_il"]:
            await rispondi(interaction, "Adesso non c'è nessuna sfida aperta. Tieni d'occhio gli annunci! 👀")
            return
        if not link and not file:
            await rispondi(interaction, "Mandami almeno un link al tuo beat oppure allega un file audio. 🎧")
            return
        url = None
        if link:
            url = valida_url(link)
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
        if contiene_invito(titolo, link):
            await rispondi(interaction, "I link d'invito ad altri server non sono ammessi.")
            return
        attesa = 0 if e_staff(utente) else self.db.secondi_di_attesa(utente.id, "sfida", config.LIMITI["sfida"], adesso)
        if attesa:
            await rispondi(interaction, f"Piano! Potrai mandare di nuovo il beat <t:{adesso + attesa}:R>.")
            return

        canale = await self._canale(sfida["channel_id"])
        if canale is None:
            await rispondi(interaction, "Non riesco a trovare il canale della sfida. Avvisa lo staff.")
            return
        mancanti = permessi_mancanti(canale.permissions_for(guild.me), PERMESSI_ANNUNCIO)
        if mancanti:
            await rispondi(interaction, "Il bot non ha tutti i permessi nel canale della sfida. Avvisa lo staff (`/bot-controllo`).")
            return

        nome_beat = escapa_markdown(tronca(titolo or "", 80)) or "Beat senza titolo"
        righe = [f"🎧 **{nome_beat}** — di {utente.mention}"]
        if url:
            righe.append(url)
        try:
            argomenti = {"content": "\n".join(righe), "allowed_mentions": discord.AllowedMentions.none()}
            if file is not None:
                argomenti["file"] = await file.to_file()
            messaggio = await canale.send(**argomenti)
        except discord.Forbidden:
            await rispondi(interaction, "Non riesco a scrivere nel canale della sfida. Avvisa lo staff.")
            return
        except discord.HTTPException:
            log.exception("Invio del beat non riuscito")
            await rispondi(interaction, "Discord ha rifiutato il messaggio (forse il file è troppo grande). Prova con un link.")
            return
        try:
            await messaggio.add_reaction(config.EMOJI_VOTO)
        except discord.HTTPException:
            log.warning("Non riesco ad aggiungere la reazione ai beat")

        vecchio = self.db.salva_partecipazione(sfida["id"], utente.id, canale.id, messaggio.id, titolo, adesso)
        self.db.segna_uso(utente.id, "sfida", adesso)
        if vecchio:
            try:
                await canale.get_partial_message(vecchio).delete()
            except discord.HTTPException:
                pass
        extra = " Ho sostituito il tuo beat precedente." if vecchio else ""
        await rispondi(interaction, f"Fatto! Il tuo beat è in gara: {messaggio.jump_url}{extra}")

    @sfida.command(name="stato", description="Guarda la sfida in corso")
    async def stato(self, interaction: discord.Interaction):
        sfida = self.db.sfida_aperta(interaction.guild_id)
        if sfida is None:
            await rispondi(interaction, "Adesso non c'è nessuna sfida in corso.")
            return
        n = self.db.numero_partecipanti(sfida["id"])
        e = costruisci_annuncio(
            sfida["tema"], sfida["dettagli"], sfida["premio"], sfida["scade_il"], menzione_canale_comandi(interaction.guild)
        )
        e.title = "🏆 Sfida in corso"
        e.add_field(name="👥 Beat in gara", value=str(n), inline=True)
        if sfida["message_id"]:
            url = link_messaggio(sfida["guild_id"], sfida["channel_id"], sfida["message_id"])
            e.add_field(name="🔗 Annuncio", value=f"[Vai al messaggio]({url})", inline=True)
        await interaction.response.send_message(embed=e, ephemeral=True)

    @sfida.command(name="classifica", description="Chi ha vinto più sfide")
    async def classifica(self, interaction: discord.Interaction):
        righe = []
        for i, r in enumerate(self.db.classifica(interaction.guild_id), start=1):
            medaglia = MEDAGLIE.get(i, f"{i}.")
            parola = "vittoria" if r["vittorie"] == 1 else "vittorie"
            righe.append(f"{medaglia} <@{r['user_id']}> — {r['vittorie']} {parola} ({r['voti']} {config.EMOJI_VOTO} in totale)")
        if not righe:
            await rispondi(interaction, "Nessuna sfida conclusa per ora: la classifica è ancora vuota!")
            return
        e = discord.Embed(title="🏆 Classifica delle sfide", description="\n".join(righe), color=config.COLORE_ORO)
        await interaction.response.send_message(embed=e, ephemeral=True)

    # --------------------------------------------------------- per lo staff

    @gestione.command(name="avvia", description="Lancia una nuova sfida")
    @app_commands.describe(
        tema="Il tema della sfida (se lo lasci vuoto lo scelgo io)",
        giorni="Quanti giorni dura (di solito 7)",
        premio="Cosa vince il primo classificato (facoltativo)",
        ruolo_da_avvisare="Ruolo da avvisare con una menzione (facoltativo)",
        canale="Dove pubblicarla (se vuoto: il canale beat-battle)",
    )
    async def avvia(
        self,
        interaction: discord.Interaction,
        tema: str | None = None,
        giorni: app_commands.Range[int, 1, 30] = 7,
        premio: str | None = None,
        ruolo_da_avvisare: discord.Role | None = None,
        canale: discord.TextChannel | None = None,
    ):
        if not e_staff(interaction.user):
            await rispondi(interaction, "Questo comando è solo per lo staff.")
            return
        await interaction.response.defer(ephemeral=True)
        guild = interaction.guild

        aperta = self.db.sfida_aperta(guild.id)
        if aperta:
            await rispondi(
                interaction,
                f"C'è già una sfida aperta: **{aperta['tema']}** (finisce <t:{aperta['scade_il']}:R>). "
                "Chiudila prima con `/sfida-gestione chiudi`.",
            )
            return
        canale = canale or canale_per_chiave(guild, "beat-battle")
        if canale is None:
            await rispondi(interaction, "Non trovo il canale beat-battle: scegli tu il canale con l'opzione `canale`.")
            return
        mancanti = permessi_mancanti(canale.permissions_for(guild.me), PERMESSI_ANNUNCIO)
        if mancanti:
            await rispondi(interaction, f"In {canale.mention} al bot mancano questi permessi: {', '.join(mancanti)}.")
            return
        if contiene_invito(tema, premio):
            await rispondi(interaction, "I link d'invito ad altri server non sono ammessi.")
            return

        if tema and tema.strip():
            titolo, dettagli = tronca(tema, 100), None
        else:
            titolo, dettagli = music.tema_casuale()
        adesso = int(time.time())
        scade_il = adesso + giorni * 86400
        try:
            sfida_id = self.db.crea_sfida(
                guild.id, canale.id, titolo, scade_il,
                creata_da=interaction.user.id, dettagli=dettagli, premio=tronca(premio or "", 300) or None, now=adesso,
            )
        except SfidaGiaAperta:
            await rispondi(interaction, "C'è già una sfida aperta.")
            return

        embed = costruisci_annuncio(titolo, dettagli, premio, scade_il, menzione_canale_comandi(guild))
        try:
            if ruolo_da_avvisare:
                messaggio = await canale.send(
                    content=ruolo_da_avvisare.mention,
                    embed=embed,
                    allowed_mentions=discord.AllowedMentions(roles=[ruolo_da_avvisare]),
                )
            else:
                messaggio = await canale.send(embed=embed)
        except discord.HTTPException:
            log.exception("Non riesco a pubblicare l'annuncio")
            self.db.chiudi_sfida(sfida_id, stato="annullata")
            await rispondi(interaction, "Non sono riuscito a pubblicare l'annuncio. Controlla i permessi con `/bot-controllo`.")
            return
        self.db.imposta_messaggio_sfida(sfida_id, messaggio.id)
        await rispondi(interaction, f"Fatto! La sfida è partita: {messaggio.jump_url}")

    @gestione.command(name="chiudi", description="Chiudi la sfida adesso e annuncia il vincitore")
    async def chiudi(self, interaction: discord.Interaction):
        if not e_staff(interaction.user):
            await rispondi(interaction, "Questo comando è solo per lo staff.")
            return
        await interaction.response.defer(ephemeral=True)
        sfida = self.db.sfida_aperta(interaction.guild_id)
        if sfida is None:
            await rispondi(interaction, "Non c'è nessuna sfida aperta.")
            return
        esito = await self.chiudi_sfida(sfida["id"], manuale=True)
        if esito is None:
            await rispondi(interaction, "Questa sfida era già stata chiusa.")
        elif not esito.pubblicato:
            await rispondi(interaction, "Ho chiuso la sfida, ma non sono riuscito a scrivere i risultati nel canale. Controlla `/bot-controllo`.")
        else:
            await rispondi(interaction, "Fatto! Ho chiuso la sfida e pubblicato i risultati. 🏁")

    @gestione.command(name="annulla", description="Annulla la sfida in corso senza vincitore")
    async def annulla(self, interaction: discord.Interaction):
        if not e_staff(interaction.user):
            await rispondi(interaction, "Questo comando è solo per lo staff.")
            return
        await interaction.response.defer(ephemeral=True)
        sfida = self.db.sfida_aperta(interaction.guild_id)
        if sfida is None:
            await rispondi(interaction, "Non c'è nessuna sfida aperta.")
            return
        self.db.chiudi_sfida(sfida["id"], stato="annullata")
        if sfida["message_id"]:
            canale = await self._canale(sfida["channel_id"])
            if canale is not None:
                try:
                    messaggio = await canale.fetch_message(sfida["message_id"])
                    nuovo = discord.Embed(
                        title="❌ Sfida annullata",
                        description=f"La sfida **{sfida['tema']}** è stata annullata dallo staff.",
                        color=config.COLORE_ERRORE,
                    )
                    await messaggio.edit(embed=nuovo)
                except discord.HTTPException:
                    pass
        await rispondi(interaction, "Fatto: la sfida è stata annullata.")

    # --------------------------------------------------- chiusura e controlli

    async def chiudi_sfida(self, sfida_id, *, adesso=None, manuale=False):
        """Conta i voti, pubblica i risultati e chiude la sfida. None se era già chiusa."""
        async with self._lock:
            sfida = self.db.sfida_per_id(sfida_id)
            if sfida is None or sfida["stato"] != "aperta":
                return None
            adesso = int(time.time() if adesso is None else adesso)
            canale = await self._canale(sfida["channel_id"])

            voti, link = {}, {}
            if canale is not None:
                for p in self.db.partecipazioni(sfida_id):
                    try:
                        messaggio = await canale.fetch_message(p["message_id"])
                    except discord.NotFound:
                        continue  # beat cancellato: non partecipa più
                    except discord.HTTPException:
                        log.exception("Non riesco a leggere il beat %s", p["message_id"])
                        continue
                    voti[p["user_id"]] = await conta_voti(messaggio, p["user_id"])
                    link[p["user_id"]] = link_messaggio(sfida["guild_id"], p["channel_id"], p["message_id"])

            classifica = graduatoria(voti)
            vincitori = [(u, n) for u, n, posizione in classifica if posizione == 1 and n > 0]
            in_ritardo = (not manuale) and adesso - sfida["scade_il"] > 300
            embed = costruisci_risultati(sfida["tema"], sfida["premio"], classifica, link, in_ritardo)
            testo = testo_vincitori(vincitori, bool(classifica))

            pubblicato = False
            if canale is not None:
                try:
                    menzioni = discord.AllowedMentions(users=[discord.Object(id=u) for u, _ in vincitori]) if vincitori else None
                    await canale.send(content=testo, embed=embed, allowed_mentions=menzioni)
                    pubblicato = True
                except discord.HTTPException:
                    log.exception("Non riesco a pubblicare i risultati della sfida")

            self.db.salva_vincitori(sfida_id, vincitori)
            self.db.chiudi_sfida(sfida_id, now=adesso)
            return Esito(classifica, vincitori, pubblicato)

    async def invia_promemoria(self, sfida):
        self.db.segna_promemoria(sfida["id"])
        canale = await self._canale(sfida["channel_id"])
        if canale is None:
            return
        guild = getattr(canale, "guild", None)
        comandi = menzione_canale_comandi(guild) if guild is not None else None
        dove = f"vai in {comandi} e scrivi" if comandi else "scrivi"
        try:
            await canale.send(
                f"⏰ **Ultime 24 ore!** La sfida «{sfida['tema']}» si chiude <t:{sfida['scade_il']}:R>. "
                f"Non hai ancora mandato il tuo beat? {dove.capitalize()} `/sfida partecipa`! 🎧"
            )
        except discord.HTTPException:
            log.warning("Non riesco a mandare il promemoria della sfida")

    @tasks.loop(seconds=60)
    async def controllo(self):
        try:
            adesso = int(time.time())
            for s in self.db.sfide_scadute(adesso):
                await self.chiudi_sfida(s["id"])
            for s in self.db.sfide_da_ricordare(adesso):
                await self.invia_promemoria(s)
        except Exception:
            log.exception("Errore nel controllo delle sfide")

    @controllo.before_loop
    async def prima_del_controllo(self):
        await self.bot.wait_until_ready()


async def setup(bot):
    await bot.add_cog(SfidaCog(bot))
