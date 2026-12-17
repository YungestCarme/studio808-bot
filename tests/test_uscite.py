"""Prova le nuove uscite dal mondo: lettura di Deezer, doppioni, limiti, orari, errori e comandi dello staff."""

import asyncio
import socket
import time
from datetime import date, datetime, timezone

import aiohttp
import discord
import pytest
from aiohttp import web

from studio808 import config
from studio808.cogs import uscite
from studio808.cogs.gestione import GestioneCog
from studio808.cogs.uscite import ErroreFonte, Esito, Uscita, UsciteCog
from studio808.db import Database

from fakes import FakeBot, FakeChannel, FakeGuild, FakeInteraction, FakeUser


def esegui(coro):
    return asyncio.run(coro)


def utc(*args):
    return datetime(*args, tzinfo=timezone.utc).timestamp()


ORA = utc(2026, 12, 16, 12, 0)  # 13:00 in Italia, mercoledì 16 dicembre 2026


@pytest.fixture(autouse=True)
def senza_pause(monkeypatch):
    monkeypatch.setattr(uscite, "PAUSA_FONTE", 0)
    monkeypatch.setattr(uscite, "PAUSA_INVIO", 0)


# ----------------------------------------------------------------------------
# Risposte finte di Deezer
# ----------------------------------------------------------------------------


def album(numero, titolo="Titolo", artista="Artista", data="2026-12-11", tipo="album", **altro):
    d = {
        "id": numero,
        "title": titolo,
        "link": f"https://www.deezer.com/album/{numero}",
        "cover": f"https://api.deezer.com/album/{numero}/image",
        "cover_big": f"https://cdn-images.dzcdn.net/images/cover/abc{numero}/500x500-000000-80-0-0.jpg",
        "genre_id": 116,
        "fans": 10,
        "release_date": data,
        "record_type": tipo,
        "explicit_lyrics": False,
        "type": "album",
        "artist": {"id": 7, "name": artista, "type": "artist"},
    }
    d.update(altro)
    return d


def deezer(*elementi):
    return {"data": list(elementi), "total": len(elementi)}


def album_apple(numero, nome="Titolo", artista="Artista", data="2026-12-11", generi=("18", "34"), **altro):
    """Un album come lo scrive il feed delle classifiche di Apple Music."""
    d = {
        "artistName": artista,
        "id": str(numero),
        "name": nome,
        "releaseDate": data,
        "kind": "albums",
        "artistId": "55",
        "artistUrl": "https://music.apple.com/us/artist/artista/55",
        "contentAdvisoryRating": "Explicit",
        "artworkUrl100": f"https://is1-ssl.mzstatic.com/image/thumb/Music/v4/ab/cd/{numero}/100x100bb.png",
        "genres": [{"genreId": g, "name": f"Genere {g}", "url": f"https://itunes.apple.com/us/genre/id{g}"} for g in generi],
        "url": f"https://music.apple.com/us/album/titolo/{numero}",
    }
    d.update(altro)
    return d


def feed_apple(*elementi):
    return {"feed": {"title": "Top Albums", "country": "us", "results": list(elementi)}}


class FonteFinta:
    """Prende il posto di Deezer e di Apple Music: per ogni indirizzo una risposta (o un errore da lanciare)."""

    def __init__(self):
        self.risposte = {}  # numero del genere su Deezer (0 = tutti i generi) -> risposta di editorial/<n>/releases
        self.apple = {}  # paese -> risposta del feed di Apple Music
        self.infos = ErroreFonte("risposta 404")  # risposta di /infos
        self.richieste = []

    async def __call__(self, url):
        self.richieste.append(url)
        if "/editorial/" in url:
            risposta = self.risposte.get(int(url.split("/editorial/")[1].split("/")[0]), deezer())
        elif url.endswith("/infos"):
            risposta = self.infos
        else:
            risposta = self.apple.get(url.split("/api/v2/")[1].split("/")[0], feed_apple())
        if isinstance(risposta, Exception):
            raise risposta
        return risposta

    def editorial(self):
        """I numeri dei generi chiesti a Deezer, nell'ordine."""
        return [int(r.split("/editorial/")[1].split("/")[0]) for r in self.richieste if "/editorial/" in r]

    def paesi_apple(self):
        return [r.split("/api/v2/")[1].split("/")[0] for r in self.richieste if "/api/v2/" in r]


class Scenario:
    def __init__(self):
        self.db = Database(":memory:")
        self.bot_user = FakeUser(999, "bot", bot=True)
        self.canale = FakeChannel("🆕・nuove-uscite", bot_user=self.bot_user)
        self.guild = FakeGuild([self.canale], me=self.bot_user)
        self.bot = FakeBot(self.db, [self.canale])
        self.cog = UsciteCog(self.bot)
        self.fonte = FonteFinta()
        self.cog.scarica = self.fonte
        self.utente = FakeUser(10, "Carmen")
        self.staff = FakeUser(1, "mod", staff=True)

    def inter(self, utente=None):
        return FakeInteraction(utente or self.staff, self.guild, self.canale, self.bot)

    def attiva(self, ogni=3, tetto=6, generi=None):
        self.db.scrivi_impostazione(uscite.K_CANALE, self.canale.id)
        self.db.scrivi_impostazione(uscite.K_OGNI, ogni)
        self.db.scrivi_impostazione(uscite.K_MAX, tetto)
        self.db.scrivi_impostazione(uscite.K_ATTIVA, 1)
        if generi is not None:
            self.db.scrivi_impostazione(uscite.K_GENERI, ",".join(generi))

    def titoli(self):
        return [m.embed.title for m in self.canale.sent]


@pytest.fixture
def s():
    sc = Scenario()
    yield sc
    sc.db.close()


# ----------------------------------------------------------------------------
# Leggere la risposta di Deezer
# ----------------------------------------------------------------------------


def test_legge_un_album_normale():
    [u] = uscite.leggi_uscite(
        deezer(album(123, "Notte Fonda", "Sfera X", "2026-12-12", "single", explicit_lyrics=True)), "Hip-hop / Rap"
    )
    assert u.id == "123" and u.titolo == "Notte Fonda" and u.artista == "Sfera X"
    assert u.tipo == "Singolo" and u.data == date(2026, 12, 12) and u.esplicita is True
    assert u.link == "https://www.deezer.com/album/123" and u.genere == "Hip-hop / Rap"
    assert u.copertina.startswith("https://cdn-images.dzcdn.net/") and "500x500" in u.copertina


def test_i_tipi_di_uscita():
    tipi = {"album": "Album", "single": "Singolo", "ep": "EP", "compile": "Raccolta", "boh": "Uscita"}
    for record, nome in tipi.items():
        assert uscite.leggi_uscite(deezer(album(1, tipo=record)), "x")[0].tipo == nome
    senza = album(1)
    del senza["record_type"]
    assert uscite.leggi_uscite(deezer(senza), "x")[0].tipo == "Uscita"


def test_salta_quello_che_non_e_chiaro():
    sporchi = [
        "una stringa",
        None,
        12,
        {"title": "senza numero", "artist": {"name": "A"}},
        album("abc", "numero strano"),
        album(True, "numero booleano"),
        album(5, "   "),  # titolo vuoto
        album(6, "Entra nel mio server discord.gg/abc123"),  # invito ad altri server
        album(7, "Ok", "Vieni su discord.com/invite/abc"),
    ]
    assert uscite.leggi_uscite(deezer(*sporchi), "x") == []
    buoni = uscite.leggi_uscite(deezer(*sporchi, album(8, "Questo sì")), "x")
    assert [u.id for u in buoni] == ["8"]


def test_numero_come_testo_e_spazi_nei_nomi():
    [u] = uscite.leggi_uscite(deezer(album("42", "  Due   spazi  ", " Un   Artista ")), "x")
    assert u.id == "42" and u.titolo == "Due spazi" and u.artista == "Un Artista"


def test_artista_mancante():
    senza = album(1)
    del senza["artist"]
    [u] = uscite.leggi_uscite(deezer(senza, album(2, artista=None)), "x")[:1]
    assert u.artista == ""
    assert uscite.leggi_uscite(deezer(album(3, artist="non è un dizionario")), "x")[0].artista == ""


