"""Prova il quiz musicale: lancio, risposte, punti e classifica."""

import asyncio
import json
import time

import discord
import pytest

from studio808 import config
from studio808.cogs import quiz
from studio808.cogs.quiz import QuizCog, QuizView, punteggi_del_quiz
from studio808.contenuti import QUIZ
from studio808.db import Database

from fakes import FakeBot, FakeChannel, FakeGuild, FakeInteraction, FakeMessage, FakeUser


def esegui(coro):
    return asyncio.run(coro)


class Scenario:
    def __init__(self):
        self.db = Database(":memory:")
        self.bot_user = FakeUser(999, "bot", bot=True)
        self.canale = FakeChannel("quiz-musicale", bot_user=self.bot_user)
        self.altro_canale = FakeChannel("chat", bot_user=self.bot_user)
        self.guild = FakeGuild([self.canale, self.altro_canale], me=self.bot_user)
        self.bot = FakeBot(self.db, [self.canale, self.altro_canale])
        self.cog = QuizCog(self.bot)
        self.utenti = [FakeUser(10 + n, f"Utente{n}") for n in range(5)]
        self.staff = FakeUser(1, "mod", staff=True)

    def inter(self, utente=None, canale=None, messaggio=None):
        return FakeInteraction(utente or self.utenti[0], self.guild, canale or self.canale, self.bot, messaggio)

    def lancia(self, utente=None, canale=None):
        i = self.inter(utente, canale)
        esegui(self.cog.gioca.callback(self.cog, i))
        return i

    def quiz_in_corso(self, canale=None):
        canale = canale or self.canale
        return canale.sent[-1]

    def rispondi(self, messaggio, utente, posizione):
        async def corsa():
            vista = QuizView()
            i = self.inter(utente, messaggio=messaggio)
            await vista.children[posizione].callback(i)
            return i

        return esegui(corsa())

    def posizione_giusta(self, messaggio):
        return json.loads(self.db.quiz(messaggio.id)["ordine"]).index(0)


@pytest.fixture
def s():
    sc = Scenario()
    yield sc
    sc.db.close()


# ----------------------------------------------------------------- punti


def test_punti_del_quiz():
    risposte = [(1, 2), (2, 0), (3, 2), (4, 1), (5, 2)]
    assert punteggi_del_quiz(risposte, 2) == [(1, 2, True), (2, 0, False), (3, 1, True), (4, 0, False), (5, 1, True)]
    assert punteggi_del_quiz([(1, 0)], 3) == [(1, 0, False)]
    assert punteggi_del_quiz([], 0) == []


# ----------------------------------------------------------------- lancio


def test_lancia_un_quiz(s):
    i = s.lancia()
    m = s.quiz_in_corso()
    assert isinstance(m.view, QuizView) and "Quiz musicale" in m.embed.title
    riga = s.db.quiz(m.id)
    assert riga["channel_id"] == s.canale.id and riga["chiuso"] == 0 and riga["creato_da"] == 10
    assert sorted(json.loads(riga["ordine"])) == [0, 1, 2, 3]
    assert abs(riga["scade_il"] - (time.time() + config.DURATA_QUIZ)) < 5
    assert str(config.DURATA_QUIZ) in i.ultimo_testo()
    domanda = QUIZ[riga["domanda_idx"]]
    assert domanda.domanda in m.embed.description
    for lettera in "ABCD":
        assert f"**{lettera})**" in m.embed.description


def test_il_quiz_mostra_le_risposte_mescolate_ma_tutte(s):
    s.lancia()
    m = s.quiz_in_corso()
    riga = s.db.quiz(m.id)
    domanda = QUIZ[riga["domanda_idx"]]
    for opzione in domanda.opzioni:
        assert opzione in m.embed.description


def test_un_solo_quiz_per_canale_alla_volta(s):
    s.lancia()
    i = s.lancia(s.utenti[1])
    assert "già un quiz in corso" in i.ultimo_testo() and len(s.canale.sent) == 1
    s.lancia(s.utenti[1], canale=s.altro_canale)  # in un altro canale si può
    assert len(s.altro_canale.sent) == 1


