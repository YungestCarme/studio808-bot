"""Prova il beat della settimana: quando parte, chi vince, cosa scrive e i comandi dello staff."""

import asyncio
import time
from datetime import datetime, timezone

import discord
import pytest

from studio808 import config
from studio808.cogs import beat_settimana as bs
from studio808.cogs.beat_settimana import BeatSettimanaCog, Candidato
from studio808.db import Database

from fakes import FakeBot, FakeChannel, FakeGuild, FakeInteraction, FakeMessage, FakeUser


def esegui(coro):
    return asyncio.run(coro)


def utc(*args):
    return datetime(*args, tzinfo=timezone.utc).timestamp()


# domenica 20 dicembre 2026, 19:00 in Italia (18:00 UTC)
DOMENICA = utc(2026, 12, 20, 18, 0)
GIORNO = 86400


class Scenario:
    def __init__(self):
        self.db = Database(":memory:")
        self.bot_user = FakeUser(999, "bot", bot=True)
        self.canale = FakeChannel("🥁beat-showcase", bot_user=self.bot_user)
        self.guild = FakeGuild([self.canale], me=self.bot_user)
        self.bot = FakeBot(self.db, [self.canale], guilds=[self.guild])
        self.cog = BeatSettimanaCog(self.bot)
        self.staff = FakeUser(1, "mod", staff=True)
        self.utente = FakeUser(10, "Carmen")
        self.autori = {n: FakeUser(100 + n, f"producer{n}") for n in range(1, 6)}
        self.fan = [FakeUser(200 + n, f"fan{n}") for n in range(1, 8)]
        self.adesso = DOMENICA

    def inter(self, utente=None):
        return FakeInteraction(utente or self.staff, self.guild, self.canale, self.bot)

    def beat(self, autore, voti=(), giorni_fa=1.0, emoji="🔥", adesso=None):
        """Un beat postato nel canale (il bot non legge il contenuto: contano autore, data e reazioni)."""
        m = FakeMessage(self.canale, content="beat")
        m.author = autore
        m.created_at = datetime.fromtimestamp((adesso or self.adesso) - giorni_fa * GIORNO, tz=timezone.utc)
        self.canale.messages[m.id] = m
        if voti:
            m.metti_voti(emoji, voti)
        return m


@pytest.fixture
def s():
    sc = Scenario()
    yield sc
    sc.db.close()


# ----------------------------------------------------------- quando parte


def test_domenica_sera_e_il_momento_giusto():
    assert datetime(2026, 12, 20).weekday() == 6  # il 20 dicembre 2026 è domenica
    assert bs.momento_giusto(utc(2026, 12, 20, 17, 59))[0] is False  # 18:59 italiane
    assert bs.momento_giusto(utc(2026, 12, 20, 18, 0)) == (True, "2026-12-20")  # 19:00
    assert bs.momento_giusto(utc(2026, 12, 20, 22, 59))[0] is True  # 23:59: dopo un riavvio parte comunque
    assert bs.momento_giusto(utc(2026, 12, 20, 23, 0)) == (False, "2026-12-21")  # mezzanotte: è lunedì


def test_negli_altri_giorni_non_parte():
    assert bs.momento_giusto(utc(2026, 12, 19, 18, 0))[0] is False  # sabato
    assert bs.momento_giusto(utc(2026, 12, 21, 18, 0))[0] is False  # lunedì
    assert bs.momento_giusto(utc(2026, 12, 18, 18, 0))[0] is False  # venerdì


def test_con_l_ora_legale():
    assert datetime(2026, 7, 5).weekday() == 6
    assert bs.momento_giusto(utc(2026, 7, 5, 16, 59))[0] is False  # 18:59 italiane
    assert bs.momento_giusto(utc(2026, 7, 5, 17, 0))[0] is True  # 19:00


# ------------------------------------------------------------- chi vince


def cand(voti, creato=0.0, autore=1):
    return Candidato(None, autore, voti, creato)


def test_vince_chi_ha_piu_voti():
    a, b, c = cand(3, 10), cand(5, 20), cand(4, 30)
    assert bs.scegli_vincitore([a, b, c]) is b


def test_a_parita_vince_il_primo_postato():
    a, b = cand(4, 50), cand(4, 10)
    assert bs.scegli_vincitore([a, b]) is b


