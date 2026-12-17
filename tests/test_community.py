"""Prova /feedback (con i voti), /profilo e /eventi con finti oggetti Discord."""

import asyncio
from datetime import datetime, timedelta, timezone

import discord
import pytest
from discord import app_commands

from studio808 import config
from studio808.cogs import community
from studio808.cogs.community import CommunityCog, FeedbackView, ProfiloModal
from studio808.db import Database

from fakes import FakeAttachment, FakeBot, FakeChannel, FakeEvent, FakeGuild, FakeInteraction, FakeUser


def esegui(coro):
    return asyncio.run(coro)


def compila(modal, **valori):
    for nome, valore in valori.items():
        getattr(modal, nome).component._value = valore


def tipo(valore):
    """La scelta del tipo come la manda Discord."""
    return app_commands.Choice(name=config.TIPI_FEEDBACK[valore][0], value=valore)


class Scenario:
    def __init__(self, con_canale_feedback=True):
        self.db = Database(":memory:")
        self.bot_user = FakeUser(999, "bot", bot=True)
        # come nel server vero: un canale feedback per ogni tipo
        self.feedback = FakeChannel("📝feedback-beat", bot_user=self.bot_user)
        self.feedback_producer = FakeChannel("feedback-producer", bot_user=self.bot_user)
        self.feedback_voce = FakeChannel("📝feedback-voce", bot_user=self.bot_user)
        self.chat = FakeChannel("chat-generale", bot_user=self.bot_user)
        canali = [self.chat] + ([self.feedback_voce, self.feedback_producer, self.feedback] if con_canale_feedback else [])
        self.guild = FakeGuild(canali, me=self.bot_user)
        self.bot = FakeBot(self.db, canali)
        self.cog = CommunityCog(self.bot)
        self.utente = FakeUser(10, "Carmen")
        self.altro = FakeUser(11, "Luca")
        self.staff = FakeUser(1, "mod", staff=True)

    def inter(self, utente=None, canale=None, messaggio=None):
        return FakeInteraction(utente or self.utente, self.guild, canale or self.chat, self.bot, messaggio)

    def posta(self, titolo="Il mio beat", link="https://soundcloud.com/carmen/beat", file=None, domanda=None, utente=None, genere="beat"):
        i = self.inter(utente)
        esegui(self.cog.feedback.callback(self.cog, i, tipo(genere), titolo, link, file, domanda))
        return i


@pytest.fixture
def s():
    sc = Scenario()
    yield sc
    sc.db.close()


# ------------------------------------------------------------- /feedback


def test_feedback_completo(s):
    i = s.posta(domanda="Com'è il mix dell'808?")
    assert len(s.feedback.sent) == 1 and not s.chat.sent
    m = s.feedback.sent[0]
    assert m.embed.title == "🎧 Il mio beat" and m.embed.url == "https://soundcloud.com/carmen/beat"
    assert {f.name for f in m.embed.fields} == {"❓ Cosa vorrei sapere", "🔗 Ascolta"}
    assert isinstance(m.view, FeedbackView) and m.threads == ["💬 Il mio beat"]
    assert s.db.feedback(m.id)["autore_id"] == 10
    assert m.jump_url in i.ultimo_testo()
    assert s.db.secondi_di_attesa(10, "feedback", config.LIMITI["feedback"]) > 0


def test_feedback_senza_canale_dedicato_usa_quello_corrente():
    sc = Scenario(con_canale_feedback=False)
    sc.posta()
    assert len(sc.chat.sent) == 1 and sc.chat.sent[0].embed.title == "🎧 Il mio beat"
    sc.db.close()


def test_feedback_va_nel_canale_del_tipo_scelto(s):
    s.posta(genere="beat")
    s.posta(genere="producer", utente=s.staff)  # lo staff non aspetta tra un post e l'altro
    s.posta(genere="voce", utente=s.staff)
    assert [len(c.sent) for c in (s.feedback, s.feedback_producer, s.feedback_voce, s.chat)] == [1, 1, 1, 0]
    prime_righe = [c.sent[0].embed.description.split("\n")[0] for c in (s.feedback, s.feedback_producer, s.feedback_voce)]
    assert prime_righe == ["**🥁 Beat**", "**🎛️ Produzione e mix**", "**🎤 Voce e testi**"]


def scenario_con(*nomi):
    """Un server con solo questi canali (oltre alla chat)."""
    sc = Scenario(con_canale_feedback=False)
    canali = [FakeChannel(n, bot_user=sc.bot_user) for n in nomi]
    sc.guild = FakeGuild([sc.chat] + canali, me=sc.bot_user)
    sc.bot = FakeBot(sc.db, [sc.chat] + canali)
    sc.cog = CommunityCog(sc.bot)
    return sc, canali