def test_link_e_copertine_strani_non_passano():
    [u] = uscite.leggi_uscite(
        deezer(album(9, link="https://sito-truffa.example/album/9", cover_big="https://sito-truffa.example/x.jpg")), "x"
    )
    assert u.link == "https://www.deezer.com/album/9"  # il link brutto viene sostituito con quello giusto
    assert u.copertina == "https://api.deezer.com/album/9/image"  # prende la prima copertina valida
    [u] = uscite.leggi_uscite(deezer(album(9, link="http://www.deezer.com/album/9", cover_big="http://cdn.dzcdn.net/x.jpg")), "x")
    assert u.link == "https://www.deezer.com/album/9" and u.copertina.startswith("https://api.deezer.com/")
    [u] = uscite.leggi_uscite(
        deezer(album(9, cover="https://altro.example/c.jpg", cover_big=None, cover_xl=None, cover_medium=None)), "x"
    )
    assert u.copertina is None
    [u] = uscite.leggi_uscite(deezer(album(9, link="https://evildeezer.com/album/9")), "x")
    assert u.link == "https://www.deezer.com/album/9"  # "evildeezer.com" non è un sottodominio di deezer.com


def test_date_strane():
    for valore in (None, "", "0000-00-00", "2026-13-45", "2026-02-31", "ieri", 20261211, "11/12/2026"):
        assert uscite.leggi_uscite(deezer(album(1, data=valore)), "x")[0].data is None, valore
    assert uscite.leggi_uscite(deezer(album(1, data="2026-12-11T10:00:00")), "x")[0].data == date(2026, 12, 11)


def test_risposte_di_errore_di_deezer():
    with pytest.raises(ErroreFonte, match="Quota limit exceeded"):
        uscite.leggi_uscite({"error": {"type": "Exception", "message": "Quota limit exceeded", "code": 4}}, "x")
    with pytest.raises(ErroreFonte, match="Deezer dice"):
        uscite.leggi_uscite({"error": "guasto"}, "x")
    for strana in ([], "testo", None, {"data": "non una lista"}, {"altro": 1}):
        with pytest.raises(ErroreFonte, match="inattesa"):
            uscite.leggi_uscite(strana, "x")
    assert uscite.leggi_uscite({"data": []}, "x") == []


def test_chiavi_per_ricordare_le_uscite():
    a = Uscita("1", "Notte", "Sfera X", "Album", None, "https://www.deezer.com/album/1", None, False, "x")
    b = Uscita("2", "NOTTE!", "sfera x", "Album", None, "https://www.deezer.com/album/2", None, False, "y")
    c = Uscita("3", "Notte", "Sfera X", "Singolo", None, "https://www.deezer.com/album/3", None, False, "x")
    assert uscite.chiavi_uscita(a)[0] != uscite.chiavi_uscita(b)[0]
    assert uscite.chiavi_uscita(a)[1] == uscite.chiavi_uscita(b)[1]  # stessa uscita con un altro numero
    assert uscite.chiavi_uscita(a)[1] != uscite.chiavi_uscita(c)[1]  # un singolo e un album sono cose diverse


# ----------------------------------------------------------------------------
# Come appare l'annuncio
# ----------------------------------------------------------------------------


def test_annuncio():
    [u] = uscite.leggi_uscite(deezer(album(123, "Notte Fonda", "Sfera X", "2026-12-12", "ep", explicit_lyrics=True)), "Pop")
    e = uscite.costruisci_uscita(u)
    assert e.title == "🆕 Notte Fonda" and e.url == "https://www.deezer.com/album/123"
    assert e.description == "**Sfera X**\nEP · Explicit · 12/12/2026"
    assert [(f.name, f.value) for f in e.fields] == [
        ("🎧 Ascolta", "[Apri su Deezer](https://www.deezer.com/album/123)"),
        ("🎼 Genere", "Pop"),
    ]
    assert e.thumbnail.url == u.copertina and e.footer.text == "Dal mondo · fonte Deezer"
    assert e.color.value == config.COLORE


def test_annuncio_senza_data_artista_e_copertina():
    u = Uscita("5", "Solo titolo", "", "Uscita", None, "https://www.deezer.com/album/5", None, False, "Pop")
    e = uscite.costruisci_uscita(u)
    assert e.description == "Uscita" and not e.thumbnail


def test_annuncio_con_testi_lunghi_e_strani():
    lungo = "x" * 1500
    u = Uscita("5", lungo, "**finto grassetto** [link](https://x.example) @everyone " + lungo, "Album",
               date(2026, 12, 1), "https://www.deezer.com/album/5", None, False, lungo)
    e = uscite.costruisci_uscita(u)
    assert len(e.title) <= 256 and len(e.description) < 4096 and len(e) < 6000
    assert all(len(f.value) <= 1024 for f in e.fields)
    assert "\\*\\*finto grassetto\\*\\*" in e.description  # il testo dell'artista non diventa grassetto o link
    assert "\\[link\\]\\(https://x.example\\)" in e.description
    u = Uscita("5", "T", "A", "Album", None, "https://www.deezer.com/album/(5)", None, False, "x")
    assert "%29" in uscite.costruisci_uscita(u).fields[0].value  # la parentesi non rompe il link


# ----------------------------------------------------------------------------
# L'archivio delle uscite già viste
# ----------------------------------------------------------------------------


def test_archivio_uscite_viste():
    db = Database(":memory:")
    assert not db.uscita_vista("deezer", ["id:1", "nome:x"]) and not db.uscita_vista("deezer", [])
    db.segna_uscita("deezer", ["id:1", "nome:x"], "Titolo", "Artista", True, now=100)
    assert db.uscita_vista("deezer", ["id:1"]) and db.uscita_vista("deezer", ["id:99", "nome:x"])
    assert not db.uscita_vista("deezer", ["id:2"]) and not db.uscita_vista("altra-fonte", ["id:1"])
    db.segna_uscita("deezer", ["id:1", "nome:x"], "Altro", "Altro", False, now=200)  # già nota: non cambia
    ultima = db.ultima_uscita_pubblicata("deezer")
    assert (ultima["titolo"], ultima["artista"], ultima["visto_il"]) == ("Titolo", "Artista", 100)
    db.segna_uscita("deezer", ["id:2", "nome:y"], "Secondo", "Bis", True, now=300)
    db.segna_uscita("deezer", ["id:3", "nome:z"], "Scartato", "Bis", False, now=400)
    assert db.ultima_uscita_pubblicata("deezer")["titolo"] == "Secondo"  # le scartate non contano
    assert db.pulisci_uscite("deezer", 250) == 2  # id:1 e nome:x
    assert not db.uscita_vista("deezer", ["id:1"]) and db.uscita_vista("deezer", ["id:2"])
    db.close()


# ----------------------------------------------------------------------------
# Un controllo completo
# ----------------------------------------------------------------------------


def test_pubblica_prima_le_piu_recenti_e_non_ripete(s):
    s.attiva()
    s.fonte.risposte[116] = deezer(*[album(i, f"T{i}", data=f"2026-12-{9 + i:02d}") for i in range(1, 8)])  # 10..16 dicembre
    esito = esegui(s.cog.giro(ORA))  # a ogni giro al massimo 3
    assert s.titoli() == ["🆕 T7", "🆕 T6", "🆕 T5"]
    assert (esito.trovate, esito.nuove, esito.pubblicate) == (7, 7, 3) and not esito.errore
    esegui(s.cog.giro(ORA + 3 * 3600))
    assert s.titoli() == ["🆕 T7", "🆕 T6", "🆕 T5", "🆕 T4", "🆕 T3", "🆕 T2"]
    esito = esegui(s.cog.giro(ORA + 6 * 3600))  # il tetto di 6 al giorno è raggiunto
    assert len(s.canale.sent) == 6 and esito.limite_giorno and esito.nuove == 1 and esito.pubblicate == 0
    assert "limite di oggi raggiunto" in s.db.leggi_impostazione(uscite.K_ESITO)


