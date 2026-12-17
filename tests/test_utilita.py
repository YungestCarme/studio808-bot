import asyncio

import discord

from studio808 import config
from studio808.cogs.gestione import GestioneCog, costruisci_controllo
from studio808.db import Database
from studio808.utilita import (
    canale_facoltativo,
    canale_o_corrente,
    controlla_comandi,
    controlla_facoltativi,
    controlla_server,
    descrivi_pezzo,
    e_forum,
    e_staff,
    menzione_canale_comandi,
    permessi_mancanti,
    rispondi,
)

from fakes import FakeBot, FakeChannel, FakeForum, FakeGuild, FakeInteraction, FakeUser


def test_chi_e_staff():
    assert e_staff(FakeUser(1, staff=True))
    assert e_staff(FakeUser(2, ruoli=["Moderatore"]))
    assert not e_staff(FakeUser(3, ruoli=["Verificato", "Producer"]))
    assert not e_staff(FakeUser(4))
    admin = FakeUser(5)
    admin.guild_permissions = discord.Permissions(administrator=True)
    assert e_staff(admin)


def test_permessi_mancanti_in_italiano():
    p = discord.Permissions(view_channel=True, send_messages=True)
    assert permessi_mancanti(p, ("view_channel", "send_messages")) == []
    assert permessi_mancanti(p, ("view_channel", "attach_files", "add_reactions")) == ["Allega file", "Aggiungi reazioni"]


def test_controllo_del_server():
    bot_user = FakeUser(999, "bot", bot=True)
    nomi = ["presentazioni", "nuove-uscite", "cerco-cantante", "cerco-producer", "cerco-strumentista", "richieste-mix-master"]
    canali = [FakeChannel(n, bot_user=bot_user) for n in nomi]  # nessun beat-battle
    canali[1].permessi = discord.Permissions(view_channel=True, send_messages=True)  # nuove-uscite incompleto
    guild = FakeGuild(canali, me=bot_user)
    risultati = {chiave: (canale, mancanti) for chiave, canale, mancanti in controlla_server(guild)}
    assert risultati["beat-battle"][0] is None
    assert risultati["presentazioni"] == (canali[0], [])
    assert risultati["nuove-uscite"][1] == ["Incorpora link", "Aggiungi reazioni", "Leggi la cronologia dei messaggi"]

    e = costruisci_controllo(controlla_server(guild))
    assert "❌ **beat-battle**" in e.description and "⚠️ **nuove-uscite**" in e.description and "✅ **presentazioni**" in e.description
    assert e.fields[0].name == "Come sistemare" and e.color.value == config.COLORE_ERRORE


def test_controllo_tutto_a_posto():
    bot_user = FakeUser(999, "bot", bot=True)
    canali = [FakeChannel(n, bot_user=bot_user) for n in config.CANALI.values()]
    e = costruisci_controllo(controlla_server(FakeGuild(canali, me=bot_user)))
    assert e.fields[0].name == "Tutto a posto!" and "❌" not in e.description and "⚠️" not in e.description


def test_comando_controllo_solo_staff():
    bot_user = FakeUser(999, "bot", bot=True)
    guild = FakeGuild([FakeChannel("presentazioni", bot_user=bot_user)], me=bot_user)
    db = Database(":memory:")
    cog = GestioneCog(FakeBot(db))
    i = FakeInteraction(FakeUser(10), guild)
    asyncio.run(cog.comando_controllo.callback(cog, i))
    assert "solo per lo staff" in i.ultimo_testo()
    i = FakeInteraction(FakeUser(1, staff=True), guild)
    asyncio.run(cog.comando_controllo.callback(cog, i))
    assert i.response.inviati[0]["embed"].title == "🔍 Controllo del bot" and i.response.inviati[0]["ephemeral"]


def test_aiuto_per_tutti():
    guild = FakeGuild([])
    cog = GestioneCog(FakeBot(None))
    i = FakeInteraction(FakeUser(10), guild)
    asyncio.run(cog.aiuto.callback(cog, i))
    assert "Solo staff" not in " ".join(f.name for f in i.response.inviati[0]["embed"].fields)


def test_rispondi_usa_il_canale_giusto():
    i = FakeInteraction(FakeUser(1), FakeGuild([]))
    asyncio.run(rispondi(i, "uno"))
    asyncio.run(rispondi(i, "due"))
    assert [m["content"] for m in i.response.inviati] == ["uno"]
    assert [m["content"] for m in i.followup.inviati] == ["due"]
    assert i.response.inviati[0]["ephemeral"] and i.followup.inviati[0]["ephemeral"]


def test_canale_dei_comandi():
    bot_user = FakeUser(999, "bot", bot=True)
    cmd = FakeChannel("🤖・comandi-bot", bot_user=bot_user)
    guild = FakeGuild([FakeChannel("chat", bot_user=bot_user), cmd], me=bot_user)
    assert menzione_canale_comandi(guild) == cmd.mention
    assert controlla_comandi(guild) == (cmd, True)
    cmd.permessi = discord.Permissions(view_channel=True)  # i membri non possono usare i comandi
    assert controlla_comandi(guild) == (cmd, False)
    assert controlla_comandi(FakeGuild([])) == (None, False)
    assert menzione_canale_comandi(FakeGuild([])) is None


