"""Controlla che i comandi siano accettabili da Discord e che i messaggi siano ben formati."""

import asyncio
import re
from urllib.parse import parse_qs, urlparse

import discord
import pytest

from studio808 import config, music
from studio808.app import ESTENSIONI, Studio808Bot, link_invito
from studio808.cogs import gestione, strumenti
from studio808.db import Database


@pytest.fixture(scope="module")
def comandi():
    async def carica():
        bot = Studio808Bot(Database(":memory:"))
        await bot.setup_hook()
        dati = {c.name: c.to_dict(bot.tree) for c in bot.tree.get_commands()}
        for cog in bot.cogs.values():
            loop = getattr(type(cog), "controllo", None)
            if hasattr(loop, "cancel"):
                loop.cancel()
        await bot.close()
        return dati

    return asyncio.run(carica())


def test_ci_sono_tutti_i_comandi(comandi):
    assert set(comandi) == {
        "aiuto", "bot-controllo", "bpm", "cerco", "idea", "presentati",
        "sfida", "sfida-gestione", "tonalita", "uscita",
        "808", "accordi", "loudness", "split",
        "feedback", "profilo", "eventi", "domanda-gestione",
        "vendita", "licenze", "nome-artista", "quiz", "uscite-gestione", "instagram", "beat-settimana",
    }
    assert len(comandi) <= 100  # il limite di Discord per i comandi del bot
    sotto = lambda nome: {o["name"] for o in comandi[nome]["options"]}
    assert sotto("sfida") == {"partecipa", "stato", "classifica"}
    assert sotto("sfida-gestione") == {"avvia", "chiudi", "annulla"}
    assert sotto("profilo") == {"modifica", "vedi", "elimina"}
    assert sotto("domanda-gestione") == {"imposta", "stato", "spegni", "invia-ora"}
    assert sotto("quiz") == {"gioca", "classifica"}
    assert sotto("uscite-gestione") == {"imposta", "stato", "spegni", "controlla-ora", "generi"}
    assert sotto("beat-settimana") == {"stato", "accendi", "spegni", "pubblica-ora"}


def _controlla(d, percorso):
    assert re.fullmatch(r"[\w-]{1,32}", d["name"]) and d["name"] == d["name"].lower(), percorso
    assert 1 <= len(d["description"]) <= 100, percorso
    opzioni = d.get("options", [])
    assert len(opzioni) <= 25
    for o in opzioni:
        _controlla(o, f"{percorso}/{o['name']}")
        assert len(o.get("choices", [])) <= 25
        for c in o.get("choices", []):
            assert 1 <= len(c["name"]) <= 100


def test_nomi_e_descrizioni_rispettano_i_limiti_di_discord(comandi):
    for nome, d in comandi.items():
        _controlla(d, nome)


def test_i_comandi_dello_staff_sono_nascosti_ai_membri(comandi):
    manage_messages = discord.Permissions(manage_messages=True).value
    assert int(comandi["sfida-gestione"]["default_member_permissions"]) == manage_messages
    assert int(comandi["bot-controllo"]["default_member_permissions"]) == manage_messages
    assert int(comandi["domanda-gestione"]["default_member_permissions"]) == manage_messages
    assert int(comandi["uscite-gestione"]["default_member_permissions"]) == manage_messages
    assert int(comandi["instagram"]["default_member_permissions"]) == manage_messages
    assert int(comandi["beat-settimana"]["default_member_permissions"]) == manage_messages
    for pubblico in (
        "sfida", "bpm", "tonalita", "idea", "presentati", "uscita", "cerco", "aiuto",
        "808", "accordi", "loudness", "split", "feedback", "profilo", "eventi", "vendita", "licenze", "nome-artista", "quiz",
    ):
        assert comandi[pubblico].get("default_member_permissions") is None, pubblico


def test_parametri_utili_della_sfida(comandi):
    avvia = {o["name"]: o for o in next(o for o in comandi["sfida-gestione"]["options"] if o["name"] == "avvia")["options"]}
    assert set(avvia) == {"tema", "giorni", "premio", "ruolo_da_avvisare", "canale"}
    assert all(not o.get("required") for o in avvia.values())
    assert (avvia["giorni"]["min_value"], avvia["giorni"]["max_value"]) == (1, 30)
    partecipa = {o["name"]: o for o in next(o for o in comandi["sfida"]["options"] if o["name"] == "partecipa")["options"]}
    assert set(partecipa) == {"link", "file", "titolo"} and all(not o.get("required") for o in partecipa.values())


