"""Prova la domanda del giorno: quando parte, dove, e i comandi dello staff."""

import asyncio
from datetime import datetime, timezone

import discord
import pytest

from studio808.cogs import domanda
from studio808.cogs.domanda import DomandaCog
from studio808.contenuti import DOMANDE_GIORNO, Domanda
from studio808.db import Database

from fakes import FakeBot, FakeChannel, FakeGuild, FakeInteraction, FakeUser


def esegui(coro):
    return asyncio.run(coro)


def utc(*args):
    return datetime(*args, tzinfo=timezone.utc).timestamp()


class Scenario:
    def __init__(self):
        self.db = Database(":memory:")
        self.bot_user = FakeUser(999, "bot", bot=True)
        self.canale = FakeChannel("chat-generale", bot_user=self.bot_user)
        self.guild = FakeGuild([self.canale], me=self.bot_user)
        self.bot = FakeBot(self.db, [self.canale])
        self.cog = DomandaCog(self.bot)
        self.utente = FakeUser(10, "Carmen")
        self.staff = FakeUser(1, "mod", staff=True)

    def inter(self, utente=None):
        return FakeInteraction(utente or self.staff, self.guild, self.canale, self.bot)

    def attiva(self, ora=18):
        self.db.scrivi_impostazione(domanda.K_CANALE, self.canale.id)
        self.db.scrivi_impostazione(domanda.K_ORA, ora)
        self.db.scrivi_impostazione(domanda.K_ATTIVA, 1)


@pytest.fixture
def s():
    sc = Scenario()
    yield sc
    sc.db.close()


# ----------------------------------------------------------- quando parte


def test_ora_giusta_in_inverno():
    # 16 dicembre 2026: l'Italia è un'ora avanti rispetto a UTC
    assert domanda.ora_giusta(utc(2026, 12, 16, 16, 59), 18)[0] is False  # 17:59 italiane
    assert domanda.ora_giusta(utc(2026, 12, 16, 17, 0), 18) == (True, "2026-12-16")  # 18:00
    assert domanda.ora_giusta(utc(2026, 12, 16, 22, 59), 18)[0] is True  # 23:59 italiane
    assert domanda.ora_giusta(utc(2026, 12, 16, 23, 0), 18) == (False, "2026-12-17")  # mezzanotte: giorno nuovo, non ancora l'ora


def test_ora_giusta_in_estate():
    # luglio: 18:00 italiane = 16:00 UTC
    assert domanda.ora_giusta(utc(2026, 7, 1, 15, 59), 18)[0] is False
    assert domanda.ora_giusta(utc(2026, 7, 1, 16, 0), 18)[0] is True


def test_finestra_di_sei_ore_dopo_un_riavvio():
    # bot spento alle 18:00, riparte alle 23:00: parte comunque
    assert domanda.ora_giusta(utc(2026, 12, 16, 22, 0), 18)[0] is True
    # con l'ora 10 la finestra finisce alle 16
    assert domanda.ora_giusta(utc(2026, 12, 16, 14, 59), 10)[0] is True
    assert domanda.ora_giusta(utc(2026, 12, 16, 15, 0), 10)[0] is False


def test_ora_di_notte():
    assert domanda.ora_giusta(utc(2026, 12, 15, 23, 30), 0) == (True, "2026-12-16")  # 00:30 italiane


# --------------------------------------------------------- pubblicazione


def test_pubblica_una_volta_al_giorno(s):
    s.attiva(18)
    esegui(s.cog.controlla(utc(2026, 12, 16, 16, 0)))  # 17:00: troppo presto
    assert not s.canale.sent
    esegui(s.cog.controlla(utc(2026, 12, 16, 17, 0)))  # 18:00
    assert len(s.canale.sent) == 1
    e = s.canale.sent[0].embed
    assert e.title == "💬 Domanda del giorno" and e.description.startswith("**")
    esegui(s.cog.controlla(utc(2026, 12, 16, 17, 1)))  # un minuto dopo: già fatto
    esegui(s.cog.controlla(utc(2026, 12, 16, 20, 0)))
    assert len(s.canale.sent) == 1
    esegui(s.cog.controlla(utc(2026, 12, 17, 17, 0)))  # il giorno dopo
    assert len(s.canale.sent) == 2
    assert s.db.leggi_impostazione(domanda.K_ULTIMO) == "2026-12-17"


def test_non_pubblica_se_spenta_o_non_impostata(s):
    esegui(s.cog.controlla(utc(2026, 12, 16, 17, 0)))
    assert not s.canale.sent
    s.attiva()
    s.db.scrivi_impostazione(domanda.K_ATTIVA, 0)
    esegui(s.cog.controlla(utc(2026, 12, 16, 17, 0)))
    assert not s.canale.sent


def test_le_domande_non_si_ripetono_finche_ne_restano(s):
    s.attiva(0)
    giorni = len(DOMANDE_GIORNO)
    for giorno in range(giorni):
        esegui(s.cog.controlla(utc(2027, 1, 1, 0, 0) + giorno * 86400 + 3600))
    testi = [m.embed.description for m in s.canale.sent]
    assert len(testi) == giorni and len(set(testi)) == giorni
    assert len(s.db.leggi_lista(domanda.K_USATE)) == giorni
    esegui(s.cog.controlla(utc(2027, 1, 1, 0, 0) + giorni * 86400 + 3600))  # finite: si ricomincia
    assert len(s.canale.sent) == giorni + 1 and len(s.db.leggi_lista(domanda.K_USATE)) == 1