def test_feedback_con_un_solo_canale_generico_vanno_tutti_li():
    sc, (generico,) = scenario_con("💬feedback")
    for genere in ("beat", "producer", "voce"):
        sc.posta(genere=genere, utente=sc.staff)
    assert len(generico.sent) == 3 and not sc.chat.sent
    sc.db.close()


def test_feedback_non_finisce_nel_canale_di_un_altro_tipo():
    sc, (solo_beat,) = scenario_con("feedback-beat")
    sc.posta(genere="voce")  # non esiste feedback-voce: si usa il canale dove si scrive il comando
    assert not solo_beat.sent and len(sc.chat.sent) == 1
    sc.posta(genere="beat", utente=sc.staff)
    assert len(solo_beat.sent) == 1
    sc.db.close()


def test_feedback_con_nomi_alternativi():
    sc, (a, b, c) = scenario_con("feedback-beatmaker", "feedback-produzione", "feedback-cantanti")
    for genere in ("beat", "producer", "voce"):
        sc.posta(genere=genere, utente=sc.staff)
    assert [len(x.sent) for x in (a, b, c)] == [1, 1, 1]
    sc.db.close()


def test_feedback_con_file_audio(s):
    f = FakeAttachment("beat.mp3", "audio/mpeg", 5000)
    s.posta(link=None, file=f)
    assert s.feedback.sent[0].file == "FILE:beat.mp3"
    assert "🔗 Ascolta" not in {x.name for x in s.feedback.sent[0].embed.fields}


@pytest.mark.parametrize("link,file,atteso", [
    (None, None, "almeno un link"),
    ("http://sito.it/beat", None, "https://"),
    ("non un link", None, "https://"),
    (None, FakeAttachment("foto.png", "image/png"), "audio"),
    (None, FakeAttachment("beat.wav", "audio/wav", 50 * 1024 * 1024), "troppo grande"),
    ("https://discord.gg/abc123", None, "invito"),
])
def test_feedback_rifiutato(s, link, file, atteso):
    i = s.posta(link=link, file=file)
    assert atteso in i.ultimo_testo() and not s.feedback.sent
    assert s.db.secondi_di_attesa(10, "feedback", config.LIMITI["feedback"]) == 0


def test_feedback_invito_nel_titolo_o_nella_domanda(s):
    assert "invito" in s.posta(titolo="entra su discord.gg/abc").ultimo_testo()
    assert "invito" in s.posta(domanda="vieni su discord.com/invite/xyz").ultimo_testo()
    assert not s.feedback.sent


def test_feedback_attesa_tra_un_post_e_l_altro(s):
    s.posta()
    i = s.posta(titolo="Un altro")
    assert "potrai rifarlo" in i.ultimo_testo() and len(s.feedback.sent) == 1
    s.posta(utente=s.staff, titolo="Staff")  # lo staff non aspetta
    s.posta(utente=s.staff, titolo="Staff 2")
    assert len(s.feedback.sent) == 3
    s.posta(utente=s.altro, titolo="Altro utente")  # un'altra persona sì
    assert len(s.feedback.sent) == 4


def test_feedback_se_discord_rifiuta_non_salva_niente(s):
    s.feedback.blocca_invio = True
    i = s.posta()
    assert "rifiutato" in i.ultimo_testo()
    assert s.db.secondi_di_attesa(10, "feedback", config.LIMITI["feedback"]) == 0


def test_feedback_senza_permessi_nel_canale(s):
    s.feedback.permessi = discord.Permissions(view_channel=True)
    i = s.posta()
    assert "Non posso scrivere" in i.ultimo_testo() and not s.feedback.sent


def test_feedback_thread_non_riuscito_non_blocca(s):
    s.feedback.blocca_thread = True
    i = s.posta()
    assert len(s.feedback.sent) == 1 and "Fatto" in i.ultimo_testo()


def test_il_testo_dell_utente_non_crea_link_nascosti(s):
    s.posta(domanda="[clicca](https://truffa.it) <@123> **forte**")
    valore = s.feedback.sent[0].embed.fields[0].value
    assert "\\[clicca\\]\\(" in valore and "\\<@123\\>" in valore and "\\*\\*forte" in valore


# ---------------------------------------------------------- pulsanti voto


def premi(s, chiave, utente, messaggio):
    async def corsa():
        vista = FeedbackView()
        bottone = next(b for b in vista.children if b.custom_id == "s808:feedback:" + chiave)
        i = s.inter(utente, messaggio=messaggio)
        await bottone.callback(i)
        return i

    return esegui(corsa())


