"""Prova una sfida intera (annuncio, beat, voti, vincitore) con finti oggetti Discord."""

import asyncio
import time

import discord
import pytest

from studio808 import config
from studio808.cogs.sfida import SfidaCog
from studio808.db import Database

from fakes import FakeAttachment, FakeBot, FakeChannel, FakeGuild, FakeInteraction, FakeUser

VOTO = config.EMOJI_VOTO


def esegui(coro):
    return asyncio.run(coro)


class Scenario:
    def __init__(self):
        self.db = Database(":memory:")
        self.bot_user = FakeUser(999, "bot", bot=True)
        self.canale = FakeChannel("🥁・beat-battle", bot_user=self.bot_user)
        self.altro = FakeChannel("chat-generale", bot_user=self.bot_user)
        self.comandi = FakeChannel("🤖・comandi-bot", bot_user=self.bot_user)
        self.guild = FakeGuild([self.altro, self.comandi, self.canale], me=self.bot_user)
        self.bot = FakeBot(self.db, [self.canale, self.altro, self.comandi])
        self.cog = SfidaCog(self.bot)
        self.staff = FakeUser(1, "mod", staff=True)
        self.utenti = {i: FakeUser(i, f"utente{i}") for i in (10, 20, 30, 40)}

    def inter(self, utente):
        return FakeInteraction(utente, self.guild)

    def avvia(self, **kw):
        i = self.inter(self.staff)
        argomenti = dict(tema="Notte in città", giorni=7, premio=None, ruolo_da_avvisare=None, canale=None)
        argomenti.update(kw)
        esegui(self.cog.avvia.callback(self.cog, i, **argomenti))
        return i

    def partecipa(self, id_utente, **kw):
        i = self.inter(self.utenti[id_utente])
        argomenti = dict(link="https://soundcloud.com/u/beat", file=None, titolo="Il mio beat")
        argomenti.update(kw)
        esegui(self.cog.partecipa.callback(self.cog, i, **argomenti))
        return i

    def libera_limiti(self):
        self.db.conn.execute("DELETE FROM limiti")

    def messaggio_di(self, id_utente):
        riga = [p for p in self.db.partecipazioni(self.db.sfida_aperta(1)["id"]) if p["user_id"] == id_utente][0]
        return self.canale.messages[riga["message_id"]]

    def vota(self, id_utente, *votanti):
        self.messaggio_di(id_utente).metti_voti(VOTO, [self.bot_user, *votanti])

    def chiudi(self, **kw):
        sid = self.db.sfida_aperta(1)["id"]
        return esegui(self.cog.chiudi_sfida(sid, **kw))


@pytest.fixture
def s():
    sc = Scenario()
    yield sc
    sc.db.close()


def test_solo_lo_staff_avvia_la_sfida(s):
    i = s.inter(s.utenti[10])
    esegui(s.cog.avvia.callback(s.cog, i, tema="X", giorni=7, premio=None, ruolo_da_avvisare=None, canale=None))
    assert "solo per lo staff" in i.ultimo_testo()
    assert s.db.sfida_aperta(1) is None and not s.canale.sent


def test_avvio_pubblica_l_annuncio(s):
    i = s.avvia(premio="Un mese di plugin")
    sfida = s.db.sfida_aperta(1)
    assert sfida["tema"] == "Notte in città" and sfida["premio"] == "Un mese di plugin"
    assert sfida["channel_id"] == s.canale.id and sfida["message_id"] == s.canale.sent[0].id
    assert abs(sfida["scade_il"] - (time.time() + 7 * 86400)) < 5
    embed = s.canale.sent[0].embed
    assert embed.title == "🏆 Sfida della settimana" and "Notte in città" in embed.description
    nomi = [f.name for f in embed.fields]
    assert "📅 Scadenza" in nomi and "🎁 Premio" in nomi and "🎧 Come partecipare" in nomi
    assert s.canale.sent[0].jump_url in i.ultimo_testo()
    assert not s.altro.sent  # niente nel canale sbagliato
    come = [f.value for f in embed.fields if f.name == "🎧 Come partecipare"][0]
    assert come.startswith(f"Vai in {s.comandi.mention} e scrivi `/sfida partecipa`")