def test_il_giorno_dopo_ricomincia_a_contare(s):
    s.attiva(tetto=2)
    s.fonte.risposte[116] = deezer(*[album(i, f"T{i}", data=f"2026-12-{9 + i:02d}") for i in range(1, 6)])
    esegui(s.cog.giro(ORA, massimo=5))
    assert s.titoli() == ["🆕 T5", "🆕 T4"]
    esegui(s.cog.giro(ORA + 3600, massimo=5))
    assert len(s.canale.sent) == 2
    esegui(s.cog.giro(ORA + 86400, massimo=5))  # il 17 dicembre
    assert s.titoli()[2:] == ["🆕 T3", "🆕 T2"]
    assert s.db.leggi_impostazione(uscite.K_GIORNO) == "2026-12-17" and s.db.leggi_impostazione(uscite.K_OGGI) == "2"


def test_un_giro_manuale_ne_pubblica_di_piu(s):
    s.attiva()
    s.fonte.risposte[116] = deezer(*[album(i, f"T{i}", data=f"2026-12-{9 + i:02d}") for i in range(1, 8)])
    esegui(s.cog.giro(ORA, massimo=config.USCITE_PER_GIRO_MANUALE))
    assert len(s.canale.sent) == 5
    esegui(s.cog.giro(ORA + 60, massimo=config.USCITE_PER_GIRO_MANUALE))  # resta 1 solo posto per oggi
    assert len(s.canale.sent) == 6


def test_stessa_uscita_in_due_generi_o_con_due_numeri_esce_una_volta(s):
    s.attiva()
    s.fonte.risposte[116] = deezer(album(1, "Doppia", "Sfera X"), album(2, "Solo rap"))
    s.fonte.risposte[132] = deezer(album(1, "Doppia", "Sfera X"), album(3, "doppia!", "SFERA X"), album(4, "Solo pop"))
    esito = esegui(s.cog.giro(ORA, massimo=10))
    assert sorted(s.titoli()) == ["🆕 Doppia", "🆕 Solo pop", "🆕 Solo rap"] and esito.trovate == 4
    campi = {m.embed.title: m.embed.fields[1].value for m in s.canale.sent}
    assert campi["🆕 Doppia"] == "Hip-hop / Rap"  # vale il primo genere in cui è comparsa
    esegui(s.cog.giro(ORA + 3600, massimo=10))
    assert len(s.canale.sent) == 3  # niente ripetizioni nemmeno ai giri dopo


def test_uscite_future_arrivano_il_giorno_giusto(s):
    s.attiva()
    s.fonte.risposte[116] = deezer(album(1, "Domani", data="2026-12-17"), album(2, "Oggi", data="2026-12-16"))
    esegui(s.cog.giro(ORA, massimo=10))
    assert s.titoli() == ["🆕 Oggi"]
    esegui(s.cog.giro(ORA + 86400, massimo=10))  # il 17
    assert s.titoli() == ["🆕 Oggi", "🆕 Domani"]


def test_le_uscite_troppo_vecchie_si_saltano_per_sempre(s):
    s.attiva()
    limite = config.USCITE_ETA_MASSIMA_GIORNI
    s.fonte.risposte[116] = deezer(
        album(1, "Vecchia", data="2026-11-01"),
        album(2, "Al limite", data=date.fromordinal(date(2026, 12, 16).toordinal() - limite).isoformat()),
        album(3, "Quasi", data=date.fromordinal(date(2026, 12, 16).toordinal() - limite - 1).isoformat()),
    )
    esito = esegui(s.cog.giro(ORA, massimo=10))
    assert s.titoli() == ["🆕 Al limite"] and esito.nuove == 1
    esegui(s.cog.giro(ORA + 20 * 86400, massimo=10))  # anche settimane dopo non tornano
    assert s.titoli() == ["🆕 Al limite"]


def test_senza_data_si_pubblica_lo_stesso(s):
    s.attiva()
    s.fonte.risposte[116] = deezer(album(1, "Senza data", data=None), album(2, "Con data", data="2026-12-10"))
    esegui(s.cog.giro(ORA, massimo=10))
    assert s.titoli() == ["🆕 Senza data", "🆕 Con data"]  # senza data conta come "di oggi"


def test_i_generi_scelti_sono_gli_unici_chiesti(s):
    s.attiva(generi=["hiphop", "elettronica"])
    s.fonte.risposte[116] = deezer(album(1))
    esegui(s.cog.giro(ORA))
    assert s.fonte.editorial() == [116, 106]
    assert all(r.startswith(config.DEEZER_API) and r.endswith("/releases?limit=50") for r in s.fonte.richieste)
    assert len(s.fonte.richieste) == 2  # Deezer ha dato novità: niente piani B


def test_reazioni_per_votare(s):
    s.attiva()
    s.fonte.risposte[116] = deezer(album(1))
    esegui(s.cog.giro(ORA))
    assert [r.emoji for r in s.canale.sent[0].reactions] == ["🔥", "👏"]
    s.canale.blocca_reazioni = True  # niente reazioni: l'annuncio esce comunque
    s.fonte.risposte[116] = deezer(album(2, "Altra"))
    esegui(s.cog.giro(ORA + 3600))
    assert len(s.canale.sent) == 2 and s.canale.sent[1].reactions == []


# ------------------------------------------------------------- quando qualcosa va storto


def test_deezer_non_risponde(s):
    s.attiva()
    for _, numero in config.USCITE_GENERI.values():
        s.fonte.risposte[numero] = ErroreFonte("risposta 503")
    esito = esegui(s.cog.giro(ORA))
    assert not s.canale.sent and esito.errore and "Non riesco a leggere Deezer" in esito.errore
    assert esito.riassunto().startswith("⚠️ Non riesco a leggere Deezer")
    assert s.db.leggi_impostazione(uscite.K_ESITO) == esito.riassunto()
    assert s.db.leggi_impostazione(uscite.K_ULTIMO) == str(int(ORA))  # segna il tentativo: non riprova ogni minuto
    s.fonte.risposte.clear()  # Deezer torna: al giro dopo funziona
    s.fonte.risposte[116] = deezer(album(1))
    esegui(s.cog.giro(ORA + 3 * 3600))
    assert len(s.canale.sent) == 1


def test_un_genere_che_non_risponde_non_ferma_gli_altri(s):
    s.attiva()
    s.fonte.risposte[116] = ErroreFonte("tempo scaduto")
    s.fonte.risposte[132] = {"error": {"message": "Quota limit exceeded"}}
    s.fonte.risposte[165] = deezer(album(1, "R&B nuovo"))
    esito = esegui(s.cog.giro(ORA))
    assert s.titoli() == ["🆕 R&B nuovo"] and not esito.errore
    assert esito.problemi == ["Hip-hop / Rap: tempo scaduto", "Pop: Deezer dice: Quota limit exceeded"]
    assert "⚠️ Hip-hop / Rap: tempo scaduto; Pop: Deezer dice: Quota limit exceeded" in esito.riassunto()


def test_elenco_vuoto_viene_segnalato(s):
    s.attiva()
    esito = esegui(s.cog.giro(ORA))
    assert esito.errore == "Deezer e Apple Music hanno risposto, ma senza nessuna uscita dei generi scelti."
    assert not s.canale.sent and esito.riassunto() == f"⚠️ {esito.errore}"


def test_canale_cancellato_o_senza_permessi(s):
    s.attiva()
    s.fonte.risposte[116] = deezer(album(1))
    s.db.scrivi_impostazione(uscite.K_CANALE, 123456)
    esito = esegui(s.cog.giro(ORA))
    assert "Non trovo più il canale" in esito.errore and not s.fonte.richieste  # non disturba nemmeno Deezer
    s.db.scrivi_impostazione(uscite.K_CANALE, s.canale.id)
    s.canale.permessi = discord.Permissions(view_channel=True)
    esito = esegui(s.cog.giro(ORA))
    assert "non può scrivere" in esito.errore and not s.canale.sent and not s.fonte.richieste


