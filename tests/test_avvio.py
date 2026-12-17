"""Installazione di discord.py su un host dove nessuno può farlo a mano."""

import importlib.metadata
import sys

import pytest

from studio808 import avvio


def finta_versione(monkeypatch, valore):
    """valore: testo della versione, None se discord.py non è installato, oppure una funzione."""

    def version(nome):
        assert nome in ("discord.py", "discord_py")
        corrente = valore() if callable(valore) else valore
        if corrente is None:
            raise importlib.metadata.PackageNotFoundError(nome)
        return corrente

    monkeypatch.setattr(avvio.importlib.metadata, "version", version)


@pytest.fixture(autouse=True)
def percorsi_isolati(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "path", list(sys.path))
    monkeypatch.setattr(avvio, "LIBRERIE", tmp_path / ".librerie")
    monkeypatch.setattr(avvio, "RICHIESTE", tmp_path / "requirements.txt")
    monkeypatch.setenv("PIP_ROOT_USER_ACTION", "ignore")  # la funzione lo imposta: così il test non lo lascia in giro


@pytest.mark.parametrize(
    "testo, atteso",
    [("2.7.1", (2, 7, 1)), ("2.6.0rc1", (2, 6, 0)), ("2.6", (2, 6)), ("dev", None)],
)
def test_versione_discord(monkeypatch, testo, atteso):
    finta_versione(monkeypatch, testo)
    assert avvio.versione_discord() == atteso


def test_versione_discord_assente(monkeypatch):
    finta_versione(monkeypatch, None)
    assert avvio.versione_discord() is None


@pytest.mark.parametrize(
    "testo, ok",
    [(None, False), ("2.5.2", False), ("2.6.0", True), ("2.7.1", True), ("3.0.0", False)],
)
def test_dipendenze_ok(monkeypatch, testo, ok):
    finta_versione(monkeypatch, testo)
    assert avvio.dipendenze_ok() is ok


def test_comando_pip_usa_requirements_se_c_e(tmp_path):
    richieste = tmp_path / "requirements.txt"
    richieste.write_text("discord.py>=2.6,<3\n")
    comando = avvio.comando_pip(richieste, tmp_path / "libs")
    assert comando[:4] == [sys.executable, "-m", "pip", "install"]
    assert comando[comando.index("--target") + 1] == str(tmp_path / "libs")
    assert comando[-2:] == ["-r", str(richieste)]


def test_comando_pip_senza_requirements(tmp_path):
    comando = avvio.comando_pip(tmp_path / "manca.txt", tmp_path / "libs")
    assert comando[-1] == "discord.py>=2.6,<3"
    assert "-r" not in comando


def test_non_fa_nulla_se_e_tutto_a_posto(monkeypatch):
    finta_versione(monkeypatch, "2.7.1")
    chiamate = []
    avvio.assicura_dipendenze(scrivi=lambda t: None, esegui=lambda c: chiamate.append(c) or 0)
    assert chiamate == []


def test_installa_se_manca_e_poi_continua(monkeypatch, tmp_path):
    stato = {"versione": None}
    finta_versione(monkeypatch, lambda: stato["versione"])
    chiamate, messaggi = [], []

    def esegui(comando):
        chiamate.append(comando)
        (tmp_path / ".librerie").mkdir()
        stato["versione"] = "2.7.1"
        return 0

    avvio.assicura_dipendenze(scrivi=messaggi.append, esegui=esegui)
    assert len(chiamate) == 1
    assert any("Librerie installate" in m for m in messaggi)
    # da ora la cartella delle librerie è la prima in cui Python cerca
    assert sys.path[0] == str(tmp_path / ".librerie")


def test_usa_le_librerie_gia_installate(monkeypatch, tmp_path):
    (tmp_path / ".librerie").mkdir()
    finta_versione(monkeypatch, "2.7.1")
    avvio.assicura_dipendenze(scrivi=lambda t: None, esegui=lambda c: 1 / 0)
    assert sys.path[0] == str(tmp_path / ".librerie")


def test_esce_con_spiegazione_se_pip_fallisce(monkeypatch):
    finta_versione(monkeypatch, None)
    messaggi = []
    with pytest.raises(SystemExit) as uscita:
        avvio.assicura_dipendenze(scrivi=messaggi.append, esegui=lambda c: 1)
    assert uscita.value.code == 1
    assert any("Additional Python Packages" in m for m in messaggi)


def test_esce_se_pip_non_parte(monkeypatch):
    finta_versione(monkeypatch, None)

    def esegui(comando):
        raise FileNotFoundError("niente python")

    with pytest.raises(SystemExit):
        avvio.assicura_dipendenze(scrivi=lambda t: None, esegui=esegui)


def test_esce_se_dopo_l_installazione_manca_ancora(monkeypatch):
    finta_versione(monkeypatch, None)
    with pytest.raises(SystemExit):
        avvio.assicura_dipendenze(scrivi=lambda t: None, esegui=lambda c: 0)