def test_senza_canale_comandi_l_annuncio_non_lo_nomina(s):
    s.guild.text_channels = [s.altro, s.canale]
    s.avvia()
    come = [f.value for f in s.canale.sent[0].embed.fields if f.name == "🎧 Come partecipare"][0]
    assert come.startswith("Scrivi `/sfida partecipa`")


def test_tema_a_sorpresa_se_vuoto(s):
    s.avvia(tema=None)
    sfida = s.db.sfida_aperta(1)
    assert sfida["tema"] and sfida["dettagli"] and "BPM" in sfida["dettagli"]


def test_non_si_avviano_due_sfide(s):
    s.avvia()
    i = s.avvia(tema="Seconda")
    assert "C'è già una sfida aperta" in i.ultimo_testo()
    assert len(s.canale.sent) == 1


def test_ruolo_da_avvisare_viene_menzionato(s):
    class Ruolo:
        mention = "<@&77>"
        id = 77

    s.avvia(ruolo_da_avvisare=Ruolo())
    assert s.canale.sent[0].content == "<@&77>"


def test_canale_non_trovato_o_senza_permessi(s):
    s.guild.text_channels = [s.altro]
    i = s.avvia()
    assert "Non trovo il canale" in i.ultimo_testo()
    s.guild.text_channels = [s.altro, s.canale]
    s.canale.permessi = discord.Permissions(view_channel=True)
    i = s.avvia()
    assert "mancano questi permessi" in i.ultimo_testo() and "Invia messaggi" in i.ultimo_testo()
    assert s.db.sfida_aperta(1) is None


def test_se_l_annuncio_fallisce_la_sfida_non_resta_aperta(s):
    s.canale.blocca_invio = True
    i = s.avvia()
    assert "Non sono riuscito a pubblicare" in i.ultimo_testo()
    assert s.db.sfida_aperta(1) is None
    s.canale.blocca_invio = False
    s.avvia()  # adesso si può rifare
    assert s.db.sfida_aperta(1) is not None


def test_partecipare_senza_sfida(s):
    i = s.partecipa(10)
    assert "nessuna sfida aperta" in i.ultimo_testo()


def test_partecipare_con_un_link(s):
    s.avvia()
    i = s.partecipa(10, titolo="Il *mio* beat")
    msg = s.messaggio_di(10)
    assert "<@10>" in msg.content and "https://soundcloud.com/u/beat" in msg.content
    assert "\\*mio\\*" in msg.content  # markdown neutralizzato
    assert [r.emoji for r in msg.reactions] == [VOTO]
    assert msg.jump_url in i.ultimo_testo()
    assert s.db.numero_partecipanti(s.db.sfida_aperta(1)["id"]) == 1


def test_partecipare_con_un_file(s):
    s.avvia()
    s.partecipa(10, link=None, file=FakeAttachment("beat.wav", "audio/wav", 5000))
    assert s.messaggio_di(10).file == "FILE:beat.wav"


def test_regole_di_partecipazione(s):
    s.avvia()
    casi = [
        (dict(link=None, file=None), "almeno un link"),
        (dict(link="non-un-link"), "link non sembra valido"),
        (dict(link=None, file=FakeAttachment("foto.png", "image/png")), "deve essere audio"),
        (dict(link=None, file=FakeAttachment("beat.mp3", "audio/mpeg", 50 * 1024 * 1024)), "troppo grande"),
        (dict(titolo="vieni su discord.gg/abc"), "link d'invito"),
    ]
    for argomenti, atteso in casi:
        i = s.partecipa(10, **argomenti)
        assert atteso in i.ultimo_testo(), (argomenti, i.messaggi())
    assert not [m for m in s.canale.sent[1:]]  # nessun beat pubblicato
    assert s.db.numero_partecipanti(s.db.sfida_aperta(1)["id"]) == 0