def test_scelte_dei_comandi(comandi):
    tonalita = {o["name"]: o for o in comandi["tonalita"]["options"]}
    assert len(tonalita["nota"]["choices"]) == 12 and tonalita["nota"]["required"]
    assert [c["value"] for c in tonalita["modo"]["choices"]] == ["maggiore", "minore"]
    cerco = comandi["cerco"]["options"][0]
    assert [c["value"] for c in cerco["choices"]] == ["cantante", "producer", "strumentista", "mix-master"]
    assert set(config.TIPI_CERCO) == {c["value"] for c in cerco["choices"]}


def test_ogni_chiave_dei_canali_ha_i_permessi_definiti():
    from studio808.utilita import PERMESSI_PER_CANALE

    assert set(PERMESSI_PER_CANALE) == set(config.CANALI)
    for _, _, chiave in config.TIPI_CERCO.values():
        assert chiave in config.CANALI


def test_link_per_aggiungere_il_bot():
    url = link_invito(123456789)
    q = parse_qs(urlparse(url).query)
    assert urlparse(url).netloc == "discord.com" and q["client_id"] == ["123456789"]
    assert set(q["scope"][0].split()) == {"bot", "applications.commands"}
    assert int(q["permissions"][0]) == config.PERMESSI_BOT.value
    # niente permessi pericolosi
    p = config.PERMESSI_BOT
    assert not (p.administrator or p.manage_guild or p.manage_roles or p.manage_channels or p.kick_members or p.ban_members or p.mention_everyone)


def _peso(d):
    """Caratteri che Discord conta per il limite di un comando (nomi, descrizioni, valori)."""
    n = len(d.get("name", "")) + len(d.get("description", ""))
    if isinstance(d.get("value"), str):
        n += len(d["value"])
    return n + sum(_peso(x) for x in d.get("options", []) + d.get("choices", []))


def test_nessun_comando_supera_il_limite_di_caratteri_di_discord(comandi):
    for nome, d in comandi.items():
        assert _peso(d) <= 4000, nome


def test_le_estensioni_esistono():
    assert len(ESTENSIONI) == 12 and len(set(ESTENSIONI)) == 12


def test_parametri_dei_nuovi_comandi(comandi):
    def opzioni(nome):
        return {o["name"]: o for o in comandi[nome]["options"]}

    split = opzioni("split")
    assert set(split) == {"importo", "producer", "autore", "cantante", "altri", "pubblico"}
    assert split["importo"]["required"] and not any(split[k].get("required") for k in split if k != "importo")
    assert (split["importo"]["min_value"], split["producer"]["min_value"], split["producer"]["max_value"]) == (0.01, 0, 100)

    accordi = opzioni("accordi")
    assert len(accordi["nota"]["choices"]) == 12 and [c["value"] for c in accordi["genere"]["choices"]] == ["trap", "hip hop", "pop"]
    assert all(accordi[k]["required"] for k in ("nota", "modo", "genere"))

    assert len(opzioni("808")["nota"]["choices"]) == 12
    lufs = opzioni("loudness")["lufs"]
    assert (lufs["min_value"], lufs["max_value"]) == (-40, 0) and not lufs.get("required")

    feedback = opzioni("feedback")
    assert set(feedback) == {"tipo", "titolo", "link", "file", "domanda"} and feedback["titolo"]["required"]
    assert feedback["tipo"]["required"] and [c["value"] for c in feedback["tipo"]["choices"]] == ["beat", "producer", "voce"]
    assert all(1 <= len(c["name"]) <= 100 for c in feedback["tipo"]["choices"])
    assert feedback["titolo"]["max_length"] == 100 and feedback["domanda"]["max_length"] == 300
    assert not any(feedback[k].get("required") for k in ("link", "file", "domanda"))
    assert [o["name"] for o in comandi["feedback"]["options"]][0] == "tipo"  # le opzioni obbligatorie vengono prima

    nome = opzioni("nome-artista")
    assert [c["value"] for c in nome["stile"]["choices"]] == ["trap", "hip hop", "pop", "misterioso", "futuristico"]
    assert nome["parola"]["max_length"] == 20 and not nome["parola"].get("required")

    imposta = next(o for o in comandi["domanda-gestione"]["options"] if o["name"] == "imposta")
    opzioni_imposta = {o["name"]: o for o in imposta["options"]}
    assert opzioni_imposta["canale"]["required"] and not opzioni_imposta["ora"].get("required")
    assert (opzioni_imposta["ora"]["min_value"], opzioni_imposta["ora"]["max_value"]) == (0, 23)

    vedi = next(o for o in comandi["profilo"]["options"] if o["name"] == "vedi")
    assert {o["name"] for o in vedi["options"]} == {"utente", "pubblico"}

    uscite = {o["name"]: o for o in comandi["uscite-gestione"]["options"]}
    imposta_uscite = {o["name"]: o for o in uscite["imposta"]["options"]}
    assert set(imposta_uscite) == {"canale", "ogni_ore", "max_al_giorno"}
    assert not any(o.get("required") for o in imposta_uscite.values())
    assert (imposta_uscite["ogni_ore"]["min_value"], imposta_uscite["ogni_ore"]["max_value"]) == (1, 24)
    assert (imposta_uscite["max_al_giorno"]["min_value"], imposta_uscite["max_al_giorno"]["max_value"]) == (1, 20)
    generi = {o["name"]: o for o in uscite["generi"]["options"]}
    assert set(generi) == set(config.USCITE_GENERI) and not any(o.get("required") for o in generi.values())


