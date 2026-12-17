"""Prova /808, /accordi, /loudness e /split."""

import asyncio

import pytest
from discord import app_commands

from studio808 import music
from studio808.cogs import producer
from studio808.cogs.producer import ProducerCog

from fakes import FakeBot, FakeChannel, FakeGuild, FakeInteraction, FakeUser


def esegui(coro):
    return asyncio.run(coro)


@pytest.fixture
def s():
    class Scenario:
        guild = FakeGuild([FakeChannel("comandi-bot")])
        cog = ProducerCog(FakeBot(None))
        utente = FakeUser(10, "Carmen")

        def inter(self):
            return FakeInteraction(self.utente, self.guild)

    return Scenario()


def embed_inviato(i):
    return i.response.inviati[0]["embed"]


def test_808_ogni_nota_e_ben_formata():
    for nota in range(12):
        e = producer.costruisci_808(nota)
        assert len(e) < 6000 and all(len(f.value) <= 1024 for f in e.fields)
        assert music.NOMI_TONICA[nota] in e.title
        tabella = e.fields[0].value
        assert tabella.count("\n") >= 5 and "FL Studio" in tabella


def test_808_comando(s):
    i = s.inter()
    esegui(s.cog.comando_808.callback(s.cog, i, app_commands.Choice(name="F", value=5)))
    msg = i.response.inviati[0]
    assert msg["ephemeral"] is True
    assert "43,65" in msg["embed"].fields[0].value and "F2" in msg["embed"].description
    i = s.inter()
    esegui(s.cog.comando_808.callback(s.cog, i, app_commands.Choice(name="F", value=5), True))
    assert i.response.inviati[0]["ephemeral"] is False


def test_accordi_ogni_combinazione():
    for t in range(12):
        for modo in music.MODI:
            for genere in ("trap", "hip hop", "pop"):
                e = producer.costruisci_accordi(t, modo, genere)
                assert len(e) < 6000 and all(len(f.value) <= 1024 and len(f.name) <= 256 for f in e.fields)
                assert len(e.fields) == 5  # 4 progressioni + consiglio


def test_accordi_comando(s):
    i = s.inter()
    esegui(s.cog.comando_accordi.callback(
        s.cog, i, app_commands.Choice(name="A", value=9), app_commands.Choice(name="Minore", value="minore"),
        app_commands.Choice(name="Trap", value="trap")))
    e = embed_inviato(i)
    assert e.title == "🎼 Accordi Trap in A minore" and "Am – F – C – G" in e.fields[0].value


def test_loudness_senza_e_con_il_tuo_valore(s):
    e = producer.costruisci_loudness()
    nomi = [f.name for f in e.fields]
    assert not any("Il tuo master" in n for n in nomi) and len(e) < 6000
    assert "Spotify           -14 LUFS" in e.fields[0].value and "Apple Music       -16 LUFS *" in e.fields[0].value
    e = producer.costruisci_loudness(-9.5)
    assert any("Il tuo master: -9,5 LUFS" in f.name for f in e.fields)
    assert all(len(f.value) <= 1024 for f in e.fields) and len(e) < 6000
    i = s.inter()
    esegui(s.cog.comando_loudness.callback(s.cog, i, -8.0))
    assert "-6,0 dB" in embed_inviato(i).fields[2].value


def test_loudness_ogni_valore_possibile_entra_nell_embed():
    for valore in range(-40, 1):
        e = producer.costruisci_loudness(float(valore))
        assert len(e) < 6000 and all(len(f.value) <= 1024 for f in e.fields)


def test_split_comando_ok(s):
    i = s.inter()
    esegui(s.cog.comando_split.callback(s.cog, i, 1000.0, 50.0, 25.0, 25.0, None))
    e = embed_inviato(i)
    assert e.title == "💶 Ripartizione di 1.000,00 €"
    assert "🎛️ **Producer** · 50% → **500,00 €**" in e.description
    assert "✍️ **Autore** · 25% → **250,00 €**" in e.description and "Altri" not in e.description
    assert "contratto" in e.footer.text


def test_split_la_somma_dei_pezzi_fa_il_totale(s):
    i = s.inter()
    esegui(s.cog.comando_split.callback(s.cog, i, 100.0, 33.33, 33.33, 33.34, None))
    assert i.response.inviati[0]["embed"].title == "💶 Ripartizione di 100,00 €"
    righe = i.response.inviati[0]["embed"].description.split("\n")
    cifre = [int(r.split("→ **")[1].split(" €")[0].replace(".", "").replace(",", "")) for r in righe]
    assert sum(cifre) == 10000


@pytest.mark.parametrize("quote,atteso", [
    ((40.0, 40.0, None, None), "adesso fanno 80 (ne mancano 20)"),
    ((60.0, 50.0, None, None), "adesso fanno 110 (ne hai messe 10 di troppo)"),
    ((None, None, None, None), "almeno una percentuale"),
])
def test_split_somma_sbagliata(s, quote, atteso):
    i = s.inter()
    esegui(s.cog.comando_split.callback(s.cog, i, 500.0, *quote, None))
    assert atteso in i.ultimo_testo()
    assert i.response.inviati[0]["ephemeral"] is True
    assert i.response.inviati[0]["embed"] is None
