"""Prova /vendita, /licenze e /nome-artista."""

import asyncio

import discord
import pytest
from discord import app_commands

from studio808 import config
from studio808.cogs import beat
from studio808.cogs.beat import BeatCog, NomiView, VenditaModal, etichette_vendita, leggi_bpm
from studio808.contenuti import STILI_NOME
from studio808.db import Database

from fakes import FakeBot, FakeChannel, FakeForum, FakeGuild, FakeInteraction, FakeTag, FakeUser


def esegui(coro):
    return asyncio.run(coro)


def compila(modal, **valori):
    for nome, valore in valori.items():
        getattr(modal, nome).component._value = valore


class Scenario:
    def __init__(self, con_canale=True):
        self.db = Database(":memory:")
        self.bot_user = FakeUser(999, "bot", bot=True)
        self.vendita = FakeChannel("🛒┃beat-in-vendita", bot_user=self.bot_user)
        self.chat = FakeChannel("chat-generale", bot_user=self.bot_user)
        canali = [self.chat] + ([self.vendita] if con_canale else [])
        self.guild = FakeGuild(canali, me=self.bot_user)
        self.bot = FakeBot(self.db, canali)
        self.cog = BeatCog(self.bot)
        self.utente = FakeUser(10, "Carmen")
        self.staff = FakeUser(1, "mod", staff=True)

    def inter(self, utente=None):
        return FakeInteraction(utente or self.utente, self.guild, self.chat, self.bot)

    def modulo(self, **campi):
        base = dict(titolo="Notte a Milano", bpm="140", tonalita="F# minore", prezzo="lease 29 €", link="https://www.beatstars.com/beat/1")
        base.update(campi)
        m = VenditaModal(self.bot)
        compila(m, **base)
        return m


@pytest.fixture
def s():
    sc = Scenario()
    yield sc
    sc.db.close()


# -------------------------------------------------------------- /vendita


def test_leggi_bpm():
    assert leggi_bpm("140") == 140 and leggi_bpm(" 87 bpm ") == 87 and leggi_bpm("90BPM") == 90
    for sbagliato in ("", None, "39", "301", "1000", "abc", "140.5", "1,40", "-90", "140 battiti"):
        assert leggi_bpm(sbagliato) is None, sbagliato


def test_vendita_apre_il_modulo(s):
    i = s.inter()
    esegui(s.cog.vendita.callback(s.cog, i))
    assert isinstance(i.response.modal, VenditaModal)


def test_vendita_completa(s):
    i = s.inter()
    esegui(s.modulo().on_submit(i))
    m = s.vendita.sent[0]
    assert not s.chat.sent
    assert m.embed.title == "🛒 Notte a Milano" and m.embed.url == "https://www.beatstars.com/beat/1"
    campi = {f.name: f.value for f in m.embed.fields}
    assert campi["⏱️ BPM"] == "140" and campi["🎹 Tonalità"] == "F\\# minore"  # il # è protetto: su Discord si vede F# minore and campi["💶 Prezzo"].startswith("lease 29")
    assert "soldi" in m.embed.footer.text and "/licenze" in m.embed.footer.text
    assert m.threads == ["💬 Notte a Milano"] and [r.emoji for r in m.reactions] == ["🔥"]
    assert m.jump_url in i.ultimo_testo()
    assert s.db.secondi_di_attesa(10, "vendita", config.LIMITI["vendita"]) > 0


# ------------------------------------------------- vendita in un forum


def scenario_forum(**opzioni):
    """Come nel server vero: «vendita-beat» è un forum con le etichette Lease, Esclusiva, Gratis, Stems."""
    sc = Scenario(con_canale=False)
    nomi = opzioni.pop("nomi", ("Lease", "Esclusiva", "Gratis", "Stems"))
    sc.forum = FakeForum("vendita-beat", bot_user=sc.bot_user, etichette=[FakeTag(n) for n in nomi], **opzioni)
    sc.guild = FakeGuild([sc.chat, sc.forum], me=sc.bot_user)
    sc.bot = FakeBot(sc.db, [sc.chat, sc.forum])
    sc.cog = BeatCog(sc.bot)
    return sc


def nomi_etichette(post):
    return [t.name for t in post.thread.applied_tags]


def test_vendita_nel_forum_crea_un_post_con_le_etichette():
    sc = scenario_forum()
    i = sc.inter()
    esegui(sc.modulo(prezzo="lease 29 € · esclusiva 150 €").on_submit(i))
    assert not sc.chat.sent and len(sc.forum.posts) == 1
    post = sc.forum.posts[0]
    assert post.thread.name == "Notte a Milano" and sorted(nomi_etichette(post)) == ["Esclusiva", "Lease"]
    campi = {f.name: f.value for f in post.message.embed.fields}
    assert campi["⏱️ BPM"] == "140" and post.message.embed.title == "🛒 Notte a Milano"
    assert [r.emoji for r in post.message.reactions] == ["🔥"]
    assert post.message.threads == []  # nel forum il post è già la discussione
    assert post.thread.jump_url in i.ultimo_testo()
    assert sc.db.secondi_di_attesa(10, "vendita", config.LIMITI["vendita"]) > 0
    sc.db.close()