def test_se_discord_rifiuta_l_annuncio_non_lo_perde(s):
    s.attiva()
    s.fonte.risposte[116] = deezer(album(1, "Prima"))
    s.canale.blocca_invio = True
    esito = esegui(s.cog.giro(ORA))
    assert esito.pubblicate == 0 and "Discord ha rifiutato" in esito.errore and not s.canale.sent
    assert s.db.leggi_impostazione(uscite.K_OGGI) is None  # non conta come pubblicata
    s.canale.blocca_invio = False
    esegui(s.cog.giro(ORA + 3 * 3600))
    assert s.titoli() == ["🆕 Prima"]


def test_nessun_genere_scelto(s):
    s.attiva()
    s.db.scrivi_impostazione(uscite.K_GENERI, "")
    assert "Nessun genere" in esegui(s.cog.giro(ORA)).errore
    s.db.scrivi_impostazione(uscite.K_GENERI, "rock,hiphop")  # un genere sconosciuto viene ignorato
    assert s.cog.generi_attivi() == ["hiphop"]


def test_si_dimentica_delle_uscite_vecchissime(s):
    s.attiva()
    s.db.segna_uscita(uscite.FONTE, ["id:777", "nome:x"], "Antica", "Boh", True, now=ORA - 200 * 86400)
    s.fonte.risposte[116] = deezer(album(1))
    esegui(s.cog.giro(ORA))
    assert not s.db.uscita_vista(uscite.FONTE, ["id:777"]) and s.db.uscita_vista(uscite.FONTE, ["id:1"])


# ----------------------------------------------------------------------------
# Il controllo automatico: quando parte
# ----------------------------------------------------------------------------


def test_non_parte_se_spento_o_non_impostato(s):
    s.fonte.risposte[116] = deezer(album(1))
    esegui(s.cog.controlla(ORA))
    s.attiva()
    s.db.scrivi_impostazione(uscite.K_ATTIVA, 0)
    esegui(s.cog.controlla(ORA))
    assert not s.canale.sent and not s.fonte.richieste


def test_rispetta_l_intervallo(s):
    s.attiva(ogni=3)
    s.fonte.risposte[116] = deezer(album(1))
    esegui(s.cog.controlla(ORA))
    assert len(s.canale.sent) == 1
    richieste = len(s.fonte.richieste)
    esegui(s.cog.controlla(ORA + 3 * 3600 - 60))  # mancano 60 secondi
    assert len(s.fonte.richieste) == richieste
    esegui(s.cog.controlla(ORA + 3 * 3600))
    assert len(s.fonte.richieste) > richieste
    s.db.scrivi_impostazione(uscite.K_OGNI, 1)
    richieste = len(s.fonte.richieste)
    esegui(s.cog.controlla(ORA + 4 * 3600))
    assert len(s.fonte.richieste) > richieste


def test_di_notte_non_pubblica_e_al_mattino_recupera(s):
    s.attiva()
    s.fonte.risposte[116] = deezer(album(1))
    prima, dopo = config.USCITE_ORE_ATTIVE
    assert (prima, dopo) == (8, 23)
    # in Italia a dicembre sono UTC+1
    for ora_utc in (utc(2026, 12, 16, 22, 0), utc(2026, 12, 17, 2, 0), utc(2026, 12, 17, 6, 59)):  # 23:00, 03:00, 07:59
        esegui(s.cog.controlla(ora_utc))
    assert not s.canale.sent and not s.fonte.richieste
    esegui(s.cog.controlla(utc(2026, 12, 17, 7, 0)))  # 08:00
    assert len(s.canale.sent) == 1


def test_l_ultima_ora_utile(s):
    s.attiva()
    s.fonte.risposte[116] = deezer(album(1))
    esegui(s.cog.controlla(utc(2026, 12, 16, 21, 59)))  # 22:59 in Italia
    assert len(s.canale.sent) == 1


def test_estate_con_l_ora_legale(s):
    s.attiva()
    s.fonte.risposte[116] = deezer(album(1, data="2026-07-01"))
    esegui(s.cog.controlla(utc(2026, 7, 1, 5, 59)))  # 07:59 in Italia (UTC+2)
    assert not s.canale.sent
    esegui(s.cog.controlla(utc(2026, 7, 1, 6, 0)))  # 08:00
    assert len(s.canale.sent) == 1


def test_se_sta_gia_controllando_non_parte_un_secondo_giro(s):
    s.attiva()
    s.fonte.risposte[116] = deezer(album(1))

    async def prova():
        async with s.cog._lock:
            await s.cog.controlla(ORA)

    esegui(prova())
    assert not s.canale.sent and not s.fonte.richieste


def test_un_errore_imprevisto_non_ferma_il_ciclo(s, monkeypatch):
    s.attiva()
    chiamate = []

    async def rotta(url):
        chiamate.append(url)
        raise RuntimeError("boom")

    s.cog.scarica = rotta
    esito = esegui(s.cog.giro(ORA))  # l'errore non esce: finisce nel registro e nello stato
    assert "Errore imprevisto" in esito.errore and not s.canale.sent
    assert s.db.leggi_impostazione(uscite.K_ESITO).startswith("⚠️ Errore imprevisto") and not s.cog._lock.locked()
    monkeypatch.setattr(time, "time", lambda: ORA + 4 * 3600)  # 17:00 in Italia
    esegui(s.cog.controllo())  # il ciclo vero e proprio gira, trova l'errore e va avanti
    assert len(chiamate) == 2 and not s.cog._lock.locked()


# ----------------------------------------------------------------------------
# I comandi dello staff
# ----------------------------------------------------------------------------


def test_imposta_accende_e_fa_il_primo_giro(s, monkeypatch):
    monkeypatch.setattr(time, "time", lambda: ORA)
    s.fonte.risposte[116] = deezer(*[album(i, f"T{i}", data=f"2026-12-{9 + i:02d}") for i in range(1, 8)])
    i = s.inter()
    esegui(s.cog.imposta.callback(s.cog, i, None, 3, 6))  # nessun canale: usa quello delle nuove uscite
    testo = i.ultimo_testo()
    assert "**3 ore**" in testo and "**6 uscite al giorno**" in testo and s.canale.mention in testo
    assert "pubblicate: 5" in testo and "/uscite-gestione stato" in testo
    assert s.titoli() == ["🆕 T7", "🆕 T6", "🆕 T5", "🆕 T4", "🆕 T3"]
    assert s.db.leggi_impostazione(uscite.K_CANALE) == str(s.canale.id)
    assert s.db.leggi_impostazione(uscite.K_OGNI) == "3" and s.db.leggi_impostazione(uscite.K_MAX) == "6"
    assert s.db.leggi_impostazione(uscite.K_ATTIVA) == "1"
    assert i.response.inviati == [] and i.followup.inviati[0]["ephemeral"] is True  # risposta privata


def test_imposta_con_un_canale_scelto_e_valori_diversi(s, monkeypatch):
    monkeypatch.setattr(time, "time", lambda: ORA)
    altro = FakeChannel("musica-nuova", bot_user=s.bot_user)
    s.guild = FakeGuild([s.canale, altro], me=s.bot_user)
    s.bot = FakeBot(s.db, [s.canale, altro])
    s.cog.bot = s.bot
    s.fonte.risposte[116] = deezer(album(1))
    i = s.inter()
    esegui(s.cog.imposta.callback(s.cog, i, altro, 6, 10))
    assert len(altro.sent) == 1 and not s.canale.sent
    assert s.db.leggi_impostazione(uscite.K_CANALE) == str(altro.id) and s.db.leggi_impostazione(uscite.K_MAX) == "10"
    assert "**6 ore**" in i.ultimo_testo()


def test_imposta_solo_staff_e_con_i_permessi(s):
    i = s.inter(s.utente)
    esegui(s.cog.imposta.callback(s.cog, i, None, 3, 6))
    assert "solo per lo staff" in i.ultimo_testo() and s.db.leggi_impostazione(uscite.K_ATTIVA) is None
    s.canale.permessi = discord.Permissions(view_channel=True)
    i = s.inter()
    esegui(s.cog.imposta.callback(s.cog, i, s.canale, 3, 6))
    assert "manca" in i.ultimo_testo() and s.db.leggi_impostazione(uscite.K_ATTIVA) is None and not s.fonte.richieste