def test_servono_almeno_due_voti():
    assert bs.scegli_vincitore([]) is None
    assert bs.scegli_vincitore([cand(1), cand(0)]) is None
    assert bs.scegli_vincitore([cand(1), cand(2)]).voti == 2
    assert bs.scegli_vincitore([cand(1)], minimo=1).voti == 1


def test_quali_reazioni_contano():
    for emoji in ("🔥", "❤️", "❤", "💯"):
        assert bs.e_voto(emoji), emoji
    for emoji in ("👎", "😴", "<:altro:123456>"):
        assert not bs.e_voto(emoji), emoji


def test_testo_dei_voti():
    assert bs.testo_voti(1) == "1 voto" and bs.testo_voti(5) == "5 voti"


def test_il_conteggio_non_si_fa_ingannare(s):
    autore = s.autori[1]
    m = s.beat(autore)
    m.metti_voti("🔥", [s.fan[0], s.fan[1], s.fan[2], autore, s.bot_user])  # l'autore e i bot non contano
    m.metti_voti("❤️", [s.fan[0]])  # la stessa persona con due reazioni conta una volta
    m.metti_voti("👎", [s.fan[3], s.fan[4]])  # le altre reazioni non sono voti
    candidati = esegui(s.cog.raccogli_candidati(s.canale, s.adesso))
    assert len(candidati) == 1 and candidati[0].voti == 3 and candidati[0].autore_id == autore.id


def test_il_voto_dell_autore_non_basta(s):
    solo_autore = s.beat(s.autori[1])
    solo_autore.metti_voti("🔥", [s.autori[1], s.fan[0]])  # 1 voto vero
    due_veri = s.beat(s.autori[2])
    due_veri.metti_voti("🔥", [s.autori[2], s.fan[0], s.fan[1]])  # 2 voti veri
    esito = esegui(s.cog.pubblica(s.guild, s.adesso))
    assert esito.riuscito and len(due_veri.risposte) == 1 and not solo_autore.risposte


def test_ignora_vecchi_bot_e_messaggi_senza_voti(s):
    s.beat(s.autori[1], s.fan[:5], giorni_fa=8)  # troppo vecchio
    s.beat(s.bot_user, s.fan[:5])  # scritto da un bot
    s.beat(s.autori[2])  # nessuna reazione
    s.beat(s.autori[3], s.fan[:1])  # un solo voto
    risposta = s.beat(s.autori[4], s.fan[:2], giorni_fa=6.5)  # ancora dentro i 7 giorni
    esito = esegui(s.cog.pubblica(s.guild, s.adesso))
    assert esito.riuscito and len(risposta.risposte) == 1
    assert sum(len(m.risposte) for m in s.canale.messages.values()) == 1


def test_non_guarda_i_messaggi_di_sistema(s):
    m = s.beat(s.autori[1], s.fan[:4])
    m.type = discord.MessageType.pins_add
    esito = esegui(s.cog.pubblica(s.guild, s.adesso))
    assert not esito.riuscito and "Nessun beat" in esito.testo


# ------------------------------------------------------ cosa pubblica


def test_risponde_al_beat_vincitore(s):
    a = s.beat(s.autori[1], s.fan[:3])
    b = s.beat(s.autori[2], s.fan[:2])
    c = s.beat(s.autori[3], s.fan[:1])
    esito = esegui(s.cog.pubblica(s.guild, s.adesso))
    assert esito.riuscito and len(a.risposte) == 1 and not b.risposte and not c.risposte
    risposta = a.risposte[0]
    assert esito.link == risposta.jump_url
    e = risposta.embed
    assert e.title == "🏆 Beat della settimana" and e.color.value == config.COLORE_ORO
    assert f"<@{s.autori[1].id}>" in e.description and "**3 voti**" in e.description and a.jump_url in e.description
    assert s.canale.mention in e.fields[0].value and "Beat della settimana" in e.footer.text
    assert len(e) < 6000
    # avvisa solo l'autore: mai @everyone, ruoli o altre persone
    assert risposta.mention_author is True
    m = risposta.allowed_mentions
    assert m.everyone is False and m.roles is False and m.users is False and m.replied_user is True
    assert "@everyone" not in e.description and "@here" not in e.description
    assert s.db.leggi_lista(bs.K_EVIDENZIATI) == [a.id]


