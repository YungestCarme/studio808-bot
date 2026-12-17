"""Prova i moduli /presentati, /uscita e /cerco con finti oggetti Discord."""

import asyncio

import discord
import pytest

from studio808 import config
from studio808.cogs import schede
from studio808.cogs.schede import CercoModal, PresentatiModal, SchedeCog, UscitaModal
from studio808.db import Database

from fakes import FakeBot, FakeChannel, FakeGuild, FakeInteraction, FakeUser


def esegui(coro):
    return asyncio.run(coro)


def compila(modal, **valori):
    for nome, valore in valori.items():
        getattr(modal, nome).component._value = valore


class Scenario:
    def __init__(self):
        self.db = Database(":memory:")
        self.bot_user = FakeUser(999, "bot", bot=True)
        nomi = ["presentazioni", "🔥┃nuove-uscite", "cerco-cantante", "cerco-producer", "cerco-strumentista", "richieste-mix-master"]
        self.canali = {n: FakeChannel(n, bot_user=self.bot_user) for n in nomi}
        self.guild = FakeGuild(list(self.canali.values()), me=self.bot_user)
        self.bot = FakeBot(self.db, self.canali.values())
        self.cog = SchedeCog(self.bot)
        self.utente = FakeUser(10, "Carmen")
        self.staff = FakeUser(1, "mod", staff=True)

    def inter(self, utente=None):
        return FakeInteraction(utente or self.utente, self.guild)


@pytest.fixture
def s():
    sc = Scenario()
    yield sc
    sc.db.close()


def test_presentati_apre_il_modulo(s):
    i = s.inter()
    esegui(s.cog.presentati.callback(s.cog, i))
    assert isinstance(i.response.modal, PresentatiModal)


def test_i_moduli_non_condividono_i_campi():
    a, b = PresentatiModal(None), PresentatiModal(None)
    assert a.nome is not b.nome and a.nome.component is not b.nome.component
    compila(a, nome="Uno")
    compila(b, nome="Due")
    assert a.nome.component.value == "Uno" and b.nome.component.value == "Due"


def test_presentazione_completa(s):
    m = PresentatiModal(s.bot)
    compila(m, nome="DJ Carmen", ruolo="Producer e cantante", generi="trap, pop", strumenti="FL Studio", link="https://soundcloud.com/carmen")
    i = s.inter()
    esegui(m.on_submit(i))
    canale = s.canali["presentazioni"]
    embed = canale.sent[0].embed
    assert embed.title == "👋 DJ Carmen" and embed.description == "Producer e cantante"
    assert {f.name for f in embed.fields} == {"🎼 Generi", "🎛️ DAW e strumenti", "🔗 La mia musica"}
    assert embed.author.name == "Carmen"
    assert [r.emoji for r in canale.sent[0].reactions] == ["👋"]
    assert canale.sent[0].jump_url in i.ultimo_testo()
    assert s.db.secondi_di_attesa(10, "presentati", config.LIMITI["presentati"]) > 0


def test_presentazione_con_solo_i_campi_obbligatori(s):
    m = PresentatiModal(s.bot)
    compila(m, nome="Beatmaker X", ruolo="Beatmaker")
    esegui(m.on_submit(s.inter()))
    embed = s.canali["presentazioni"].sent[0].embed
    assert embed.fields == []


def test_limite_di_una_presentazione_al_giorno(s):
    m = PresentatiModal(s.bot)
    compila(m, nome="A", ruolo="B")
    esegui(m.on_submit(s.inter()))
    i = s.inter()
    esegui(s.cog.presentati.callback(s.cog, i))
    assert i.response.modal is None and "potrai rifarlo" in i.ultimo_testo()
    # lo staff non ha limiti
    i = s.inter(s.staff)
    esegui(s.cog.presentati.callback(s.cog, i))
    assert isinstance(i.response.modal, PresentatiModal)


@pytest.mark.parametrize("campo,valore,atteso", [
    ("link", "non-un-link", "non sembra valido"),
    ("nome", "vieni su discord.gg/qualcosa", "link d'invito"),
    ("ruolo", "https://discord.com/invite/abc", "link d'invito"),
])
def test_presentazione_rifiuta_dati_sbagliati(s, campo, valore, atteso):
    m = PresentatiModal(s.bot)
    compila(m, nome="Nome", ruolo="Ruolo")
    compila(m, **{campo: valore})
    i = s.inter()
    esegui(m.on_submit(i))
    assert atteso in i.ultimo_testo()
    assert not s.canali["presentazioni"].sent
    assert s.db.secondi_di_attesa(10, "presentati", 86400) == 0  # il limite non scatta se non ha pubblicato


def test_uscita(s):
    m = UscitaModal(s.bot)
    compila(m, titolo="Notte Rossa", link="https://youtu.be/abc", genere="trap", descrizione="Il mio primo singolo", copertina="https://img.example.com/c.jpg")
    i = s.inter()
    esegui(m.on_submit(i))
    msg = s.canali["🔥┃nuove-uscite"].sent[0]
    assert msg.embed.title == "Notte Rossa" and msg.embed.url == "https://youtu.be/abc"
    assert msg.embed.image.url == "https://img.example.com/c.jpg"
    assert [r.emoji for r in msg.reactions] == ["🔥", "👏"]
    i2 = s.inter()
    esegui(s.cog.uscita.callback(s.cog, i2))
    assert "potrai rifarlo" in i2.ultimo_testo()  # limite di 6 ore