def test_imposta_senza_canale_delle_nuove_uscite(s):
    altro = FakeChannel("chat-generale", bot_user=s.bot_user)
    guild = FakeGuild([altro], me=s.bot_user)
    i = FakeInteraction(s.staff, guild, altro, s.bot)
    esegui(s.cog.imposta.callback(s.cog, i, None, 3, 6))
    assert "Non trovo il canale delle nuove uscite" in i.ultimo_testo() and s.db.leggi_impostazione(uscite.K_ATTIVA) is None


def test_imposta_dice_com_e_andata_anche_se_deezer_non_risponde(s, monkeypatch):
    monkeypatch.setattr(time, "time", lambda: ORA)
    for _, numero in config.USCITE_GENERI.values():
        s.fonte.risposte[numero] = ErroreFonte("risposta 403")
    i = s.inter()
    esegui(s.cog.imposta.callback(s.cog, i, None, 3, 6))
    assert "Fatto!" in i.ultimo_testo() and "⚠️ Non riesco a leggere Deezer" in i.ultimo_testo() and "403" in i.ultimo_testo()
    assert s.db.leggi_impostazione(uscite.K_ATTIVA) == "1"  # resta acceso: riprova da solo


def test_stato_e_spegni(s, monkeypatch):
    monkeypatch.setattr(time, "time", lambda: ORA)
    i = s.inter()
    esegui(s.cog.stato.callback(s.cog, i))
    assert "non sono ancora impostate" in i.ultimo_testo()
    s.attiva()
    i = s.inter()
    esegui(s.cog.stato.callback(s.cog, i))
    testo = i.ultimo_testo()
    assert "🟢 Accese" in testo and f"<#{s.canale.id}>" in testo and "ogni 3 ore" in testo
    assert "tra le 08:00 e le 23:00" in testo and "Pubblicate oggi: 0 su 6" in testo and "ancora mai" in testo
    assert "Hip-hop / Rap, Pop, R&B, Elettronica" in testo and "Nessun controllo fatto finora" in testo
    s.fonte.risposte[116] = deezer(album(1, "Notte *Fonda*", "Sfera_X"))
    esegui(s.cog.giro(ORA))
    i = s.inter()
    esegui(s.cog.stato.callback(s.cog, i))
    testo = i.ultimo_testo()
    assert f"<t:{int(ORA)}:R>" in testo and "Pubblicate oggi: 1 su 6" in testo and "pubblicate: 1" in testo
    assert "Ultima uscita pubblicata: Sfera\\_X – Notte \\*Fonda\\*" in testo
    i = s.inter()
    esegui(s.cog.spegni.callback(s.cog, i))
    assert s.db.leggi_impostazione(uscite.K_ATTIVA) == "0" and "spente" in i.ultimo_testo()
    i = s.inter()
    esegui(s.cog.stato.callback(s.cog, i))
    assert "⚪ Spente" in i.ultimo_testo()
    for comando in (s.cog.stato, s.cog.spegni):
        i = s.inter(s.utente)
        esegui(comando.callback(s.cog, i))
        assert "solo per lo staff" in i.ultimo_testo()


def test_controlla_ora(s, monkeypatch):
    monkeypatch.setattr(time, "time", lambda: ORA)
    i = s.inter()
    esegui(s.cog.controlla_ora.callback(s.cog, i))
    assert "prima scegli il canale" in i.ultimo_testo().lower() and not s.fonte.richieste
    s.attiva()
    s.fonte.risposte[116] = deezer(album(1, "Fresca", data="2026-12-15"))
    i = s.inter()
    esegui(s.cog.controlla_ora.callback(s.cog, i))
    assert "in elenco: 1" in i.ultimo_testo() and s.titoli() == ["🆕 Fresca"]
    i = s.inter(s.utente)
    esegui(s.cog.controlla_ora.callback(s.cog, i))
    assert "solo per lo staff" in i.ultimo_testo()


def test_controlla_ora_pubblica_fino_a_cinque(s, monkeypatch):
    monkeypatch.setattr(time, "time", lambda: ORA)
    s.attiva()
    s.fonte.risposte[116] = deezer(*[album(i, f"T{i}", data=f"2026-12-{9 + i:02d}") for i in range(1, 8)])
    i = s.inter()
    esegui(s.cog.controlla_ora.callback(s.cog, i))
    assert len(s.canale.sent) == 5 and "pubblicate: 5" in i.ultimo_testo()
    assert i.response.inviati == []


def test_generi(s):
    i = s.inter()
    esegui(s.cog.generi.callback(s.cog, i, None, None, None, None))  # senza scelte li mostra e basta
    assert "Hip-hop / Rap, Pop, R&B, Elettronica" in i.ultimo_testo()
    i = s.inter()
    esegui(s.cog.generi.callback(s.cog, i, None, False, None, None))
    assert s.db.leggi_impostazione(uscite.K_GENERI) == "hiphop,rnb,elettronica" and "Pop" not in i.ultimo_testo()
    i = s.inter()
    esegui(s.cog.generi.callback(s.cog, i, False, None, True, False))
    assert s.db.leggi_impostazione(uscite.K_GENERI) == "rnb"
    i = s.inter()
    esegui(s.cog.generi.callback(s.cog, i, True, True, None, None))  # l'ordine torna quello di sempre
    assert s.db.leggi_impostazione(uscite.K_GENERI) == "hiphop,pop,rnb"
    i = s.inter()
    esegui(s.cog.generi.callback(s.cog, i, False, False, False, False))
    assert "almeno un genere" in i.ultimo_testo() and s.db.leggi_impostazione(uscite.K_GENERI) == "hiphop,pop,rnb"
    i = s.inter(s.utente)
    esegui(s.cog.generi.callback(s.cog, i, False, None, None, None))
    assert "solo per lo staff" in i.ultimo_testo() and s.db.leggi_impostazione(uscite.K_GENERI) == "hiphop,pop,rnb"


def test_i_generi_del_comando_sono_quelli_della_configurazione():
    import inspect

    parametri = [p for p in inspect.signature(UsciteCog.generi.callback).parameters if p not in ("self", "interaction")]
    assert parametri == list(config.USCITE_GENERI) and set(config.USCITE_GENERI_PREDEFINITI) <= set(config.USCITE_GENERI)
    for nome, numero in config.USCITE_GENERI.values():
        assert nome and isinstance(numero, int)


def test_la_riga_di_bot_controllo(s):
    gestione = GestioneCog(s.bot)
    assert "spente" in gestione.riga_uscite()
    s.attiva(ogni=4)
    assert "ancora nessun controllo" in gestione.riga_uscite() and gestione.riga_uscite().startswith("✅")
    s.fonte.risposte[116] = deezer(album(1))
    esegui(s.cog.giro(ORA))
    riga = gestione.riga_uscite()
    assert riga.startswith("✅") and f"<#{s.canale.id}>" in riga and "ogni 4 ore" in riga and "pubblicate: 1" in riga
    s.fonte.risposte.clear()
    for _, numero in config.USCITE_GENERI.values():
        s.fonte.risposte[numero] = ErroreFonte("risposta 500")
    esegui(s.cog.giro(ORA + 3600))
    assert gestione.riga_uscite().startswith("⚠️")
    s.db.scrivi_impostazione(uscite.K_ATTIVA, 0)
    assert "spente" in gestione.riga_uscite()


def test_esito_riassunto():
    assert Esito(errore="guasto").riassunto() == "⚠️ guasto"
    assert Esito(trovate=3, nuove=2, pubblicate=1).riassunto() == "Deezer · in elenco: 3 · nuove: 2 · pubblicate: 1"
    completo = Esito(trovate=3, nuove=2, pubblicate=0, limite_giorno=True, problemi=["Pop: tempo scaduto"], errore="x").riassunto()
    assert "limite di oggi raggiunto" in completo and "⚠️ Pop: tempo scaduto" in completo and completo.endswith("⚠️ x")


# ----------------------------------------------------------------------------
# Quando Deezer risponde ma è vuoto: l'elenco di tutti i generi, poi Apple Music
# ----------------------------------------------------------------------------