def test_lo_stesso_beat_non_vince_due_volte(s):
    a = s.beat(s.autori[1], s.fan[:3])
    b = s.beat(s.autori[2], s.fan[:2])
    s.beat(s.autori[3], s.fan[:1])
    assert esegui(s.cog.pubblica(s.guild, s.adesso)).riuscito and len(a.risposte) == 1
    assert esegui(s.cog.pubblica(s.guild, s.adesso)).riuscito and len(b.risposte) == 1 and len(a.risposte) == 1
    esito = esegui(s.cog.pubblica(s.guild, s.adesso))  # resta solo chi ha 1 voto
    assert not esito.riuscito and "Nessun beat con almeno 2 voti" in esito.testo


def test_pari_merito_vince_il_primo_postato(s):
    tardi = s.beat(s.autori[1], s.fan[:3], giorni_fa=1)
    presto = s.beat(s.autori[2], s.fan[:3], giorni_fa=4)
    esegui(s.cog.pubblica(s.guild, s.adesso))
    assert len(presto.risposte) == 1 and not tardi.risposte


def test_se_il_beat_non_si_puo_citare_scrive_nel_canale(s):
    a = s.beat(s.autori[1], s.fan[:3])
    a.blocca_risposta = True  # per esempio il messaggio è stato cancellato nel frattempo
    esito = esegui(s.cog.pubblica(s.guild, s.adesso))
    assert esito.riuscito and not a.risposte
    nuovo = s.canale.sent[-1]
    assert nuovo.content == f"<@{s.autori[1].id}>" and nuovo.embed.title == "🏆 Beat della settimana"
    m = nuovo.allowed_mentions
    assert m.everyone is False and m.roles is False and [u.id for u in m.users] == [s.autori[1].id]


def test_se_discord_rifiuta_tutto_non_si_blocca(s):
    a = s.beat(s.autori[1], s.fan[:3])
    a.blocca_risposta = True
    s.canale.blocca_invio = True
    esito = esegui(s.cog.pubblica(s.guild, s.adesso))
    assert not esito.riuscito and "rifiutato" in esito.testo
    assert s.db.leggi_lista(bs.K_EVIDENZIATI) == []  # non lo segno come già premiato: potrà riprovare


def test_canale_mancante_o_senza_permessi(s):
    senza_canale = FakeGuild([FakeChannel("chat-generale", bot_user=s.bot_user)], me=s.bot_user)
    esito = esegui(s.cog.pubblica(senza_canale, s.adesso))
    assert not esito.riuscito and "Non trovo un canale" in esito.testo
    s.canale.permessi = discord.Permissions(view_channel=True)
    esito = esegui(s.cog.pubblica(s.guild, s.adesso))
    assert not esito.riuscito and "non ha tutti i permessi" in esito.testo and "Leggi la cronologia" in esito.testo


def test_embed_con_un_solo_voto_al_singolare():
    e = bs.costruisci_evidenza(5, 1, "https://discord.com/channels/1/2/3", "<#2>")
    assert "**1 voto**" in e.description and "<@5>" in e.description


# ------------------------------------------------------ la domenica sera


def test_pubblica_una_volta_a_domenica(s):
    s.beat(s.autori[1], s.fan[:3])
    esegui(s.cog.controlla(DOMENICA - 3600))  # le 18:00: troppo presto
    assert not s.canale.sent
    esegui(s.cog.controlla(DOMENICA))  # le 19:00
    assert len(s.canale.sent) == 1
    assert s.db.leggi_impostazione(f"{bs.K_ULTIMO}:{s.guild.id}") == "2026-12-20"
    assert s.db.leggi_impostazione(bs.K_ESITO).startswith("2026-12-20: 🏆")
    esegui(s.cog.controlla(DOMENICA + 60))  # un minuto dopo: già fatto
    esegui(s.cog.controlla(DOMENICA + 3 * 3600))
    assert len(s.canale.sent) == 1
    # la domenica dopo, con un beat nuovo
    prossima = DOMENICA + 7 * GIORNO
    s.beat(s.autori[2], s.fan[:2], giorni_fa=2, adesso=prossima)
    esegui(s.cog.controlla(prossima))
    assert len(s.canale.sent) == 2 and s.db.leggi_impostazione(f"{bs.K_ULTIMO}:{s.guild.id}") == "2026-12-27"


def test_negli_altri_giorni_non_fa_niente(s):
    s.beat(s.autori[1], s.fan[:3])
    for giorno in range(1, 7):
        esegui(s.cog.controlla(DOMENICA + giorno * GIORNO))
    assert not s.canale.sent


