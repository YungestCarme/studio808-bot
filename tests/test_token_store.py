from studio808 import token_store as ts

# Token FINTO, costruito a pezzi: nel codice non compare nessuna stringa che somigli a un token vero
# (così i controlli di GitHub non la scambiano per un segreto).
TOKEN = ".".join(["MTIzNDU2Nzg5MDEyMzQ1Njc4", "GabcDE", "abcdefghijklmnopqrstuvwxyz0123456789"])


def test_pulisci_token():
    assert ts.pulisci_token(f"  {TOKEN}\n") == TOKEN
    assert ts.pulisci_token(f'"{TOKEN}"') == TOKEN
    assert ts.pulisci_token(f"Bot {TOKEN}") == TOKEN
    assert ts.pulisci_token(f"DISCORD_TOKEN={TOKEN}") == TOKEN
    assert ts.pulisci_token(None) == ""


def test_forma_del_token():
    assert ts.sembra_token(TOKEN)
    assert not ts.sembra_token("ciao")
    assert not ts.sembra_token("abc.def")
    assert not ts.sembra_token("")
    assert not ts.sembra_token(None)


def test_salva_e_ricarica(tmp_path):
    env = tmp_path / ".env"
    assert ts.carica_token(env, ambiente={}) is None
    ts.salva_token(env, TOKEN)
    assert env.read_text(encoding="utf-8") == f"DISCORD_TOKEN={TOKEN}\n"
    assert ts.carica_token(env, ambiente={}) == TOKEN


def test_salva_conserva_le_altre_righe_e_sostituisce_il_token(tmp_path):
    env = tmp_path / ".env"
    env.write_text("ALTRO=1\nDISCORD_TOKEN=vecchio\n", encoding="utf-8")
    ts.salva_token(env, TOKEN)
    assert ts.leggi_env(env) == {"ALTRO": "1", "DISCORD_TOKEN": TOKEN}


def test_variabile_ambiente_ha_la_precedenza(tmp_path):
    env = tmp_path / ".env"
    ts.salva_token(env, "dal.file.aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa")
    assert ts.carica_token(env, ambiente={"DISCORD_TOKEN": TOKEN}) == TOKEN


def test_env_con_commenti_e_bom(tmp_path):
    env = tmp_path / ".env"
    env.write_bytes(("﻿# commento\n\nDISCORD_TOKEN=\"%s\"\n" % TOKEN).encode("utf-8"))
    assert ts.carica_token(env, ambiente={}) == TOKEN


def test_dimentica_token(tmp_path):
    env = tmp_path / ".env"
    ts.salva_token(env, TOKEN)
    ts.dimentica_token(env)
    assert not env.exists()
    env.write_text("ALTRO=1\nDISCORD_TOKEN=x\n", encoding="utf-8")
    ts.dimentica_token(env)
    assert env.read_text(encoding="utf-8") == "ALTRO=1\n"
    ts.dimentica_token(tmp_path / "non-esiste")  # non deve rompersi


def test_chiedi_token_riprova_se_sbagliato():
    risposte = iter(["ciao", "123", f"  {TOKEN} "])
    messaggi = []
    assert ts.chiedi_token(leggi=lambda _: next(risposte), scrivi=messaggi.append) == TOKEN
    assert any("non sembra un token" in m for m in messaggi)


def test_chiedi_token_si_arrende_dopo_tre_tentativi():
    assert ts.chiedi_token(leggi=lambda _: "no", scrivi=lambda m: None) is None


def test_ottieni_token_chiede_e_salva(tmp_path, monkeypatch):
    monkeypatch.delenv("DISCORD_TOKEN", raising=False)
    env = tmp_path / ".env"
    assert ts.ottieni_token(env, interattivo=False) is None
    messaggi = []
    assert ts.ottieni_token(env, leggi=lambda _: TOKEN, scrivi=messaggi.append) == TOKEN
    assert ts.carica_token(env, ambiente={}) == TOKEN
    # la seconda volta non chiede più nulla
    assert ts.ottieni_token(env, leggi=lambda _: 1 / 0, scrivi=messaggi.append) == TOKEN