def etichette(i):
    vista = i.response.modifiche[-1]["view"]
    return [b.label for b in vista.children]


def test_i_pulsanti_hanno_id_stabili_per_i_riavvii():
    async def corsa():
        v = FeedbackView()
        assert v.is_persistent()
        return [b.custom_id for b in v.children]

    assert esegui(corsa()) == ["s808:feedback:fuoco", "s808:feedback:cuore", "s808:feedback:lavoro"]


def test_votare_aggiorna_i_contatori(s):
    s.posta()
    m = s.feedback.sent[0]
    i = premi(s, "fuoco", s.altro, m)
    assert etichette(i) == ["Spacca · 1", "Mi piace", "Da rifinire"]
    i = premi(s, "fuoco", s.staff, m)
    assert etichette(i) == ["Spacca · 2", "Mi piace", "Da rifinire"]
    i = premi(s, "lavoro", s.staff, m)  # cambia idea
    assert etichette(i) == ["Spacca · 1", "Mi piace", "Da rifinire · 1"]
    i = premi(s, "lavoro", s.staff, m)  # ritira il voto
    assert etichette(i) == ["Spacca · 1", "Mi piace", "Da rifinire"]


def test_non_si_vota_il_proprio_brano(s):
    s.posta()
    m = s.feedback.sent[0]
    i = premi(s, "fuoco", s.utente, m)
    assert "Non puoi votare" in i.ultimo_testo() and not i.response.modifiche
    assert s.db.voti_feedback(m.id) == {}


def test_voto_su_un_post_sconosciuto(s):
    from fakes import FakeMessage

    finto = FakeMessage(s.feedback)
    i = premi(s, "fuoco", s.altro, finto)
    assert "troppo vecchio" in i.ultimo_testo()


def test_la_vista_si_registra_all_avvio(s):
    esegui(s.cog.cog_load())
    assert len(s.bot.viste) == 1 and isinstance(s.bot.viste[0], FeedbackView)


# --------------------------------------------------------------- /profilo


def test_profilo_modifica_apre_il_modulo_vuoto_o_precompilato(s):
    i = s.inter()
    esegui(s.cog.profilo_modifica.callback(s.cog, i))
    assert isinstance(i.response.modal, ProfiloModal) and not i.response.modal.nome.component.default
    s.db.salva_profilo(10, "DJ Carmen", "Producer", "trap", "", "https://x.it")
    i = s.inter()
    esegui(s.cog.profilo_modifica.callback(s.cog, i))
    m = i.response.modal
    assert m.nome.component.default == "DJ Carmen" and m.generi.component.default == "trap"
    assert m.strumenti.component.default is None and m.link.component.default == "https://x.it"


def test_profilo_salva(s):
    m = ProfiloModal(s.bot)
    compila(m, nome="DJ Carmen", ruolo="Producer e cantante", generi="trap, pop", strumenti="FL Studio", link="https://soundcloud.com/c")
    i = s.inter()
    esegui(m.on_submit(i))
    p = s.db.profilo(10)
    assert (p["nome"], p["ruolo"], p["generi"], p["strumenti"], p["link"]) == (
        "DJ Carmen", "Producer e cantante", "trap, pop", "FL Studio", "https://soundcloud.com/c")
    assert "Profilo salvato" in i.ultimo_testo()


def test_profilo_solo_i_campi_obbligatori(s):
    m = ProfiloModal(s.bot)
    compila(m, nome="Luca", ruolo="Beatmaker", generi="", strumenti="", link="")
    esegui(m.on_submit(s.inter(s.altro)))
    p = s.db.profilo(11)
    assert p["nome"] == "Luca" and p["link"] == ""


@pytest.mark.parametrize("campi,atteso", [
    ({"link": "http://sito.it"}, "https://"),
    ({"link": "boh"}, "https://"),
    ({"nome": "vieni su discord.gg/xyz"}, "invito"),
    ({"generi": "discord.com/invite/abc"}, "invito"),
])
def test_profilo_non_valido(s, campi, atteso):
    base = dict(nome="Carmen", ruolo="Producer", generi="", strumenti="", link="")
    base.update(campi)
    m = ProfiloModal(s.bot)
    compila(m, **base)
    i = s.inter()
    esegui(m.on_submit(i))
    assert atteso in i.ultimo_testo() and s.db.profilo(10) is None