def test_spento_non_pubblica_e_di_base_e_acceso(s):
    s.beat(s.autori[1], s.fan[:3])
    assert s.cog.accesa()  # senza impostazioni è acceso
    s.db.scrivi_impostazione(bs.K_ATTIVA, 0)
    assert not s.cog.accesa()
    esegui(s.cog.controlla(DOMENICA))
    assert not s.canale.sent


def test_senza_beat_votati_la_settimana_salta(s):
    s.beat(s.autori[1], s.fan[:1])
    esegui(s.cog.controlla(DOMENICA))
    assert not s.canale.sent
    assert "Nessun beat con almeno 2 voti" in s.db.leggi_impostazione(bs.K_ESITO)


def test_se_va_storto_non_riprova_ogni_minuto(s):
    s.beat(s.autori[1], s.fan[:3])
    s.canale.permessi = discord.Permissions(view_channel=True)
    esegui(s.cog.controlla(DOMENICA))
    s.canale.permessi = discord.Permissions.all()
    esegui(s.cog.controlla(DOMENICA + 60))
    assert not s.canale.sent  # riprova domenica prossima
    prossima = DOMENICA + 7 * GIORNO
    s.beat(s.autori[2], s.fan[:2], giorni_fa=1, adesso=prossima)
    esegui(s.cog.controlla(prossima))
    assert len(s.canale.sent) == 1


def test_server_senza_canale_non_da_errori(s):
    s.bot.guilds.append(FakeGuild([FakeChannel("chat-generale", bot_user=s.bot_user)], id=2, me=s.bot_user))
    s.beat(s.autori[1], s.fan[:3])
    esegui(s.cog.controlla(DOMENICA))  # il secondo server non ha il canale: il primo funziona lo stesso
    assert len(s.canale.sent) == 1


# ---------------------------------------------------------- comandi staff


def test_stato_accendi_spegni(s):
    i = s.inter()
    esegui(s.cog.stato.callback(s.cog, i))
    t = i.ultimo_testo()
    assert "🟢 Accesa" in t and "domenica" in t and "19:00" in t and s.canale.mention in t
    assert "almeno 2 voti" in t and "Ultima volta: ancora nessuna" in t
    i = s.inter()
    esegui(s.cog.spegni.callback(s.cog, i))
    assert s.db.leggi_impostazione(bs.K_ATTIVA) == "0" and "spento" in i.ultimo_testo()
    i = s.inter()
    esegui(s.cog.stato.callback(s.cog, i))
    assert "⚪ Spenta" in i.ultimo_testo()
    i = s.inter()
    esegui(s.cog.accendi.callback(s.cog, i))
    assert s.cog.accesa() and "acceso" in i.ultimo_testo() and "domenica" in i.ultimo_testo()


def test_stato_senza_canale(s):
    guild = FakeGuild([FakeChannel("chat-generale", bot_user=s.bot_user)], me=s.bot_user)
    i = FakeInteraction(s.staff, guild, None, s.bot)
    esegui(s.cog.stato.callback(s.cog, i))
    assert "⚠️ nessun canale con «beat-showcase»" in i.ultimo_testo()


def test_pubblica_ora(s, monkeypatch):
    s.adesso = time.time()
    a = s.beat(s.autori[1], s.fan[:3], giorni_fa=2)
    i = s.inter()
    esegui(s.cog.pubblica_ora.callback(s.cog, i))
    assert len(a.risposte) == 1 and a.risposte[0].jump_url in i.ultimo_testo() and "resta com'era" in i.ultimo_testo()
    assert s.db.leggi_impostazione(f"{bs.K_ULTIMO}:{s.guild.id}") is None  # l'appuntamento della domenica resta
    i = s.inter()
    esegui(s.cog.pubblica_ora.callback(s.cog, i))  # lo stesso beat non vince due volte
    assert "Nessun beat con almeno 2 voti" in i.ultimo_testo() and len(a.risposte) == 1


def test_i_comandi_sono_solo_per_lo_staff(s):
    s.adesso = time.time()
    s.beat(s.autori[1], s.fan[:3])
    for comando in (s.cog.stato, s.cog.accendi, s.cog.spegni, s.cog.pubblica_ora):
        i = s.inter(s.utente)
        esegui(comando.callback(s.cog, i))
        assert "solo per lo staff" in i.ultimo_testo()
    assert not s.canale.sent and s.db.leggi_impostazione(bs.K_ATTIVA) is None