def test_apple_legge_gli_album_dei_generi_scelti():
    feed = feed_apple(
        album_apple(101, "Notte Fonda - Single", "Sfera X", "2026-12-12", generi=("18", "34")),
        album_apple(102, "Radio Pop", "Luce", "2026-12-10", generi=("14", "34"), contentAdvisoryRating=""),
        album_apple(103, "Chitarre", "Band", "2026-12-10", generi=("21", "34")),  # rock: non è tra i generi
        album_apple(104, "Balli (Remix) - EP", "DJ Zeta", "2026-12-09", generi=("17",)),  # dance: conta come elettronica
    )
    lette, quanti = uscite.leggi_apple(feed, ["hiphop", "pop", "rnb", "elettronica"])
    assert quanti == 4 and [u.id for u in lette] == ["apple:101", "apple:102", "apple:104"]
    prima = lette[0]
    assert (prima.titolo, prima.tipo, prima.artista, prima.genere) == ("Notte Fonda", "Singolo", "Sfera X", "Hip-hop / Rap")
    assert prima.data == date(2026, 12, 12) and prima.esplicita is True and prima.fonte == "Apple Music"
    assert prima.link == "https://music.apple.com/us/album/titolo/101"
    assert prima.copertina == "https://is1-ssl.mzstatic.com/image/thumb/Music/v4/ab/cd/101/600x600bb.png"
    assert (lette[1].tipo, lette[1].esplicita, lette[1].genere) == ("Album", False, "Pop")
    assert (lette[2].tipo, lette[2].titolo, lette[2].genere) == ("EP", "Balli (Remix)", "Elettronica")
    solo_pop, _ = uscite.leggi_apple(feed, ["pop"])
    assert [u.id for u in solo_pop] == ["apple:102"]


def test_apple_salta_quello_che_non_e_chiaro():
    feed = feed_apple(
        album_apple(1, "Buono"),
        "non è un album",
        album_apple("abc", "Numero strano"),
        album_apple(2, "   "),  # senza titolo
        album_apple(3, "Senza link", url=None),
        album_apple(4, "Link altrove", url="https://sito-strano.example/album/4"),
        album_apple(5, "Vieni su discord.gg/abc123", "Qualcuno"),  # niente inviti ad altri server
        album_apple(6, "Generi rotti", genres="boh"),
        album_apple(7, "Copertina altrove", artworkUrl100="https://example.com/x/100x100bb.png"),
        album_apple(8, "Data zero", releaseDate="0000-00-00"),
    )
    lette, quanti = uscite.leggi_apple(feed, ["hiphop"])
    assert quanti == 10  # tutti gli elementi della lista, anche quelli scartati
    assert [u.id for u in lette] == ["apple:1", "apple:7", "apple:8"]
    assert lette[1].copertina is None and lette[2].data is None  # senza miniatura da siti strani, senza data inventata


def test_apple_feed_strano():
    for strano in (None, [], "testo", {}, {"feed": None}, {"feed": {}}, {"feed": {"results": "boh"}}):
        with pytest.raises(ErroreFonte, match="risposta inattesa"):
            uscite.leggi_apple(strano, ["hiphop"])
    assert uscite.leggi_apple({"feed": {"results": []}}, ["hiphop"]) == ([], 0)


def test_annuncio_di_apple_music_e_senza_genere():
    u = Uscita("apple:1", "Titolo", "Artista", "Album", date(2026, 12, 15), "https://music.apple.com/us/album/x/1", None, False, "", fonte="Apple Music")
    e = uscite.costruisci_uscita(u)
    assert e.footer.text == "Dal mondo · fonte Apple Music" and [c.name for c in e.fields] == ["🎧 Ascolta"]
    assert "Apri su Apple Music" in e.fields[0].value
    deezer_u = Uscita("1", "Titolo", "Artista", "Album", None, "https://www.deezer.com/album/1", None, False, "Pop")
    e = uscite.costruisci_uscita(deezer_u)
    assert e.footer.text == "Dal mondo · fonte Deezer" and [c.name for c in e.fields] == ["🎧 Ascolta", "🎼 Genere"]


def test_la_configurazione_di_apple_music_e_coerente():
    assert set(config.USCITE_GENERI_APPLE) == set(config.USCITE_GENERI)
    assert all(g.isdigit() for numeri in config.USCITE_GENERI_APPLE.values() for g in numeri)
    assert all(len(p) == 2 and p.islower() for p in config.USCITE_PAESI_APPLE) and config.USCITE_PAESI_APPLE
    indirizzo = config.APPLE_FEED.format(paese="it")
    assert indirizzo.startswith("https://") and "/it/music/most-played/50/albums.json" in indirizzo


def test_deezer_vuoto_prova_l_elenco_di_tutti_i_generi(s):
    s.attiva()
    s.fonte.risposte[0] = deezer(album(7, "Senza genere", "Sfera X", "2026-12-14"))
    esito = esegui(s.cog.giro(ORA))
    assert s.titoli() == ["🆕 Senza genere"] and esito.fonte == "Deezer" and not esito.errore
    assert s.fonte.editorial() == [116, 132, 165, 106, 0] and not s.fonte.paesi_apple()
    assert [c.name for c in s.canale.sent[0].embed.fields] == ["🎧 Ascolta"]  # senza genere: niente campo vuoto
    assert esito.note == [
        "Deezer, novità per genere: Hip-hop / Rap 0 · Pop 0 · R&B 0 · Elettronica 0",
        "Deezer, novità di tutti i generi: 1",
    ]


def test_deezer_vuoto_usa_apple_music(s):
    s.attiva()
    s.fonte.apple["us"] = feed_apple(
        album_apple(1, "Fresco - Single", "Sfera X", "2026-12-15"),
        album_apple(2, "Vecchio", "Sfera X", "2026-10-01"),
        album_apple(3, "Rock fresco", "Band", "2026-12-15", generi=("21",)),
    )
    s.fonte.apple["it"] = feed_apple(
        album_apple(1, "Fresco - Single", "Sfera X", "2026-12-15"),  # lo stesso album in un altro paese
        album_apple(4, "Pop di ieri", "Luce", "2026-12-15", generi=("14",)),
    )
    s.fonte.apple["fr"] = ErroreFonte("risposta 503")
    esito = esegui(s.cog.giro(ORA))
    assert sorted(s.titoli()) == ["🆕 Fresco", "🆕 Pop di ieri"]
    assert esito.fonte == "Apple Music" and (esito.trovate, esito.nuove, esito.pubblicate) == (3, 2, 2)
    assert esito.riassunto().startswith("Apple Music · in elenco: 3 · nuove: 2 · pubblicate: 2")
    assert esito.problemi == ["Apple Music: ha risposto in 7 paesi su 8 (ultimo errore: risposta 503)"]
    assert "Apple Music: 5 album letti (7 paesi su 8), 3 dei generi scelti" in esito.note
    fresco = next(m for m in s.canale.sent if m.embed.title == "🆕 Fresco").embed
    assert fresco.footer.text == "Dal mondo · fonte Apple Music" and "Apri su Apple Music" in fresco.fields[0].value
    assert fresco.fields[1].value == "Hip-hop / Rap" and "Singolo" in fresco.description
    assert s.fonte.editorial() == [116, 132, 165, 106, 0] and s.fonte.paesi_apple() == list(config.USCITE_PAESI_APPLE)
    assert not any(r.endswith("/infos") for r in s.fonte.richieste)  # Apple ha trovato qualcosa: non serve sapere il paese
    assert s.db.uscita_vista(uscite.FONTE, ["id:apple:2"])  # l'album vecchio è segnato: non lo riguarda più
    esegui(s.cog.giro(ORA + 3 * 3600))  # al giro dopo non ripete niente
    assert len(s.canale.sent) == 2


def test_la_stessa_uscita_da_due_fonti_esce_una_volta(s):
    s.attiva()
    s.fonte.apple["us"] = feed_apple(album_apple(1, "Notte Fonda", "Sfera X", "2026-12-15"))
    esegui(s.cog.giro(ORA))
    s.fonte.risposte[116] = deezer(album(900, "Notte fonda!", "SFERA X", "2026-12-15"))  # Deezer "si sveglia": è la stessa uscita
    esegui(s.cog.giro(ORA + 3 * 3600))
    assert s.titoli() == ["🆕 Notte Fonda"]