def test_attesa_tra_un_quiz_e_l_altro(s):
    s.lancia()
    s.db.chiudi_quiz(s.quiz_in_corso().id)
    i = s.lancia()
    assert "otrai lanciare un altro quiz" in i.ultimo_testo() and len(s.canale.sent) == 1
    s.lancia(s.staff)  # lo staff non aspetta
    assert len(s.canale.sent) == 2


def test_quiz_senza_permessi_o_con_errore(s):
    s.canale.permessi = discord.Permissions(view_channel=True)
    i = s.lancia()
    assert "non può scrivere" in i.ultimo_testo() and not s.canale.sent
    s.canale.permessi = discord.Permissions.all()
    s.canale.blocca_invio = True
    i = s.lancia()
    assert "rifiutato" in i.ultimo_testo() and s.db.secondi_di_attesa(10, "quiz", 10**6) == 0


def test_le_domande_non_si_ripetono(s):
    visti = set()
    for n in range(len(QUIZ)):
        s.lancia(s.staff)
        riga = s.db.quiz(s.quiz_in_corso().id)
        visti.add(riga["domanda_idx"])
        s.db.chiudi_quiz(riga["message_id"])
    assert len(visti) == len(QUIZ)


# --------------------------------------------------------------- risposte


def test_rispondere(s):
    s.lancia()
    m = s.quiz_in_corso()
    i = s.rispondi(m, s.utenti[1], 2)
    assert "Risposta **C** registrata" in i.ultimo_testo()
    i = s.rispondi(m, s.utenti[1], 0)
    assert "già risposto" in i.ultimo_testo()
    assert [(r["user_id"], r["scelta"]) for r in s.db.risposte_quiz(m.id)] == [(11, 2)]


def test_non_si_risponde_a_un_quiz_finito(s):
    s.lancia()
    m = s.quiz_in_corso()
    s.db.chiudi_quiz(m.id)
    assert "già finito" in s.rispondi(m, s.utenti[1], 0).ultimo_testo()
    # scaduto ma non ancora chiuso dal controllo
    s.lancia(s.staff, canale=s.altro_canale)
    m2 = s.quiz_in_corso(s.altro_canale)
    s.db.conn.execute("UPDATE quiz_attivi SET scade_il = 1 WHERE message_id = ?", (m2.id,))
    assert "già finito" in s.rispondi(m2, s.utenti[1], 0).ultimo_testo()
    assert s.db.risposte_quiz(m2.id) == []


def test_messaggio_sconosciuto(s):
    i = s.rispondi(FakeMessage(s.canale), s.utenti[1], 0)
    assert "già finito" in i.ultimo_testo()


def test_la_vista_dei_quiz_e_persistente(s):
    async def corsa():
        v = QuizView()
        return v.is_persistent(), [b.custom_id for b in v.children], [b.label for b in v.children]

    persistente, ids, etichette = esegui(corsa())
    assert persistente and ids == [f"s808:quiz:{n}" for n in range(4)] and etichette == ["A", "B", "C", "D"]
    esegui(s.cog.cog_load())
    assert any(isinstance(v, QuizView) for v in s.bot.viste)
    s.cog.controllo.cancel()


# -------------------------------------------------------------- chiusura


def gioca_una_partita(s):
    """Tre persone rispondono: due giuste (la 11 per prima) e una sbagliata."""
    s.lancia()
    m = s.quiz_in_corso()
    giusta = s.posizione_giusta(m)
    sbagliata = (giusta + 1) % 4
    s.rispondi(m, s.utenti[2], giusta)    # utente 12: prima, giusta
    s.rispondi(m, s.utenti[1], sbagliata)  # utente 11: sbagliata
    s.rispondi(m, s.utenti[3], giusta)    # utente 13: giusta
    return m


def test_chiusura_assegna_i_punti_e_mostra_la_risposta(s):
    m = gioca_una_partita(s)
    riga = s.db.quiz(m.id)
    esegui(s.cog.chiudi(riga))
    p = {r["user_id"]: (r["punti"], r["giuste"], r["giocate"]) for r in s.db.classifica_quiz()}
    assert p == {12: (2, 1, 1), 13: (1, 1, 1), 11: (0, 0, 1)}
    e = m.embed
    assert "Quiz concluso" in e.title and m.view is None
    campi = {f.name: f.value for f in e.fields}
    assert campi["💡 Lo sapevi?"] == QUIZ[riga["domanda_idx"]].spiegazione
    nome_giusti = next(n for n in campi if n.startswith("🏆"))
    assert "(2 su 3)" in nome_giusti and campi[nome_giusti] == "<@12> ⚡, <@13>"
    assert e.description.count("✅") == 1