@pytest.mark.parametrize(
    "prezzo, attese",
    [
        ("lease 29 €", ["Lease"]),
        ("MP3 20 € · WAV 35 €", ["Lease"]),
        ("29 €", ["Lease"]),  # un prezzo senza altre parole è quasi sempre una lease
        ("Esclusiva 150€", ["Esclusiva"]),
        ("GRATIS per progetti non commerciali", ["Gratis"]),
        ("Free download", ["Gratis"]),
        ("Con stems 80 €", ["Stems"]),
        ("trackout 90 €, lease 30 €", ["Lease", "Stems"]),
        ("", []),  # nessun prezzo: si contattano
    ],
)
def test_etichette_scelte_dal_prezzo(prezzo, attese):
    sc = scenario_forum()
    scelte = etichette_vendita(sc.forum, prezzo)
    assert sorted(t.name for t in scelte) == sorted(attese)
    sc.db.close()


def test_etichette_che_non_esistono_non_si_inventano():
    sc = scenario_forum(nomi=("Trap", "Drill"))
    assert etichette_vendita(sc.forum, "lease 29 € esclusiva 100 €") == []
    sc.db.close()


def test_etichette_riservate_ai_moderatori_non_si_usano():
    sc = scenario_forum(nomi=())
    sc.forum.available_tags = [FakeTag("Lease", moderata=True), FakeTag("Esclusiva")]
    assert [t.name for t in etichette_vendita(sc.forum, "lease 29 €, esclusiva 100 €")] == ["Esclusiva"]
    sc.db.close()


def test_forum_che_pretende_un_etichetta():
    sc = scenario_forum(nomi=("Trap", "Drill"), obbligo=True)
    assert [t.name for t in etichette_vendita(sc.forum, "")] == ["Trap"]  # la prima disponibile
    sc.forum.available_tags.append(FakeTag("Lease"))
    assert [t.name for t in etichette_vendita(sc.forum, "")] == ["Lease"]
    sc.forum.available_tags = [FakeTag("Trap", moderata=True)]
    assert etichette_vendita(sc.forum, "") is None
    sc.db.close()


def test_forum_che_pretende_un_etichetta_che_il_bot_non_puo_usare():
    sc = scenario_forum(nomi=(), obbligo=True)
    sc.forum.available_tags = [FakeTag("Trap", moderata=True)]
    i = sc.inter()
    esegui(sc.modulo().on_submit(i))
    assert "vuole un'etichetta" in i.ultimo_testo() and not sc.forum.posts
    assert sc.db.secondi_di_attesa(10, "vendita", config.LIMITI["vendita"]) == 0
    sc.db.close()


def test_vendita_nel_forum_errori():
    sc = scenario_forum()
    sc.forum.permessi = discord.Permissions(view_channel=True)
    i = sc.inter()
    esegui(sc.modulo().on_submit(i))
    assert "Non posso scrivere" in i.ultimo_testo() and not sc.forum.posts
    sc.forum.permessi = discord.Permissions.all()
    sc.forum.blocca_invio = True
    i = sc.inter()
    esegui(sc.modulo().on_submit(i))
    assert "rifiutato" in i.ultimo_testo() and sc.db.secondi_di_attesa(10, "vendita", config.LIMITI["vendita"]) == 0
    sc.forum.blocca_invio = False
    sc.forum.blocca_reazioni = True  # la reazione non è essenziale
    i = sc.inter()
    esegui(sc.modulo().on_submit(i))
    assert len(sc.forum.posts) == 1 and "Fatto" in i.ultimo_testo()
    sc.db.close()


def test_vendita_senza_canale_dedicato_usa_quello_corrente():
    sc = Scenario(con_canale=False)
    esegui(sc.modulo().on_submit(sc.inter()))
    assert len(sc.chat.sent) == 1
    sc.db.close()


def test_vendita_senza_prezzo_ne_tonalita(s):
    esegui(s.modulo(prezzo="", tonalita="").on_submit(s.inter()))
    campi = {f.name: f.value for f in s.vendita.sent[0].embed.fields}
    assert "🎹 Tonalità" not in campi and "offerta" in campi["💶 Prezzo"]


@pytest.mark.parametrize("campi,atteso", [
    ({"bpm": "tanti"}, "BPM"),
    ({"bpm": "5"}, "BPM"),
    ({"link": "http://sito.it"}, "https://"),
    ({"link": "compralo da me"}, "https://"),
    ({"titolo": "discord.gg/abcd"}, "invito"),
    ({"prezzo": "paga su discord.com/invite/xyz"}, "invito"),
])
def test_vendita_rifiutata(s, campi, atteso):
    i = s.inter()
    esegui(s.modulo(**campi).on_submit(i))
    assert atteso in i.ultimo_testo() and not s.vendita.sent
    assert s.db.secondi_di_attesa(10, "vendita", config.LIMITI["vendita"]) == 0