def test_se_deezer_non_risponde_non_provo_altre_strade(s):
    s.attiva()
    for _, numero in config.USCITE_GENERI.values():
        s.fonte.risposte[numero] = ErroreFonte("risposta 503")
    esito = esegui(s.cog.giro(ORA))
    assert s.fonte.editorial() == [116, 132, 165, 106] and not s.fonte.paesi_apple()
    assert esito.errore.startswith("Non riesco a leggere Deezer:") and not s.canale.sent


def test_se_nemmeno_apple_risponde(s):
    s.attiva()
    for paese in config.USCITE_PAESI_APPLE:
        s.fonte.apple[paese] = ErroreFonte("nessuna connessione (ClientConnectorError)")
    esito = esegui(s.cog.giro(ORA))
    assert esito.errore.startswith("Non riesco a leggere le fonti:") and "Apple Music" in esito.errore
    assert not s.canale.sent and not any(r.endswith("/infos") for r in s.fonte.richieste)


def test_tutto_vuoto_dice_in_che_paese_vede_il_server(s):
    s.attiva()
    s.fonte.infos = {"country_iso": "SG", "country": "Singapore", "open": True, "user_token": "SEGRETO", "upload_token": "ALTRO"}
    esito = esegui(s.cog.giro(ORA))
    assert esito.note[-1] == "Deezer vede il server in: Singapore"
    scritto = esito.dettagli() + esito.riassunto() + s.db.leggi_impostazione(uscite.K_NOTE) + s.db.leggi_impostazione(uscite.K_ESITO)
    assert "SEGRETO" not in scritto and "ALTRO" not in scritto  # dai dati di Deezer prendo solo il paese
    s.fonte.infos = {"country_iso": "XX", "open": False}
    assert esegui(s.cog.giro(ORA + 3 * 3600)).note[-1] == "Deezer vede il server in: XX (lì Deezer non è attivo)"
    for strano in (["boh"], {}, ErroreFonte("risposta 500")):
        s.fonte.infos = strano
        assert not any("vede il server" in n for n in esegui(s.cog.giro(ORA + 6 * 3600)).note)


def test_imposta_spiega_perche_non_ha_pubblicato_e_stato_lo_ricorda(s, monkeypatch):
    monkeypatch.setattr(time, "time", lambda: ORA)
    s.fonte.infos = {"country": "Singapore", "open": True}
    i = s.inter()
    esegui(s.cog.imposta.callback(s.cog, i, None, 3, 6))
    testo = i.ultimo_testo()
    assert "Primo controllo: ⚠️ Deezer e Apple Music hanno risposto" in testo
    assert "• Deezer, novità per genere:" in testo and "• Apple Music: 0 album letti (8 paesi su 8), 0 dei generi scelti" in testo
    assert "• Deezer vede il server in: Singapore" in testo and "/uscite-gestione stato" in testo
    i = s.inter()
    esegui(s.cog.stato.callback(s.cog, i))
    assert "• Deezer vede il server in: Singapore" in i.ultimo_testo()
    i = s.inter()
    esegui(s.cog.controlla_ora.callback(s.cog, i))
    assert "• Apple Music:" in i.ultimo_testo()


def test_se_ha_pubblicato_non_servono_le_note_nella_risposta(s, monkeypatch):
    monkeypatch.setattr(time, "time", lambda: ORA)
    s.fonte.risposte[116] = deezer(album(1))
    i = s.inter()
    esegui(s.cog.imposta.callback(s.cog, i, None, 3, 6))
    assert "pubblicate: 1" in i.ultimo_testo() and "•" not in i.ultimo_testo()
    s.fonte.risposte[116] = deezer(album(2, "Altra"))
    i = s.inter()
    esegui(s.cog.controlla_ora.callback(s.cog, i))
    assert "pubblicate: 1" in i.ultimo_testo() and "•" not in i.ultimo_testo() and not i.ultimo_testo().endswith("\n")
    i = s.inter()
    esegui(s.cog.controlla_ora.callback(s.cog, i))  # stavolta niente di nuovo: spiega cosa ha trovato
    assert "pubblicate: 0" in i.ultimo_testo() and "• Deezer, novità per genere: Hip-hop / Rap 1" in i.ultimo_testo()
    i = s.inter()
    esegui(s.cog.stato.callback(s.cog, i))
    assert "• Deezer, novità per genere: Hip-hop / Rap 1" in i.ultimo_testo()  # lo stato le mostra sempre


def test_gli_errori_lunghi_entrano_sempre_nei_messaggi_e_nei_campi(s, monkeypatch):
    monkeypatch.setattr(time, "time", lambda: ORA)
    for _, numero in config.USCITE_GENERI.values():
        s.fonte.risposte[numero] = ErroreFonte("guasto " * 200)
    i = s.inter()
    esegui(s.cog.imposta.callback(s.cog, i, None, 3, 6))
    assert len(i.ultimo_testo()) <= 2000
    assert len(s.db.leggi_impostazione(uscite.K_ESITO)) <= 600
    assert len(GestioneCog(s.bot).riga_uscite()) <= 1024
    i = s.inter()
    esegui(s.cog.stato.callback(s.cog, i))
    assert len(i.ultimo_testo()) <= 2000
    i = s.inter()
    esegui(s.cog.controlla_ora.callback(s.cog, i))
    assert len(i.ultimo_testo()) <= 2000


def test_esito_con_fonte_e_note():
    esito = Esito(trovate=3, nuove=2, pubblicate=1, fonte="Apple Music", note=["uno", "due"])
    assert esito.riassunto() == "Apple Music · in elenco: 3 · nuove: 2 · pubblicate: 1"
    assert esito.dettagli() == "• uno\n• due" and Esito().dettagli() == ""


# ----------------------------------------------------------------------------
# Con un vero server HTTP (finto, in locale): rete, errori e tempi
# ----------------------------------------------------------------------------


async def con_server(rotte, prova):
    app = web.Application()
    for percorso, gestore in rotte.items():
        app.router.add_get(percorso, gestore)
    runner = web.AppRunner(app)
    await runner.setup()
    sito = web.TCPSite(runner, "127.0.0.1", 0)
    await sito.start()
    porta = sito._server.sockets[0].getsockname()[1]
    try:
        return await prova(f"http://127.0.0.1:{porta}")
    finally:
        await runner.cleanup()


def test_scarica_json_con_un_server_vero():
    viste = {}

    async def bene(richiesta):
        viste["agente"] = richiesta.headers.get("User-Agent")
        viste["query"] = dict(richiesta.query)
        return web.json_response({"data": [1, 2]})

    async def senza_tipo(richiesta):
        return web.Response(text='{"data": []}', content_type="text/plain")  # Deezer a volte non dichiara il tipo

    async def guasto(richiesta):
        return web.Response(status=500)

    async def vietato(richiesta):
        return web.Response(status=403, text="no")

    async def rotto(richiesta):
        return web.Response(text="<html>non è json</html>", content_type="text/html")

    async def lento(richiesta):
        await asyncio.sleep(2)
        return web.json_response({})

    async def prova(base):
        assert await uscite.scarica_json(f"{base}/bene?limit=50") == {"data": [1, 2]}
        assert viste["agente"].startswith("Studio808Bot/") and viste["query"] == {"limit": "50"}
        assert await uscite.scarica_json(f"{base}/senza-tipo") == {"data": []}
        for percorso, messaggio in (("guasto", "risposta 500"), ("vietato", "risposta 403"), ("rotto", "risposta non valida")):
            with pytest.raises(ErroreFonte, match=messaggio):
                await uscite.scarica_json(f"{base}/{percorso}")
        with pytest.raises(ErroreFonte, match="tempo scaduto"):
            await uscite.scarica_json(f"{base}/lento", timeout=0.2)
        with pytest.raises(ErroreFonte, match="risposta 404"):
            await uscite.scarica_json(f"{base}/non-esiste")

    esegui(
        con_server(
            {"/bene": bene, "/senza-tipo": senza_tipo, "/guasto": guasto, "/vietato": vietato, "/rotto": rotto, "/lento": lento},
            prova,
        )
    )