@pytest.mark.parametrize("campi,atteso", [
    (dict(link="soundcloud"), "link per ascoltare"),
    (dict(copertina="foto"), "copertina"),
    (dict(descrizione="entra su discord.gg/x"), "link d'invito"),
])
def test_uscita_rifiuta_dati_sbagliati(s, campi, atteso):
    m = UscitaModal(s.bot)
    compila(m, titolo="T", link="https://youtu.be/abc")
    compila(m, **campi)
    i = s.inter()
    esegui(m.on_submit(i))
    assert atteso in i.ultimo_testo()
    assert not s.canali["🔥┃nuove-uscite"].sent


@pytest.mark.parametrize("tipo,canale", [
    ("cantante", "cerco-cantante"),
    ("producer", "cerco-producer"),
    ("strumentista", "cerco-strumentista"),
    ("mix-master", "richieste-mix-master"),
])
def test_cerco_va_nel_canale_giusto_e_crea_il_thread(s, tipo, canale):
    m = CercoModal(s.bot, tipo)
    compila(m, titolo="Cerco voce trap", descrizione="Ho un beat pronto e cerco una voce.", genere="trap melodica", compenso="a percentuale")
    i = s.inter()
    esegui(m.on_submit(i))
    msg = s.canali[canale].sent[0]
    assert msg.embed.title.endswith(f"Cerco {config.TIPI_CERCO[tipo][0]}")
    assert "Cerco voce trap" in msg.embed.description
    assert "scrivi a <@10>" in [f.value for f in msg.embed.fields if f.name == "📩 Contatto"][0]
    assert msg.threads == ["💬 Cerco voce trap"]
    assert sum(len(c.sent) for c in s.canali.values()) == 1  # solo nel canale giusto


def test_cerco_apre_il_modulo_con_il_tipo_scelto(s):
    i = s.inter()
    scelta = discord.app_commands.Choice(name="Producer", value="producer")
    esegui(s.cog.cerco.callback(s.cog, i, scelta))
    assert isinstance(i.response.modal, CercoModal) and i.response.modal.tipo == "producer"


def test_cerco_senza_permesso_per_i_thread_pubblica_lo_stesso(s):
    s.canali["cerco-cantante"].blocca_thread = True
    m = CercoModal(s.bot, "cantante")
    compila(m, titolo="T", descrizione="D")
    i = s.inter()
    esegui(m.on_submit(i))
    assert len(s.canali["cerco-cantante"].sent) == 1 and "annuncio è online" in i.ultimo_testo()


def test_canale_mancante_o_senza_permessi(s):
    # canale mancante
    s.guild.text_channels = [c for c in s.guild.text_channels if "uscite" not in c.name]
    m = UscitaModal(s.bot)
    compila(m, titolo="T", link="https://youtu.be/abc")
    i = s.inter()
    esegui(m.on_submit(i))
    assert "Non trovo il canale giusto" in i.ultimo_testo()
    assert s.db.secondi_di_attesa(10, "uscita", 21600) == 0
    # permessi mancanti
    s.canali["presentazioni"].permessi = discord.Permissions(view_channel=True)
    m = PresentatiModal(s.bot)
    compila(m, nome="A", ruolo="B")
    i = s.inter()
    esegui(m.on_submit(i))
    assert "Non posso scrivere" in i.ultimo_testo()
    assert not s.canali["presentazioni"].sent


def test_errore_di_discord_durante_l_invio(s):
    s.canali["presentazioni"].blocca_invio = True
    m = PresentatiModal(s.bot)
    compila(m, nome="A", ruolo="B")
    i = s.inter()
    esegui(m.on_submit(i))
    assert "ha rifiutato" in i.ultimo_testo()
    assert s.db.secondi_di_attesa(10, "presentati", 86400) == 0


def test_testi_lunghi_vengono_accorciati_negli_embed(s):
    e = schede.scheda_cerco(s.utente, "producer", "T" * 500, "D" * 5000, "G" * 900, "C" * 900, "X" * 900)
    assert len(e.description) <= 1700
    assert all(len(f.value) <= 1024 for f in e.fields)
    assert len(e) < 6000  # limite di Discord per tutto l'embed


def test_presentazione_salva_anche_il_profilo(s):
    m = PresentatiModal(s.bot)
    compila(m, nome="DJ Carmen", ruolo="Producer", generi="trap", strumenti="FL Studio", link="https://soundcloud.com/carmen")
    i = s.inter()
    esegui(m.on_submit(i))
    p = s.db.profilo(10)
    assert (p["nome"], p["ruolo"], p["generi"], p["strumenti"], p["link"]) == (
        "DJ Carmen", "Producer", "trap", "FL Studio", "https://soundcloud.com/carmen")
    assert "/profilo elimina" in i.ultimo_testo()


def test_presentazione_non_cambia_un_profilo_gia_fatto(s):
    s.db.salva_profilo(10, "Nome scelto da me", "Cantante")
    m = PresentatiModal(s.bot)
    compila(m, nome="DJ Carmen", ruolo="Producer", generi="", strumenti="", link="")
    i = s.inter()
    esegui(m.on_submit(i))
    assert s.db.profilo(10)["nome"] == "Nome scelto da me" and "/profilo elimina" not in i.ultimo_testo()


def test_presentazione_rifiutata_non_salva_il_profilo(s):
    m = PresentatiModal(s.bot)
    compila(m, nome="DJ", ruolo="Producer", generi="", strumenti="", link="boh")
    esegui(m.on_submit(s.inter()))
    assert s.db.profilo(10) is None
