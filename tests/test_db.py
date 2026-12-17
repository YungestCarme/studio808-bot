import pytest

from studio808.db import Database, SfidaGiaAperta

GIORNO = 86400
ORA = 1_800_000_000  # un istante qualsiasi per i test


@pytest.fixture
def db():
    d = Database(":memory:")
    yield d
    d.close()


def nuova(db, giorni=7, guild=1, now=ORA, **kw):
    return db.crea_sfida(guild, 55, "Tema", now + giorni * GIORNO, creata_da=9, now=now, **kw)


def test_crea_e_legge_sfida(db):
    sid = nuova(db, premio="Un premio")
    s = db.sfida_aperta(1)
    assert s["id"] == sid and s["tema"] == "Tema" and s["premio"] == "Un premio"
    assert s["stato"] == "aperta" and s["scade_il"] == ORA + 7 * GIORNO
    assert db.sfida_aperta(2) is None


def test_una_sola_sfida_aperta_per_server(db):
    nuova(db)
    with pytest.raises(SfidaGiaAperta):
        nuova(db)
    nuova(db, guild=2)  # un altro server va bene


def test_dopo_la_chiusura_se_ne_puo_creare_un_altra(db):
    sid = nuova(db)
    assert db.chiudi_sfida(sid, now=ORA + 1) is True
    assert db.chiudi_sfida(sid, now=ORA + 2) is False  # già chiusa
    assert db.sfida_aperta(1) is None
    nuova(db)


def test_sfide_scadute(db):
    sid = nuova(db, giorni=1)
    assert db.sfide_scadute(ORA + GIORNO - 1) == []
    assert [r["id"] for r in db.sfide_scadute(ORA + GIORNO)] == [sid]
    db.chiudi_sfida(sid)
    assert db.sfide_scadute(ORA + 5 * GIORNO) == []


def test_promemoria_solo_per_sfide_lunghe(db):
    lunga = nuova(db, giorni=7, guild=1)
    corta = nuova(db, giorni=1, guild=2)
    assert db.sfida_per_id(lunga)["promemoria_il"] == ORA + 6 * GIORNO
    assert db.sfida_per_id(corta)["promemoria_il"] is None
    assert db.sfide_da_ricordare(ORA + 5 * GIORNO) == []
    assert [r["id"] for r in db.sfide_da_ricordare(ORA + 6 * GIORNO)] == [lunga]
    db.segna_promemoria(lunga)
    assert db.sfide_da_ricordare(ORA + 6 * GIORNO) == []


def test_niente_promemoria_se_la_sfida_e_gia_scaduta(db):
    nuova(db, giorni=7)
    assert db.sfide_da_ricordare(ORA + 8 * GIORNO) == []


def test_partecipazioni_e_sostituzione(db):
    sid = nuova(db)
    assert db.salva_partecipazione(sid, 100, 55, 1001, "Primo", ORA) is None
    assert db.salva_partecipazione(sid, 200, 55, 1002, None, ORA + 1) is None
    assert db.numero_partecipanti(sid) == 2
    # lo stesso utente manda un altro beat: il vecchio messaggio viene restituito
    assert db.salva_partecipazione(sid, 100, 55, 1003, "Secondo", ORA + 2) == 1001
    assert db.numero_partecipanti(sid) == 2
    righe = db.partecipazioni(sid)
    assert [r["user_id"] for r in righe] == [200, 100]  # in ordine di arrivo
    assert righe[1]["message_id"] == 1003 and righe[1]["titolo"] == "Secondo"


def test_classifica_vittorie(db):
    for i, (vincitori) in enumerate([[(1, 5)], [(1, 3), (2, 3)], [(2, 9)], [(3, 1)]]):
        sid = nuova(db, now=ORA + i * 10 * GIORNO)
        db.salva_vincitori(sid, vincitori)
        db.chiudi_sfida(sid, now=ORA + i * 10 * GIORNO + 7 * GIORNO)
    righe = [(r["user_id"], r["vittorie"], r["voti"]) for r in db.classifica(1)]
    # utente 2: 2 vittorie e 12 voti; utente 1: 2 vittorie e 8 voti; utente 3: 1 vittoria
    assert righe == [(2, 2, 12), (1, 2, 8), (3, 1, 1)]
    assert db.classifica(1, limite=1)[0]["user_id"] == 2
    assert db.classifica(99) == []


def test_limiti_di_tempo(db):
    assert db.secondi_di_attesa(5, "uscita", 3600, ORA) == 0
    db.segna_uso(5, "uscita", ORA)
    assert db.secondi_di_attesa(5, "uscita", 3600, ORA + 600) == 3000
    assert db.secondi_di_attesa(5, "uscita", 3600, ORA + 3600) == 0
    assert db.secondi_di_attesa(5, "cerco", 3600, ORA + 600) == 0  # un altro comando
    assert db.secondi_di_attesa(6, "uscita", 3600, ORA + 600) == 0  # un altro utente
    db.segna_uso(5, "uscita", ORA + 4000)  # aggiornamento
    assert db.secondi_di_attesa(5, "uscita", 3600, ORA + 4001) == 3599


def test_il_file_si_crea_da_solo(tmp_path):
    percorso = tmp_path / "cartella" / "nuova" / "bot.db"
    d = Database(percorso)
    nuova(d)
    d.close()
    assert percorso.exists()
    d2 = Database(percorso)  # riaprendolo i dati restano
    assert d2.sfida_aperta(1)["tema"] == "Tema"
    d2.close()