def test_scarica_json_senza_rete():
    with socket.socket() as sock:  # una porta libera, su cui non ascolta nessuno
        sock.bind(("127.0.0.1", 0))
        porta = sock.getsockname()[1]
    with pytest.raises(ErroreFonte, match="nessuna connessione"):
        esegui(uscite.scarica_json(f"http://127.0.0.1:{porta}/x", timeout=2))
    with pytest.raises(ErroreFonte, match="nessuna connessione"):
        esegui(uscite.scarica_json("http://nome-che-non-esiste.invalid/x", timeout=2))


def test_tutto_il_percorso_con_un_finto_deezer(s, monkeypatch):
    """Il bot vero (senza la finta fonte) parla con un server locale fatto come Deezer."""
    richieste = []

    def risposta(numero):
        async def gestore(richiesta):
            richieste.append(richiesta.path_qs)
            if numero == 132:
                return web.json_response({"error": {"type": "Exception", "message": "Quota limit exceeded", "code": 4}})
            if numero == 165:
                return web.Response(status=503)
            return web.json_response(deezer(album(numero * 10 + 1, f"Disco {numero}", "Sfera X", "2026-12-15"),
                                            album(numero * 10 + 2, f"Vecchio {numero}", "Sfera X", "2026-01-01")))

        return gestore

    async def prova(base):
        monkeypatch.setattr(config, "DEEZER_API", base)
        s.cog.scarica = uscite.scarica_json
        s.attiva()
        return await s.cog.giro(ORA, massimo=10)

    rotte = {f"/editorial/{numero}/releases": risposta(numero) for _, numero in config.USCITE_GENERI.values()}
    esito = esegui(con_server(rotte, prova))
    assert sorted(s.titoli()) == ["🆕 Disco 106", "🆕 Disco 116"]
    assert (esito.trovate, esito.nuove, esito.pubblicate) == (4, 2, 2)
    assert esito.problemi == ["Pop: Deezer dice: Quota limit exceeded", "R&B: risposta 503"]
    assert sorted(richieste) == sorted(f"/editorial/{n}/releases?limit=50" for _, n in config.USCITE_GENERI.values())


def test_tutto_il_percorso_con_un_finto_apple_music(s, monkeypatch):
    """Deezer risponde vuoto: il bot vero (senza la finta fonte) passa ad Apple Music, anche questo finto, in locale."""
    richieste = []

    async def vuoto(richiesta):
        richieste.append(richiesta.path_qs)
        return web.json_response(deezer())

    async def classifica(richiesta):
        richieste.append(richiesta.path_qs)
        return web.json_response(feed_apple(album_apple(500, "Disco del mondo - EP", "Sfera X", "2026-12-14")))

    async def prova(base):
        monkeypatch.setattr(config, "DEEZER_API", base)
        monkeypatch.setattr(config, "APPLE_FEED", base + "/api/v2/{paese}/music/most-played/50/albums.json")
        monkeypatch.setattr(config, "USCITE_PAESI_APPLE", ("us", "it"))
        s.cog.scarica = uscite.scarica_json
        s.attiva()
        return await s.cog.giro(ORA)

    rotte = {f"/editorial/{n}/releases": vuoto for n in [0] + [n for _, n in config.USCITE_GENERI.values()]}
    rotte.update({f"/api/v2/{paese}/music/most-played/50/albums.json": classifica for paese in ("us", "it")})
    esito = esegui(con_server(rotte, prova))
    assert s.titoli() == ["🆕 Disco del mondo"] and esito.fonte == "Apple Music" and esito.pubblicate == 1
    assert "/api/v2/it/music/most-played/50/albums.json" in richieste and not any(r.startswith("/infos") for r in richieste)
    assert s.canale.sent[0].embed.url == "https://music.apple.com/us/album/titolo/500"


# ----------------------------------------------------------------------------
# Un mese intero, a passi di 5 minuti come fa il bot vero
# ----------------------------------------------------------------------------


def test_simulazione_di_un_mese(s):
    """Ogni venerdì escono molti dischi: il canale deve restare leggibile, senza ripetizioni e senza notti."""
    inizio = utc(2026, 12, 1, 0, 0)
    fine = utc(2027, 1, 1, 0, 0)
    uscite_mondo = {}  # numero -> (data di uscita, genere)
    prossimo = [1000]

    def aggiungi(giorno, quante):
        for k in range(quante):
            prossimo[0] += 1
            uscite_mondo[prossimo[0]] = (giorno, list(config.USCITE_GENERI.values())[k % 4][1])

    # i venerdì (4, 11, 18, 25 dicembre) escono 30 dischi; gli altri giorni 1 o 2
    giorno = date(2026, 12, 1)
    for _ in range(31):
        aggiungi(giorno, 30 if giorno.weekday() == 4 else 1 + giorno.day % 2)
        giorno = date.fromordinal(giorno.toordinal() + 1)

    class Orologio:
        adesso = inizio

    def oggi_romano():
        from studio808 import calcoli

        return calcoli.ora_roma(Orologio.adesso).date()

    async def finta_fonte(url):
        if "/editorial/" not in url:
            return feed_apple()  # Apple Music e /infos: qui non servono
        numero_genere = int(url.split("/editorial/")[1].split("/")[0])
        oggi = oggi_romano()
        elenco = []
        for numero, (quando, genere) in uscite_mondo.items():
            anticipo = (quando - oggi).days
            # Deezer mostra i dischi delle ultime tre settimane e, a volte, quelli dei due giorni dopo
            if genere == numero_genere and -21 <= anticipo <= 2:
                elenco.append(album(numero, f"Disco {numero}", "Artista", quando.isoformat()))
        return deezer(*elenco)

    s.cog.scarica = finta_fonte
    s.attiva()
    pubblicati = []  # (momento, numero, data di uscita)
    originale = s.canale.send

    async def invia(*args, **kwargs):
        messaggio = await originale(*args, **kwargs)
        numero = int(kwargs["embed"].title.split()[-1])
        pubblicati.append((Orologio.adesso, numero, uscite_mondo[numero][0]))
        return messaggio

    s.canale.send = invia
    from studio808 import calcoli

    while Orologio.adesso < fine:
        esegui(s.cog.controlla(Orologio.adesso))
        Orologio.adesso += 300

    giorni = {}
    for momento, numero, uscita in pubblicati:
        locale = calcoli.ora_roma(momento)
        giorni[locale.date()] = giorni.get(locale.date(), 0) + 1
        assert 8 <= locale.hour < 23, locale  # mai di notte
        assert 0 <= (locale.date() - uscita).days <= config.USCITE_ETA_MASSIMA_GIORNI, (locale, uscita)  # mai future né vecchie
    assert max(giorni.values()) <= 6  # mai più del tetto giornaliero
    numeri = [n for _, n, _ in pubblicati]
    assert len(numeri) == len(set(numeri))  # nessuna ripetizione
    assert len(numeri) >= 100  # ma il canale è vivo: quasi 6 al giorno per tutto il mese
    assert len(giorni) >= 28
    # i dischi del venerdì 11 dicembre escono nei giorni dopo, i più recenti prima di quelli dei giorni precedenti
    dell_11 = [m for m, n, u in pubblicati if u == date(2026, 12, 11)]
    assert dell_11 and calcoli.ora_roma(min(dell_11)).date() >= date(2026, 12, 11)


def test_un_archivio_vecchio_riceve_la_tabella_nuova(tmp_path):
    import sqlite3

    percorso = tmp_path / "vecchio.db"
    vecchio = sqlite3.connect(percorso)
    vecchio.executescript(
        "CREATE TABLE impostazioni (chiave TEXT PRIMARY KEY, valore TEXT NOT NULL);"
        "INSERT INTO impostazioni VALUES ('domanda_attiva', '1');"
    )
    vecchio.commit()
    vecchio.close()
    db = Database(percorso)  # come succede al riavvio del bot dopo l'aggiornamento
    assert db.leggi_impostazione("domanda_attiva") == "1"  # i dati di prima ci sono ancora
    db.segna_uscita("deezer", ["id:1"], "T", "A", True)
    assert db.uscita_vista("deezer", ["id:1"])
    db.close()