def test_vendita_attesa_tra_un_beat_e_l_altro(s):
    esegui(s.modulo().on_submit(s.inter()))
    i = s.inter()
    esegui(s.cog.vendita.callback(s.cog, i))
    assert i.response.modal is None and "potrai rifarlo" in i.ultimo_testo()
    i = s.inter(s.staff)
    esegui(s.cog.vendita.callback(s.cog, i))
    assert isinstance(i.response.modal, VenditaModal)


def test_vendita_errori_di_discord(s):
    s.vendita.blocca_invio = True
    i = s.inter()
    esegui(s.modulo().on_submit(i))
    assert "rifiutato" in i.ultimo_testo() and s.db.secondi_di_attesa(10, "vendita", 10**6) == 0
    s.vendita.blocca_invio = False
    s.vendita.permessi = discord.Permissions(view_channel=True)
    i = s.inter()
    esegui(s.modulo().on_submit(i))
    assert "Non posso scrivere" in i.ultimo_testo()


def test_vendita_reazione_e_thread_non_riusciti_non_bloccano(s):
    s.vendita.blocca_reazioni = True
    s.vendita.blocca_thread = True
    i = s.inter()
    esegui(s.modulo().on_submit(i))
    assert len(s.vendita.sent) == 1 and "Fatto" in i.ultimo_testo()


def test_i_testi_del_venditore_non_creano_link_nascosti(s):
    esegui(s.modulo(prezzo="[sconto](https://truffa.it)", tonalita="<@123>").on_submit(s.inter()))
    campi = {f.name: f.value for f in s.vendita.sent[0].embed.fields}
    assert "\\[sconto\\]\\(" in campi["💶 Prezzo"] and "\\<@123\\>" in campi["🎹 Tonalità"]


# -------------------------------------------------------------- /licenze


def test_licenze(s):
    e = beat.costruisci_licenze()
    assert len(e) < 6000 and all(len(f.value) <= 1024 and len(f.name) <= 256 for f in e.fields)
    nomi = " ".join(f.name for f in e.fields)
    for parola in ("MP3", "WAV", "Trackout", "Unlimited", "Esclusiva"):
        assert parola in nomi
    assert "non è consulenza legale" in e.footer.text
    assert "non vuol dire «esclusiva»" in " ".join(f.value for f in e.fields)
    i = s.inter()
    esegui(s.cog.licenze.callback(s.cog, i))
    assert i.response.inviati[0]["ephemeral"] is True


# --------------------------------------------------------- /nome-artista


def test_nome_artista(s):
    for chiave, cfg in STILI_NOME.items():
        i = s.inter()
        esegui(s.cog.nome_artista.callback(s.cog, i, app_commands.Choice(name=cfg["etichetta"], value=chiave), None))
        msg = i.response.inviati[0]
        assert msg["embed"].description.count("• **") == 6 and cfg["etichetta"] in msg["embed"].title
        assert "Spotify" in msg["embed"].footer.text and msg["ephemeral"] is True


def test_nome_artista_con_la_tua_parola(s):
    i = s.inter()
    esegui(s.cog.nome_artista.callback(s.cog, i, app_commands.Choice(name="Trap", value="trap"), "Carmelo", True))
    e = i.response.inviati[0]["embed"]
    assert e.description.count("Carmelo") == 6 and i.response.inviati[0]["ephemeral"] is False


def test_nome_artista_parola_non_ammessa(s):
    i = s.inter()
    esegui(s.cog.nome_artista.callback(s.cog, i, app_commands.Choice(name="Trap", value="trap"), "discord.gg/x"))
    assert "un'altra parola" in i.ultimo_testo() and not i.response.inviati[0]["embed"]


def test_nome_artista_il_testo_dell_utente_e_neutralizzato(s):
    i = s.inter()
    esegui(s.cog.nome_artista.callback(s.cog, i, app_commands.Choice(name="Trap", value="trap"), "[x](http://a.it)"))
    assert "\\[x\\]\\(" in i.response.inviati[0]["embed"].description


def test_pulsante_altri_nomi(s):
    async def corsa():
        vista = NomiView("trap", "Carmelo", 10)
        mio = s.inter()
        await vista.altri.callback(mio)
        altro = s.inter(FakeUser(77, "intruso"))
        await vista.altri.callback(altro)
        return mio, altro

    mio, altro = esegui(corsa())
    assert len(mio.response.modifiche) == 1
    assert mio.response.modifiche[0]["embed"].description.count("Carmelo") == 6
    assert not altro.response.modifiche and "tuo" in altro.ultimo_testo() or "chi ha lanciato" in altro.ultimo_testo()