def test_la_chiusura_si_fa_una_volta_sola(s):
    m = gioca_una_partita(s)
    riga = s.db.quiz(m.id)
    esegui(s.cog.chiudi(riga))
    esegui(s.cog.chiudi(riga))
    assert {r["user_id"]: r["punti"] for r in s.db.classifica_quiz()}[12] == 2


def test_chiusura_senza_risposte_o_senza_indovinati(s):
    s.lancia()
    m = s.quiz_in_corso()
    esegui(s.cog.chiudi(s.db.quiz(m.id)))
    assert "Nessuna risposta" in [f.name for f in m.embed.fields][-1] and s.db.classifica_quiz() == []
    s.lancia(s.staff)
    m2 = s.quiz_in_corso()
    s.rispondi(m2, s.utenti[1], (s.posizione_giusta(m2) + 1) % 4)
    esegui(s.cog.chiudi(s.db.quiz(m2.id)))
    assert "Nessuno ha indovinato" in m2.embed.fields[-1].name
    assert s.db.punteggio_quiz(11)["giocate"] == 1 and s.db.punteggio_quiz(11)["punti"] == 0


def test_il_ciclo_chiude_i_quiz_scaduti_anche_dopo_un_riavvio(s):
    m = gioca_una_partita(s)
    s.db.conn.execute("UPDATE quiz_attivi SET scade_il = 1 WHERE message_id = ?", (m.id,))
    esegui(s.cog.controllo.coro(s.cog))
    assert s.db.quiz(m.id)["chiuso"] == 1 and "Quiz concluso" in m.embed.title and len(s.db.classifica_quiz()) == 3


def test_il_ciclo_non_tocca_i_quiz_ancora_aperti(s):
    s.lancia()
    esegui(s.cog.controllo.coro(s.cog))
    assert s.db.quiz(s.quiz_in_corso().id)["chiuso"] == 0


def test_messaggio_cancellato_i_punti_si_danno_lo_stesso(s):
    m = gioca_una_partita(s)
    del s.canale.messages[m.id]
    esegui(s.cog.chiudi(s.db.quiz(m.id)))
    assert len(s.db.classifica_quiz()) == 3


def test_canale_sparito_non_blocca(s):
    m = gioca_una_partita(s)
    s.bot._canali.clear()
    esegui(s.cog.chiudi(s.db.quiz(m.id)))
    assert s.db.quiz(m.id)["chiuso"] == 1 and len(s.db.classifica_quiz()) == 3


# ------------------------------------------------------------ classifica


def test_classifica_vuota_e_piena(s):
    i = s.inter()
    esegui(s.cog.classifica.callback(s.cog, i, False))
    assert "Nessuno ha ancora giocato" in i.response.inviati[0]["embed"].description
    m = gioca_una_partita(s)
    esegui(s.cog.chiudi(s.db.quiz(m.id)))
    i = s.inter()
    esegui(s.cog.classifica.callback(s.cog, i, True))
    e = i.response.inviati[0]["embed"]
    righe = e.description.split("\n")
    assert righe[0].startswith("🥇 <@12> — **2** punti · 1/1 giuste (100%)")
    assert righe[1].startswith("🥈 <@13>") and righe[2].startswith("🥉 <@11>") and "0/1 giuste (0%)" in righe[2]
    assert i.response.inviati[0]["ephemeral"] is False


def test_ogni_quiz_entra_in_un_embed():
    for indice, q in enumerate(QUIZ):
        ordine = [3, 2, 1, 0]
        e = quiz.costruisci_quiz(q, ordine, int(time.time()) + 30)
        assert len(e) < 6000 and len(e.description) < 4096
        r = quiz.costruisci_risultato(q, ordine, [(1, 2, True), (2, 0, False)])
        assert len(r) < 6000 and r.description.count("✅") == 1
        assert f"**{quiz.LETTERE[ordine.index(0)]})** {q.opzioni[0]}" in r.description