def test_il_controllo_segnala_i_comandi_bloccati():
    bot_user = FakeUser(999, "bot", bot=True)
    canali = [FakeChannel(n, bot_user=bot_user) for n in config.CANALI.values()]
    cmd = FakeChannel("comandi-bot", bot_user=bot_user)
    guild = FakeGuild(canali + [cmd], me=bot_user)
    ok = costruisci_controllo(controlla_server(guild), controlla_comandi(guild))
    assert "✅ **comandi dei membri**" in ok.description and ok.fields[0].name == "Tutto a posto!"
    cmd.permessi = discord.Permissions(view_channel=True)
    bloccato = costruisci_controllo(controlla_server(guild), controlla_comandi(guild))
    assert "⚠️ **comandi dei membri**" in bloccato.description and "Usa comandi applicazioni" in bloccato.description
    assert bloccato.fields[0].name == "Come sistemare"
    assert "ℹ️" in costruisci_controllo(controlla_server(guild), (None, False)).description


def test_canali_facoltativi():
    bot_user = FakeUser(999, "bot", bot=True)
    f_beat = FakeChannel("📝feedback-beat", bot_user=bot_user)
    f_prod = FakeChannel("feedback-producer", bot_user=bot_user)
    f_voce = FakeChannel("📝feedback-voce", bot_user=bot_user)
    vendita = FakeForum("vendita-beat", bot_user=bot_user)  # un FORUM, non un canale di testo
    chat = FakeChannel("chat", bot_user=bot_user)
    guild = FakeGuild([chat, f_voce, f_prod, f_beat, vendita], me=bot_user)
    assert canale_facoltativo(guild, "feedback-beat") is f_beat
    assert canale_facoltativo(guild, "feedback-producer") is f_prod
    assert canale_facoltativo(guild, "feedback-voce") is f_voce
    assert canale_facoltativo(guild, "vendita") is vendita and e_forum(vendita) and not e_forum(chat)
    assert canale_facoltativo(FakeGuild([chat]), "feedback-beat") is None
    i = FakeInteraction(FakeUser(10), guild, chat)
    assert canale_o_corrente(i, "vendita") is vendita
    assert canale_o_corrente(FakeInteraction(FakeUser(10), FakeGuild([chat]), chat), "vendita") is chat
    # un negozio con un altro nome valido
    store = FakeChannel("🛒┃beat-store", bot_user=bot_user)
    assert canale_facoltativo(FakeGuild([chat, store]), "vendita") is store


def test_il_nome_esatto_si_usa_solo_se_e_proprio_quello():
    bot_user = FakeUser(999, "bot", bot=True)
    generico = FakeChannel("🎧feedback", bot_user=bot_user)
    assert all(canale_facoltativo(FakeGuild([generico]), k) is generico for k in ("feedback-beat", "feedback-producer", "feedback-voce"))
    solo_beat = FakeChannel("feedback-beat", bot_user=bot_user)
    guild = FakeGuild([solo_beat])
    assert canale_facoltativo(guild, "feedback-beat") is solo_beat
    assert canale_facoltativo(guild, "feedback-voce") is None  # "feedback-beat" non è il canale della voce
    assert descrivi_pezzo("=feedback") == "«feedback» (nome esatto)" and descrivi_pezzo("vendita") == "«vendita»"


def test_controllo_dei_canali_facoltativi():
    bot_user = FakeUser(999, "bot", bot=True)
    poveri = discord.Permissions(view_channel=True, send_messages=True)
    feedback = FakeChannel("feedback-beat", bot_user=bot_user, permessi=poveri)
    guild = FakeGuild([feedback], me=bot_user)  # gli altri canali non ci sono
    risultati = {chiave: (canale, mancanti) for chiave, canale, mancanti in controlla_facoltativi(guild)}
    assert set(risultati) == set(config.CANALI_FACOLTATIVI)
    assert risultati["vendita"] == (None, []) and risultati["feedback-voce"] == (None, [])
    assert risultati["feedback-beat"][0] is feedback
    assert "Incorpora link" in risultati["feedback-beat"][1] and "Allega file" in risultati["feedback-beat"][1]
    e = costruisci_controllo([], None, controlla_facoltativi(guild), ["ℹ️ **domanda del giorno**: spenta"])
    assert "⚠️ **feedback-beat**" in e.description and "ℹ️ **vendita**" in e.description and "domanda del giorno" in e.description
    assert "«feedback» (nome esatto)" in e.description  # dice come si chiamerebbe il canale mancante
    # un canale facoltativo mancante NON è un problema
    solo_mancante = costruisci_controllo([], None, [("vendita", None, [])])
    assert solo_mancante.fields[0].name == "Tutto a posto!"


def test_il_controllo_controlla_anche_i_forum():
    bot_user = FakeUser(999, "bot", bot=True)
    forum = FakeForum("vendita-beat", bot_user=bot_user, permessi=discord.Permissions(view_channel=True))
    risultati = {chiave: (canale, mancanti) for chiave, canale, mancanti in controlla_facoltativi(FakeGuild([forum], me=bot_user))}
    assert risultati["vendita"][0] is forum and "Invia messaggi" in risultati["vendita"][1]


def test_il_controllo_mostra_la_domanda_del_giorno():
    db = Database(":memory:")
    cog = GestioneCog(FakeBot(db))
    assert "spenta" in cog.riga_domanda()
    db.scrivi_impostazione("domanda_canale", 123)
    db.scrivi_impostazione("domanda_ora", 9)
    db.scrivi_impostazione("domanda_attiva", 1)
    assert cog.riga_domanda() == "✅ **domanda del giorno**: <#123> ogni giorno alle 09:00"
    db.scrivi_impostazione("domanda_attiva", 0)
    assert "spenta" in cog.riga_domanda()
