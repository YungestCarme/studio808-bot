"""Prova /instagram (annuncio di un nuovo post nel canale dei nuovi post) con finti oggetti Discord."""

import asyncio

import discord
import pytest

from studio808 import config
from studio808.cogs.social import (
    ETICHETTA_PULSANTE,
    FRASE_INVITO,
    TITOLO_CARD,
    SocialCog,
    costruisci_card,
)
from studio808.db import Database
from studio808.utilita import controlla_server

from fakes import FakeBot, FakeChannel, FakeGuild, FakeInteraction, FakeUser

POST = "https://www.instagram.com/p/DEabc12XYZ_/"


def esegui(coro):
    return asyncio.run(coro)


class Scenario:
    def __init__(self):
        self.db = Database(":memory:")
        self.bot_user = FakeUser(999, "bot", bot=True)
        self.social = FakeChannel("📸nuovi-post", bot_user=self.bot_user)
        self.chat = FakeChannel("chat-generale", bot_user=self.bot_user)
        self.guild = FakeGuild([self.chat, self.social], me=self.bot_user)
        self.cog = SocialCog(FakeBot(self.db, [self.chat, self.social]))
        self.utente = FakeUser(10, "Carmen")
        self.staff = FakeUser(1, "mod", staff=True)

    def lancia(self, link, testo=None, utente=None, guild=None):
        i = FakeInteraction(utente or self.staff, guild or self.guild)
        esegui(self.cog.instagram.callback(self.cog, i, link, testo))
        return i


@pytest.fixture
def s():
    sc = Scenario()
    yield sc
    sc.db.close()


def test_annuncio_con_il_solo_link(s):
    i = s.lancia(POST)
    [msg] = s.social.sent
    assert not msg.content  # niente link nudo: l'annuncio è una scheda con un pulsante
    assert msg.embed.title == TITOLO_CARD and msg.embed.url == POST
    assert msg.embed.description == FRASE_INVITO
    [pulsante] = msg.view.children
    assert pulsante.style == discord.ButtonStyle.link and pulsante.url == POST and pulsante.label == ETICHETTA_PULSANTE
    assert [r.emoji for r in msg.reactions] == list(config.INSTAGRAM_REAZIONI)
    assert msg.jump_url in i.ultimo_testo() and "Fatto" in i.ultimo_testo()
    assert i.response.is_done() and not s.chat.sent  # risposta privata, il post va solo nel canale dei nuovi post


def test_annuncio_con_testo_e_link_pulito(s):
    s.lancia("https://www.instagram.com/reel/CxYz123abcd/?igsh=MTIzNDU2", "Nuovo beat in uscita 🔥")
    [msg] = s.social.sent
    pulito = "https://www.instagram.com/reel/CxYz123abcd/"
    assert msg.embed.description == "Nuovo beat in uscita 🔥"  # la riga dello staff sostituisce la frase d'invito
    assert msg.embed.url == pulito and msg.view.children[0].url == pulito
    tutto = " ".join([msg.embed.title, msg.embed.url, msg.embed.description, msg.view.children[0].url])
    assert "igsh" not in tutto  # il codice di tracciamento personale non viene ripubblicato


def test_nessuna_menzione_parte(s):
    s.lancia(POST, "ciao @everyone e <@123>")
    [msg] = s.social.sent
    assert msg.allowed_mentions is not None
    assert msg.allowed_mentions.everyone is False and msg.allowed_mentions.users is False and msg.allowed_mentions.roles is False


def test_il_testo_lungo_viene_accorciato():
    card = costruisci_card(POST, "x" * 2000)
    assert len(card.description) == 500 and card.description.endswith("…")


def test_la_scheda_ha_i_colori_del_server_e_il_footer():
    card = costruisci_card(POST)
    assert card.color.value == config.COLORE
    assert "Studio 808" in card.footer.text


def test_solo_per_lo_staff(s):
    i = s.lancia(POST, utente=s.utente)
    assert "solo per lo staff" in i.ultimo_testo()
    assert not s.social.sent


@pytest.mark.parametrize("link", [
    "non-un-link",
    "https://www.instagram.com/studio808.community/",  # il profilo non è un post
    "https://www.youtube.com/watch?v=abc",
    "http://www.instagram.com/p/DEabc12XYZ_/",
])
def test_rifiuta_link_che_non_sono_un_post(s, link):
    i = s.lancia(link)
    assert "post" in i.ultimo_testo() and "reel" in i.ultimo_testo()
    assert not s.social.sent


def test_rifiuta_inviti_ad_altri_server(s):
    i = s.lancia(POST, "entra su discord.gg/abc123")
    assert "link d'invito" in i.ultimo_testo()
    assert not s.social.sent


def test_canale_dei_nuovi_post_mancante(s):
    guild = FakeGuild([s.chat], me=s.bot_user)
    i = s.lancia(POST, guild=guild)
    assert "Non trovo il canale dei nuovi post" in i.ultimo_testo() and "nuovi-post" in i.ultimo_testo()


def test_permessi_mancanti_nel_canale(s):
    # come nel server vero: @everyone non può scrivere e al bot non è ancora stato dato il permesso
    s.social.permessi = discord.Permissions(view_channel=True, read_message_history=True, add_reactions=True)
    i = s.lancia(POST)
    testo = i.ultimo_testo()
    assert s.social.mention in testo and "Invia messaggi" in testo and "Incorpora link" in testo
    assert "Aggiungi reazioni" not in testo.split("manca")[1].split(".")[0]
    assert not s.social.sent


def test_discord_rifiuta_il_messaggio(s):
    s.social.blocca_invio = True
    i = s.lancia(POST)
    assert "rifiutato" in i.ultimo_testo() and not s.social.sent


def test_se_le_reazioni_sono_bloccate_l_annuncio_resta(s):
    s.social.blocca_reazioni = True
    i = s.lancia(POST)
    [msg] = s.social.sent
    assert msg.reactions == [] and "Fatto" in i.ultimo_testo()


def test_il_controllo_del_bot_vede_il_canale_dei_nuovi_post(s):
    voci = {chiave: (canale, mancanti) for chiave, canale, mancanti in controlla_server(s.guild)}
    assert voci["social-post"] == (s.social, [])
    s.social.permessi = discord.Permissions(view_channel=True)
    voci = {chiave: (canale, mancanti) for chiave, canale, mancanti in controlla_server(s.guild)}
    assert voci["social-post"][1] == ["Invia messaggi", "Incorpora link", "Aggiungi reazioni", "Leggi la cronologia dei messaggi"]