def test_profilo_vedi(s):
    s.db.salva_profilo(10, "DJ Carmen", "Producer", "trap", "FL Studio", "https://x.it", now=1_800_000_000)
    i = s.inter()
    esegui(s.cog.profilo_vedi.callback(s.cog, i, None, False))
    m = i.response.inviati[0]
    assert m["ephemeral"] is True and m["embed"].title == "🎧 DJ Carmen"
    assert {f.name for f in m["embed"].fields} == {"🎼 Generi", "🎛️ DAW e strumenti", "🔗 La mia musica"}
    assert m["embed"].timestamp is not None
    # lo guarda un altro, in pubblico
    i = s.inter(s.altro)
    esegui(s.cog.profilo_vedi.callback(s.cog, i, s.utente, True))
    assert i.response.inviati[0]["ephemeral"] is False and i.response.inviati[0]["embed"].author.name == "Carmen"


def test_profilo_vedi_senza_profilo_o_di_un_bot(s):
    i = s.inter()
    esegui(s.cog.profilo_vedi.callback(s.cog, i, None, False))
    assert "/profilo modifica" in i.ultimo_testo()
    i = s.inter()
    esegui(s.cog.profilo_vedi.callback(s.cog, i, s.altro, False))
    assert "Luca non ha ancora un profilo" in i.ultimo_testo()
    i = s.inter()
    esegui(s.cog.profilo_vedi.callback(s.cog, i, s.bot_user, False))
    assert "bot" in i.ultimo_testo()


def test_profilo_elimina(s):
    i = s.inter()
    esegui(s.cog.profilo_elimina.callback(s.cog, i))
    assert "Non avevi" in i.ultimo_testo()
    s.db.salva_profilo(10, "Carmen", "Producer")
    i = s.inter()
    esegui(s.cog.profilo_elimina.callback(s.cog, i))
    assert "cancellato" in i.ultimo_testo() and s.db.profilo(10) is None


def test_il_profilo_non_crea_link_nascosti(s):
    s.db.salva_profilo(10, "Carmen", "[clicca](https://truffa.it)", "<@1>", "", "")
    e = community.scheda_profilo(s.utente, s.db.profilo(10))
    assert "\\[clicca\\]" in e.description and "\\<@1\\>" in e.fields[0].value


# ---------------------------------------------------------------- /eventi

ADESSO = datetime(2026, 12, 16, 12, 0, tzinfo=timezone.utc)


def test_eventi_ordinati_e_filtrati():
    canale = FakeChannel("sala-ascolti")
    eventi = [
        FakeEvent("Fra due settimane", ADESSO + timedelta(days=14), canale=canale),
        FakeEvent("Domani", ADESSO + timedelta(days=1), luogo="https://twitch.tv/x"),
        FakeEvent("Finito", ADESSO - timedelta(days=1), stato=discord.EventStatus.completed),
        FakeEvent("Annullato", ADESSO + timedelta(days=2), stato=discord.EventStatus.cancelled),
        FakeEvent("In corso", ADESSO - timedelta(hours=1), stato=discord.EventStatus.active, canale=canale),
        FakeEvent("Vecchio mai chiuso", ADESSO - timedelta(days=3)),
    ]
    e = community.costruisci_eventi(eventi, ADESSO)
    assert [f.name.split(" ", 1)[1] for f in e.fields] == ["In corso", "Domani", "Fra due settimane"]
    assert "In corso adesso" in e.fields[0].value and canale.mention in e.fields[0].value
    domani = e.fields[1].value
    assert f"<t:{int((ADESSO + timedelta(days=1)).timestamp())}:F>" in domani and "https://twitch.tv/x" in domani
    assert "Apri l'evento" in domani and len(e) < 6000


def test_eventi_nessuno_e_troppi():
    assert "non ci sono eventi" in community.costruisci_eventi([], ADESSO).description
    molti = [FakeEvent(f"Evento {n}", ADESSO + timedelta(days=n + 1)) for n in range(8)]
    e = community.costruisci_eventi(molti, ADESSO)
    assert len(e.fields) == community.MAX_EVENTI and "altri 3" in e.footer.text and len(e) < 6000


def test_eventi_comando(s):
    s.guild.eventi = [FakeEvent("Feedback Night", datetime.now(timezone.utc) + timedelta(days=2))]
    i = s.inter()
    esegui(s.cog.eventi.callback(s.cog, i, False))
    assert i.followup.inviati[0]["embed"].fields[0].name.endswith("Feedback Night")
    assert i.followup.inviati[0]["ephemeral"] is True


def test_eventi_errori_di_discord(s):
    from fakes import non_trovato, vietato

    s.guild.errore_eventi = vietato()
    i = s.inter()
    esegui(s.cog.eventi.callback(s.cog, i, False))
    assert "Non riesco a leggere" in i.ultimo_testo()
    s.guild.errore_eventi = discord.HTTPException(non_trovato().response, "boh")
    i = s.inter()
    esegui(s.cog.eventi.callback(s.cog, i, False))
    assert "Riprova" in i.ultimo_testo()