def test_un_beat_a_testa_il_nuovo_sostituisce_il_vecchio(s):
    s.avvia()
    s.partecipa(10, titolo="Vecchio")
    vecchio = s.messaggio_di(10)
    i = s.partecipa(10, titolo="Nuovo")
    assert "Piano" in i.ultimo_testo()  # limite di 5 minuti tra un invio e l'altro
    s.libera_limiti()
    i = s.partecipa(10, titolo="Nuovo")
    assert "sostituito" in i.ultimo_testo()
    assert vecchio.id not in s.canale.messages
    assert "Nuovo" in s.messaggio_di(10).content
    assert s.db.numero_partecipanti(s.db.sfida_aperta(1)["id"]) == 1


def test_partecipare_a_sfida_scaduta(s):
    s.avvia()
    s.db.conn.execute("UPDATE sfide SET scade_il = ?", (int(time.time()) - 10,))
    assert "nessuna sfida aperta" in s.partecipa(10).ultimo_testo()


def test_errore_di_discord_durante_l_invio(s):
    s.avvia()
    s.canale.blocca_invio = True
    i = s.partecipa(10)
    assert "Non riesco a scrivere" in i.ultimo_testo()
    assert s.db.numero_partecipanti(s.db.sfida_aperta(1)["id"]) == 0


def test_chiusura_con_un_vincitore(s):
    s.avvia(premio="Il premio")
    for u in (10, 20, 30):
        s.partecipa(u)
        s.libera_limiti()
    # 10 prende 2 voti veri (il suo voto e quello del bot non contano), 20 ne prende 1, 30 nessuno
    s.vota(10, s.utenti[10], s.utenti[20], s.utenti[30])
    s.vota(20, s.utenti[10])
    n_prima = len(s.canale.sent)
    esito = s.chiudi(manuale=True)
    assert [(u, n) for u, n in esito.vincitori] == [(10, 2)]
    assert esito.pubblicato and [(u, n, p) for u, n, p in esito.classifica] == [(10, 2, 1), (20, 1, 2), (30, 0, 3)]
    risultati = s.canale.sent[n_prima]
    assert "Complimenti <@10>" in risultati.content
    assert risultati.allowed_mentions.users and risultati.allowed_mentions.users[0].id == 10
    assert risultati.embed.title == "🏁 Sfida conclusa!"
    assert "🥇 <@10> — **2**" in risultati.embed.description and "🥈 <@20>" in risultati.embed.description
    assert "🎁 Premio" in [f.name for f in risultati.embed.fields]
    assert s.db.sfida_aperta(1) is None
    assert [(r["user_id"], r["vittorie"]) for r in s.db.classifica(1)] == [(10, 1)]
    # una seconda chiusura non fa nulla
    assert esegui(s.cog.chiudi_sfida(1)) is None
    assert len(s.canale.sent) == n_prima + 1


def test_pareggio_in_testa(s):
    s.avvia()
    for u in (10, 20, 30):
        s.partecipa(u)
        s.libera_limiti()
    s.vota(10, s.utenti[30])
    s.vota(20, s.utenti[30], s.utenti[40])
    s.vota(30, s.utenti[10], s.utenti[20])
    esito = s.chiudi(manuale=True)
    assert sorted(u for u, _ in esito.vincitori) == [20, 30]
    assert "Pari merito" in s.canale.sent[-1].content
    assert [r["vittorie"] for r in s.db.classifica(1)] == [1, 1]


def test_nessun_voto_nessun_vincitore(s):
    s.avvia()
    s.partecipa(10)
    esito = s.chiudi(manuale=True)
    assert esito.vincitori == []
    assert "Nessun voto" in s.canale.sent[-1].content
    assert s.db.sfida_aperta(1) is None


def test_nessun_partecipante(s):
    s.avvia()
    esito = s.chiudi(manuale=True)
    assert esito.classifica == [] and esito.vincitori == []
    assert s.canale.sent[-1].content is None
    assert "nessun beat" in s.canale.sent[-1].embed.description


