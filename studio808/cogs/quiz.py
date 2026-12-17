"""Quiz musicale: una domanda con quattro risposte, punti per chi indovina e classifica."""

import json
import logging
import random
import time

import discord
from discord import app_commands, ui
from discord.ext import commands, tasks

from .. import config
from ..contenuti import QUIZ, scegli_indice
from ..utilita import e_staff, permessi_mancanti, rispondi

log = logging.getLogger("studio808.quiz")

LETTERE = ("A", "B", "C", "D")
_ID_RISPOSTA = "s808:quiz:"
PERMESSI_QUIZ = ("view_channel", "send_messages", "embed_links", "read_message_history")
K_USATI = "quiz_usati"
MEDAGLIE = {1: "🥇", 2: "🥈", 3: "🥉"}
PUNTI_BONUS_PRIMO = 1


# ----------------------------------------------------------------------------
# Messaggi
# ----------------------------------------------------------------------------


def costruisci_quiz(quiz, ordine, scade_il) -> discord.Embed:
    righe = [f"**{LETTERE[pos]})** {quiz.opzioni[originale]}" for pos, originale in enumerate(ordine)]
    e = discord.Embed(
        title=f"🎯 Quiz musicale · {quiz.categoria}",
        description=f"**{quiz.domanda}**\n\n" + "\n".join(righe),
        color=config.COLORE,
    )
    e.add_field(name="⏳ Tempo", value=f"Rispondi con i pulsanti: si chiude <t:{scade_il}:R>.", inline=False)
    e.set_footer(text=f"1 punto per chi indovina, +{PUNTI_BONUS_PRIMO} al più veloce · /quiz classifica")
    return e


def punteggi_del_quiz(risposte, corretta_visibile: int):
    """risposte: [(user_id, scelta)] in ordine di arrivo. Restituisce [(user_id, punti, giusta?)].

    1 punto a chi indovina, +1 al primo che ha indovinato.
    """
    risultati = []
    primo_dato = False
    for user_id, scelta in risposte:
        giusta = scelta == corretta_visibile
        punti = 0
        if giusta:
            punti = 1 + (0 if primo_dato else PUNTI_BONUS_PRIMO)
            primo_dato = True
        risultati.append((user_id, punti, giusta))
    return risultati


def costruisci_risultato(quiz, ordine, risultati) -> discord.Embed:
    corretta = ordine.index(0)
    righe = []
    for pos, originale in enumerate(ordine):
        segno = "✅" if pos == corretta else "▫️"
        righe.append(f"{segno} **{LETTERE[pos]})** {quiz.opzioni[originale]}")
    giusti = [r for r in risultati if r[2]]
    e = discord.Embed(
        title=f"🎯 Quiz concluso · {quiz.categoria}",
        description=f"**{quiz.domanda}**\n\n" + "\n".join(righe),
        color=config.COLORE_ORO if giusti else config.COLORE,
    )
    e.add_field(name="💡 Lo sapevi?", value=quiz.spiegazione, inline=False)
    if giusti:
        elenco = ", ".join(f"<@{u}>" + (" ⚡" if i == 0 else "") for i, (u, _, _) in enumerate(giusti))
        e.add_field(name=f"🏆 Hanno indovinato ({len(giusti)} su {len(risultati)})", value=elenco, inline=False)
    elif risultati:
        e.add_field(name="😅 Nessuno ha indovinato", value=f"Hanno risposto in {len(risultati)}, ma la risposta era un'altra!", inline=False)
    else:
        e.add_field(name="😴 Nessuna risposta", value="Nessuno ha risposto stavolta.", inline=False)
    e.set_footer(text="⚡ = il più veloce · /quiz gioca per un'altra domanda")
    return e


def costruisci_classifica_quiz(righe) -> discord.Embed:
    e = discord.Embed(title="🏆 Classifica del quiz musicale", color=config.COLORE_ORO)
    if not righe:
        e.description = "Nessuno ha ancora giocato. Lancia il primo quiz con `/quiz gioca`! 🎯"
        return e
    testo = []
    for posizione, r in enumerate(righe, start=1):
        medaglia = MEDAGLIE.get(posizione, f"**{posizione}.**")
        percentuale = round(100 * r["giuste"] / r["giocate"]) if r["giocate"] else 0
        testo.append(f"{medaglia} <@{r['user_id']}> — **{r['punti']}** punti · {r['giuste']}/{r['giocate']} giuste ({percentuale}%)")
    e.description = "\n".join(testo)
    e.set_footer(text="Punti: 1 per risposta giusta, +1 al più veloce.")
    return e


# ----------------------------------------------------------------------------
# I pulsanti (funzionano anche dopo un riavvio del bot)
# ----------------------------------------------------------------------------


