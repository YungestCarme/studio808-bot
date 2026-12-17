"""Avvio su un host remoto: nessuno davanti allo schermo, la rete può saltare."""

import io
import sys
from types import SimpleNamespace

import aiohttp
import discord
import pytest

from studio808 import app, config

TOKEN = "A" * 24 + "." + "B" * 6 + "." + "C" * 27


@pytest.fixture(autouse=True)
def percorsi(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "dati" / "s.db")
    monkeypatch.setattr(config, "ENV_PATH", tmp_path / ".env")
    monkeypatch.setattr(app, "configura_log", lambda: None)
    monkeypatch.delenv("DISCORD_TOKEN", raising=False)
    monkeypatch.delenv("STUDIO808_HOST", raising=False)


def fabbrica(*esiti):
    """Un finto bot per tentativo: ogni esito è un errore da lanciare o None (= gira e si spegne)."""
    creati = []

    def crea(db, interattivo=True):
        esito = esiti[min(len(creati), len(esiti) - 1)]

        def run(token, log_handler=None):
            if esito is not None:
                raise esito

        bot = SimpleNamespace(db=db, interattivo=interattivo, run=run)
        creati.append(bot)
        return bot

    return crea, creati


def lancia(interattivo, *esiti):
    crea, creati = fabbrica(*esiti)
    pause = []
    codice = app.esegui_bot(TOKEN, interattivo, crea_bot=crea, dormi=pause.append)
    return codice, creati, pause


def test_host_riprova_se_la_rete_salta(capsys):
    errore = aiohttp.ClientError("rete")
    codice, creati, pause = lancia(False, errore, errore, None)
    assert codice == 0
    assert len(creati) == 3
    assert pause == [app.ATTESA_HOST, app.ATTESA_HOST * 2]
    assert "Riprovo tra" in capsys.readouterr().out


def test_host_non_riprova_all_infinito(monkeypatch, capsys):
    monkeypatch.setattr(app, "TENTATIVI_HOST", 3)
    codice, creati, pause = lancia(False, OSError("giù"))
    assert codice == 1
    assert len(creati) == 3
    assert len(pause) == 2
    assert "Premi Start per riprovare" in capsys.readouterr().out


def test_host_l_attesa_ha_un_tetto(monkeypatch):
    monkeypatch.setattr(app, "TENTATIVI_HOST", 40)
    monkeypatch.setattr(app, "ATTESA_HOST", 100)
    _, _, pause = lancia(False, OSError("giù"))
    assert max(pause) == app.ATTESA_MASSIMA


def test_host_riprova_anche_dopo_un_errore_inatteso(monkeypatch, capsys):
    monkeypatch.setattr(app, "TENTATIVI_HOST", 2)
    codice, creati, pause = lancia(False, RuntimeError("boom"))
    assert codice == 1
    assert len(creati) == 2
    assert "bot.log" in capsys.readouterr().out


def test_host_token_sbagliato_si_ferma_subito_e_non_tocca_il_file(tmp_path, capsys):
    env = tmp_path / ".env"
    env.write_text(f"DISCORD_TOKEN={TOKEN}\n")
    codice, creati, pause = lancia(False, discord.LoginFailure("no"))
    assert codice == 1
    assert len(creati) == 1 and pause == []
    assert "DISCORD_TOKEN" in capsys.readouterr().out
    assert TOKEN in env.read_text()


def test_pc_si_ferma_al_primo_problema_di_rete(capsys):
    codice, creati, pause = lancia(True, aiohttp.ClientError("rete"))
    assert codice == 1
    assert len(creati) == 1 and pause == []
    assert "Controlla che il PC sia connesso" in capsys.readouterr().out


def test_pc_un_errore_inatteso_resta_visibile():
    with pytest.raises(RuntimeError):
        lancia(True, RuntimeError("boom"))


def test_pc_token_sbagliato_viene_dimenticato(tmp_path, capsys):
    env = tmp_path / ".env"
    env.write_text(f"DISCORD_TOKEN={TOKEN}\n")
    codice, _, _ = lancia(True, discord.LoginFailure("no"))
    assert codice == 1
    assert not env.exists()
    assert "rilancia avvia.bat" in capsys.readouterr().out


def test_spegnimento_normale(capsys):
    codice, creati, _ = lancia(False, None)
    assert codice == 0 and len(creati) == 1
    assert "Bot spento" in capsys.readouterr().out


def test_main_su_host_senza_token_spiega_dove_metterlo(monkeypatch, capsys):
    # il pannello simula un terminale, ma start.py segnala che siamo su un host
    monkeypatch.setenv("STUDIO808_HOST", "1")
    monkeypatch.setattr(sys, "stdin", SimpleNamespace(isatty=lambda: True))
    assert app.main() == 1
    fuori = capsys.readouterr().out
    assert "DISCORD_TOKEN" in fuori and "Start" in fuori


def test_main_su_host_prende_il_token_dalla_variabile(monkeypatch):
    monkeypatch.setenv("STUDIO808_HOST", "1")
    monkeypatch.setenv("DISCORD_TOKEN", TOKEN)
    monkeypatch.setattr(sys, "stdin", io.StringIO())
    visti = {}

    def finto(token, interattivo):
        visti.update(token=token, interattivo=interattivo)
        return 0

    monkeypatch.setattr(app, "esegui_bot", finto)
    assert app.main() == 0
    assert visti == {"token": TOKEN, "interattivo": False}


def test_main_sul_pc_resta_interattivo(monkeypatch):
    monkeypatch.setenv("DISCORD_TOKEN", TOKEN)
    monkeypatch.setattr(sys, "stdin", SimpleNamespace(isatty=lambda: True))
    visti = {}
    monkeypatch.setattr(app, "esegui_bot", lambda token, interattivo: visti.update(i=interattivo) or 0)
    app.main()
    assert visti == {"i": True}


def test_il_bot_ricorda_se_e_interattivo():
    async def prova():
        from studio808.db import Database

        pc = app.Studio808Bot(Database(":memory:"))
        host = app.Studio808Bot(Database(":memory:"), interattivo=False)
        valori = (pc.interattivo, host.interattivo)
        await pc.close()
        await host.close()
        return valori

    import asyncio

    assert asyncio.run(prova()) == (True, False)