def test_se_non_riesce_a_scrivere_non_riprova_ogni_minuto(s):
    s.attiva()
    s.canale.blocca_invio = True
    esegui(s.cog.controlla(utc(2026, 12, 16, 17, 0)))
    s.canale.blocca_invio = False
    esegui(s.cog.controlla(utc(2026, 12, 16, 17, 1)))
    assert not s.canale.sent  # riprova domani
    esegui(s.cog.controlla(utc(2026, 12, 17, 17, 0)))
    assert len(s.canale.sent) == 1


def test_canale_cancellato_o_senza_permessi(s):
    s.db.scrivi_impostazione(domanda.K_CANALE, 123456)
    s.db.scrivi_impostazione(domanda.K_ORA, 18)
    s.db.scrivi_impostazione(domanda.K_ATTIVA, 1)
    esegui(s.cog.controlla(utc(2026, 12, 16, 17, 0)))  # nessun errore, il bot continua
    assert "Non trovo più il canale" in esegui(s.cog.pubblica(123456))
    s.canale.permessi = discord.Permissions(view_channel=True)
    assert "non può scrivere" in esegui(s.cog.pubblica(s.canale.id))


def test_domanda_con_due_scelte_aggiunge_le_reazioni():
    e = domanda.costruisci_domanda(Domanda("Meglio A o B?", ("Opzione A", "Opzione B")))
    assert "1️⃣ Opzione A" in e.description and "2️⃣ Opzione B" in e.description and "reazioni" in e.footer.text
    e = domanda.costruisci_domanda(Domanda("Com'è andata?"))
    assert e.description == "**Com'è andata?**" and "Rispondi" in e.footer.text


def test_reazioni_per_le_domande_a_scelta(s, monkeypatch):
    monkeypatch.setattr(domanda, "DOMANDE_GIORNO", [Domanda("A o B?", ("A", "B"))])
    esegui(s.cog.pubblica(s.canale.id))
    assert [r.emoji for r in s.canale.sent[0].reactions] == ["1️⃣", "2️⃣"]
    monkeypatch.setattr(domanda, "DOMANDE_GIORNO", [Domanda("Aperta?")])
    s.db.scrivi_lista(domanda.K_USATE, [])
    esegui(s.cog.pubblica(s.canale.id))
    assert s.canale.sent[1].reactions == []


def test_tutte_le_domande_entrano_in_un_embed():
    for d in DOMANDE_GIORNO:
        e = domanda.costruisci_domanda(d)
        assert len(e) < 6000 and len(e.description) < 4096


# ---------------------------------------------------------- comandi staff


def test_imposta(s):
    i = s.inter()
    esegui(s.cog.imposta.callback(s.cog, i, s.canale, 20))
    assert "20:00" in i.ultimo_testo() and s.canale.mention in i.ultimo_testo()
    assert s.db.leggi_impostazione(domanda.K_CANALE) == str(s.canale.id)
    assert s.db.leggi_impostazione(domanda.K_ORA) == "20" and s.db.leggi_impostazione(domanda.K_ATTIVA) == "1"


def test_imposta_solo_staff_e_con_permessi(s):
    i = s.inter(s.utente)
    esegui(s.cog.imposta.callback(s.cog, i, s.canale, 18))
    assert "solo per lo staff" in i.ultimo_testo() and s.db.leggi_impostazione(domanda.K_ATTIVA) is None
    s.canale.permessi = discord.Permissions(view_channel=True)
    i = s.inter()
    esegui(s.cog.imposta.callback(s.cog, i, s.canale, 18))
    assert "manca" in i.ultimo_testo() and s.db.leggi_impostazione(domanda.K_ATTIVA) is None


def test_stato_e_spegni(s):
    i = s.inter()
    esegui(s.cog.stato.callback(s.cog, i))
    assert "non è ancora impostata" in i.ultimo_testo()
    s.attiva(19)
    i = s.inter()
    esegui(s.cog.stato.callback(s.cog, i))
    assert "🟢 Accesa" in i.ultimo_testo() and "19:00" in i.ultimo_testo() and f"<#{s.canale.id}>" in i.ultimo_testo()
    i = s.inter()
    esegui(s.cog.spegni.callback(s.cog, i))
    assert s.db.leggi_impostazione(domanda.K_ATTIVA) == "0"
    i = s.inter()
    esegui(s.cog.stato.callback(s.cog, i))
    assert "⚪ Spenta" in i.ultimo_testo()
    for comando in (s.cog.stato, s.cog.spegni):
        i = s.inter(s.utente)
        esegui(comando.callback(s.cog, i))
        assert "solo per lo staff" in i.ultimo_testo()


def test_invia_ora(s):
    i = s.inter()
    esegui(s.cog.invia_ora.callback(s.cog, i))
    assert "prima scegli il canale" in i.ultimo_testo().lower() and not s.canale.sent
    s.attiva()
    i = s.inter()
    esegui(s.cog.invia_ora.callback(s.cog, i))
    assert len(s.canale.sent) == 1 and "pubblicata" in i.ultimo_testo()
    assert s.db.leggi_impostazione(domanda.K_ULTIMO) is None  # la domanda automatica di oggi resta
    i = s.inter(s.utente)
    esegui(s.cog.invia_ora.callback(s.cog, i))
    assert "solo per lo staff" in i.ultimo_testo() and len(s.canale.sent) == 1