def test_beat_cancellato_non_conta(s):
    s.avvia()
    s.partecipa(10)
    s.libera_limiti()
    s.partecipa(20)
    s.vota(10, s.utenti[30], s.utenti[40])
    s.vota(20, s.utenti[30])
    del s.canale.messages[s.messaggio_di(10).id]  # l'autore cancella il suo beat
    esito = s.chiudi(manuale=True)
    assert [u for u, _ in esito.vincitori] == [20]


def test_chiusura_se_non_riesce_a_scrivere(s):
    s.avvia()
    s.partecipa(10)
    s.vota(10, s.utenti[20])
    s.canale.blocca_invio = True
    esito = s.chiudi(manuale=True)
    assert esito.pubblicato is False and esito.vincitori == [(10, 1)]
    assert s.db.sfida_aperta(1) is None  # non resta aperta all'infinito


def test_il_controllo_chiude_le_sfide_scadute_e_segnala_il_ritardo(s):
    s.avvia()
    s.partecipa(10)
    s.vota(10, s.utenti[20])
    s.db.conn.execute("UPDATE sfide SET scade_il = ?", (int(time.time()) - 3600,))
    esegui(SfidaCog.controllo.coro(s.cog))
    assert s.db.sfida_aperta(1) is None
    assert "in ritardo" in s.canale.sent[-1].embed.footer.text


def test_il_controllo_manda_un_solo_promemoria(s):
    s.avvia()
    s.db.conn.execute("UPDATE sfide SET promemoria_il = ?", (int(time.time()) - 5,))
    esegui(SfidaCog.controllo.coro(s.cog))
    esegui(SfidaCog.controllo.coro(s.cog))
    promemoria = [m for m in s.canale.sent if m.content and "Ultime 24 ore" in m.content]
    assert len(promemoria) == 1 and "/sfida partecipa" in promemoria[0].content
    assert f"Vai in {s.comandi.mention} e scrivi" in promemoria[0].content
    assert s.db.sfida_aperta(1) is not None


def test_stato_e_classifica(s):
    i = s.inter(s.utenti[10])
    esegui(s.cog.stato.callback(s.cog, i))
    assert "nessuna sfida" in i.ultimo_testo()
    s.avvia()
    s.partecipa(10)
    i = s.inter(s.utenti[10])
    esegui(s.cog.stato.callback(s.cog, i))
    embed = i.response.inviati[0]["embed"]
    assert embed.title == "🏆 Sfida in corso" and "👥 Beat in gara" in [f.name for f in embed.fields]
    i = s.inter(s.utenti[10])
    esegui(s.cog.classifica.callback(s.cog, i))
    assert "ancora vuota" in i.ultimo_testo()
    s.vota(10, s.utenti[20])
    s.chiudi(manuale=True)
    i = s.inter(s.utenti[10])
    esegui(s.cog.classifica.callback(s.cog, i))
    assert "<@10> — 1 vittoria" in i.response.inviati[0]["embed"].description


def test_chiudi_e_annulla_da_staff(s):
    # non staff
    i = s.inter(s.utenti[10])
    esegui(s.cog.chiudi.callback(s.cog, i))
    assert "solo per lo staff" in i.ultimo_testo()
    # nessuna sfida
    i = s.inter(s.staff)
    esegui(s.cog.chiudi.callback(s.cog, i))
    assert "nessuna sfida aperta" in i.ultimo_testo()
    # chiudi
    s.avvia()
    i = s.inter(s.staff)
    esegui(s.cog.chiudi.callback(s.cog, i))
    assert "pubblicato i risultati" in i.ultimo_testo()
    # annulla
    s.avvia(tema="Un'altra")
    annuncio = s.canale.sent[-1]
    i = s.inter(s.staff)
    esegui(s.cog.annulla.callback(s.cog, i))
    assert "annullata" in i.ultimo_testo()
    assert annuncio.embed.title == "❌ Sfida annullata"
    assert s.db.sfida_aperta(1) is None
    assert s.db.conn.execute("SELECT stato FROM sfide ORDER BY id DESC LIMIT 1").fetchone()[0] == "annullata"