def test_ogni_chiave_facoltativa_ha_i_permessi_definiti():
    from studio808.utilita import PERMESSI_FACOLTATIVI

    assert set(PERMESSI_FACOLTATIVI) == set(config.CANALI_FACOLTATIVI)
    assert not set(config.CANALI_FACOLTATIVI) & set(config.CANALI)


def test_embed_bpm():
    e = strumenti.costruisci_bpm(140)
    assert e.title == "⏱️ 140 BPM"
    assert "428,6" in e.description and "214,3" in e.description and "642,9" in e.description
    assert "70 BPM · 280 BPM" in e.fields[0].value
    assert "1,71 s" in e.fields[1].value and "6,86 s" in e.fields[1].value
    assert strumenti.costruisci_bpm(87.5).title == "⏱️ 87,5 BPM"
    assert len(e) < 6000


def test_embed_tonalita():
    e = strumenti.costruisci_tonalita(9, "minore")
    assert e.title == "🎹 A minore"
    testi = " ".join(f.value for f in e.fields)
    assert "A · B · C · D · E · F · G" in testi and "Am · Bdim · C · Dm · Em · F · G" in testi
    assert "Am – G – F – G" in testi and "C maggiore" in testi and "8A" in " ".join(f.name for f in e.fields)
    for t in range(12):
        for m in music.MODI:
            e = strumenti.costruisci_tonalita(t, m)
            assert len(e) < 6000 and all(len(f.value) <= 1024 for f in e.fields)


def test_embed_idea():
    for _ in range(50):
        e = strumenti.costruisci_idea(music.genera_idea())
        assert len(e.fields) == 5 and len(e) < 6000


def test_embed_aiuto_e_controllo():
    base = gestione.costruisci_aiuto(False)
    staff = gestione.costruisci_aiuto(True)
    assert len(staff.fields) == len(base.fields) + 1 and "Solo staff" in staff.fields[-1].name
    for e in (base, staff):
        assert all(len(f.value) <= 1024 for f in e.fields) and len(e) < 6000
    # l'aiuto nomina tutti i comandi pubblici (e quelli dello staff solo a chi è staff)
    testo_base = " ".join(f.value for f in base.fields)
    testo_staff = " ".join(f.value for f in staff.fields)
    for comando in ("/sfida partecipa", "/bpm", "/tonalita", "/accordi", "/808", "/loudness", "/split", "/idea",
                    "/presentati", "/uscita", "/cerco", "/profilo", "/feedback", "/eventi", "/quiz gioca", "/quiz classifica",
                    "/vendita", "/licenze", "/nome-artista"):
        assert comando in testo_base, comando
    assert "domanda-gestione" not in testo_base and "/domanda-gestione imposta" in testo_staff
    assert "uscite-gestione" not in testo_base and "/uscite-gestione imposta" in testo_staff
    assert "/instagram" not in testo_base and "/instagram" in testo_staff
    assert "/beat-settimana" not in testo_base and "/beat-settimana stato" in testo_staff
    assert "beat della settimana" in testo_base and "beat-showcase" in testo_base