class _BottoneRisposta(ui.Button):
    def __init__(self, posizione):
        super().__init__(style=discord.ButtonStyle.primary, label=LETTERE[posizione], custom_id=_ID_RISPOSTA + str(posizione))
        self.posizione = posizione

    async def callback(self, interaction: discord.Interaction):
        db = interaction.client.db
        riga = db.quiz(interaction.message.id) if interaction.message is not None else None
        adesso = int(time.time())
        if riga is None or riga["chiuso"] or adesso >= riga["scade_il"]:
            await rispondi(interaction, "Questo quiz è già finito. Scrivi `/quiz gioca` per un altro! 🎯")
            return
        if db.rispondi_quiz(riga["message_id"], interaction.user.id, self.posizione, adesso):
            await rispondi(interaction, f"Risposta **{LETTERE[self.posizione]}** registrata! Scopri se è giusta quando il tempo finisce. ⏳")
        else:
            await rispondi(interaction, "Hai già risposto a questo quiz: la prima risposta è quella che conta. 😉")


class QuizView(ui.View):
    def __init__(self):
        super().__init__(timeout=None)
        for posizione in range(4):
            self.add_item(_BottoneRisposta(posizione))


# ----------------------------------------------------------------------------
# I comandi
# ----------------------------------------------------------------------------


class QuizCog(commands.Cog):
    quiz = app_commands.Group(name="quiz", description="Il quiz musicale", guild_only=True)

    def __init__(self, bot):
        self.bot = bot
        self.db = bot.db

    async def cog_load(self):
        self.bot.add_view(QuizView())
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

    @quiz.command(name="gioca", description="Lancia una domanda del quiz musicale in questo canale")
    async def gioca(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        canale, utente = interaction.channel, interaction.user
        if self.db.quiz_aperto_nel_canale(canale.id) is not None:
            await rispondi(interaction, "C'è già un quiz in corso in questo canale: rispondi a quello! 🎯")
            return
        if not e_staff(utente):
            attesa = self.db.secondi_di_attesa(utente.id, "quiz", config.LIMITI["quiz"])
            if attesa:
                await rispondi(interaction, f"Piano! Potrai lanciare un altro quiz <t:{int(time.time()) + attesa}:R>.")
                return
        if permessi_mancanti(canale.permissions_for(interaction.guild.me), PERMESSI_QUIZ):
            await rispondi(interaction, "Il bot non può scrivere in questo canale: prova in un altro o avvisa lo staff.")
            return

        indice, usati = scegli_indice(len(QUIZ), self.db.leggi_lista(K_USATI))
        ordine = list(range(4))
        random.shuffle(ordine)
        scade_il = int(time.time()) + config.DURATA_QUIZ
        try:
            messaggio = await canale.send(embed=costruisci_quiz(QUIZ[indice], ordine, scade_il), view=QuizView())
        except discord.HTTPException:
            log.exception("Invio del quiz non riuscito")
            await rispondi(interaction, "Discord ha rifiutato il messaggio. Riprova tra poco. 🙏")
            return
        self.db.scrivi_lista(K_USATI, usati)
        self.db.crea_quiz(messaggio.id, canale.id, indice, ordine, scade_il, utente.id)
        self.db.segna_uso(utente.id, "quiz")
        await rispondi(interaction, f"Quiz lanciato! Hanno {config.DURATA_QUIZ} secondi per rispondere. 🎯")

    @quiz.command(name="classifica", description="Chi sa più cose di musica?")
    @app_commands.describe(pubblico="Mostra la classifica a tutti nel canale")
    async def classifica(self, interaction: discord.Interaction, pubblico: bool = False):
        embed = costruisci_classifica_quiz(self.db.classifica_quiz(10))
        await interaction.response.send_message(embed=embed, ephemeral=not pubblico)

    # ------------------------------------------------------------ chiusura

    async def chiudi(self, riga):
        """Chiude un quiz scaduto: dà i punti e mostra la risposta giusta. Si può chiamare più volte: i punti si danno una volta sola."""
        if not self.db.chiudi_quiz(riga["message_id"]):
            return
        quiz = QUIZ[riga["domanda_idx"]]
        ordine = json.loads(riga["ordine"])
        risultati = punteggi_del_quiz(self.db.risposte_quiz(riga["message_id"]), ordine.index(0))
        self.db.assegna_punti_quiz(risultati)
        canale = await self._canale(riga["channel_id"])
        if canale is None:
            return
        try:
            await canale.get_partial_message(riga["message_id"]).edit(
                embed=costruisci_risultato(quiz, ordine, risultati), view=None
            )
        except discord.HTTPException:
            log.warning("Non riesco ad aggiornare il messaggio del quiz")

    @tasks.loop(seconds=5)
    async def controllo(self):
        try:
            for riga in self.db.quiz_scaduti(int(time.time())):
                await self.chiudi(riga)
        except Exception:
            log.exception("Errore nel controllo dei quiz")

    @controllo.before_loop
    async def prima_del_controllo(self):
        await self.bot.wait_until_ready()


async def setup(bot):
    await bot.add_cog(QuizCog(bot))
