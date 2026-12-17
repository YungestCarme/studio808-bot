"""Prova le nuove tabelle: impostazioni, profili, voti del feedback e quiz."""

import pytest

from studio808.db import Database


@pytest.fixture
def db():
    d = Database(":memory:")
    yield d
    d.close()


def test_impostazioni(db):
    assert db.leggi_impostazione("x") is None and db.leggi_impostazione("x", "boh") == "boh"
    db.scrivi_impostazione("x", 5)
    assert db.leggi_impostazione("x") == "5"
    db.scrivi_impostazione("x", "sei")
    assert db.leggi_impostazione("x") == "sei"
    db.cancella_impostazione("x")
    assert db.leggi_impostazione("x") is None


def test_liste_di_numeri(db):
    assert db.leggi_lista("l") == []
    db.scrivi_lista("l", [3, 1, 2])
    assert db.leggi_lista("l") == [3, 1, 2]
    db.scrivi_impostazione("l", "non è json")
    assert db.leggi_lista("l") == []
    db.scrivi_impostazione("l", '{"a": 1}')
    assert db.leggi_lista("l") == []
    db.scrivi_impostazione("l", '[1, "due", 3]')
    assert db.leggi_lista("l") == [1, 3]


def test_profili(db):
    assert db.profilo(1) is None and db.elimina_profilo(1) is False
    db.salva_profilo(1, "DJ Carmen", "Producer", "trap", "FL Studio", "https://x.it", now=100)
    p = db.profilo(1)
    assert (p["nome"], p["ruolo"], p["generi"], p["strumenti"], p["link"], p["aggiornato_il"]) == (
        "DJ Carmen", "Producer", "trap", "FL Studio", "https://x.it", 100)
    db.salva_profilo(1, "Carmen", "Cantante", now=200)
    p = db.profilo(1)
    assert p["nome"] == "Carmen" and p["generi"] == "" and p["aggiornato_il"] == 200
    assert db.profilo(2) is None
    assert db.elimina_profilo(1) is True and db.profilo(1) is None


def test_voti_del_feedback(db):
    db.crea_feedback(500, 9, 1, "Il mio beat", now=10)
    assert db.feedback(500)["titolo"] == "Il mio beat" and db.feedback(501) is None
    assert db.voti_feedback(500) == {}
    assert db.vota_feedback(500, 2, "fuoco") == "fuoco"
    assert db.vota_feedback(500, 3, "fuoco") == "fuoco"
    assert db.vota_feedback(500, 4, "lavoro") == "lavoro"
    assert db.voti_feedback(500) == {"fuoco": 2, "lavoro": 1}
    # cambio idea: il voto si sposta
    assert db.vota_feedback(500, 2, "cuore") == "cuore"
    assert db.voti_feedback(500) == {"fuoco": 1, "lavoro": 1, "cuore": 1}
    # stesso pulsante due volte: ritiro il voto
    assert db.vota_feedback(500, 2, "cuore") is None
    assert db.voti_feedback(500) == {"fuoco": 1, "lavoro": 1}
    # i voti di un post non finiscono in un altro
    assert db.voti_feedback(999) == {}


def test_quiz_una_risposta_a_testa(db):
    db.crea_quiz(700, 9, 3, [2, 0, 1, 3], scade_il=1000, creato_da=5)
    assert db.quiz(700)["domanda_idx"] == 3 and db.quiz(700)["chiuso"] == 0
    assert db.quiz_aperto_nel_canale(9)["message_id"] == 700
    assert db.quiz_aperto_nel_canale(8) is None
    assert db.rispondi_quiz(700, 1, 2, now=900) is True
    assert db.rispondi_quiz(700, 1, 0, now=901) is False  # la prima risposta è quella che conta
    assert db.rispondi_quiz(700, 2, 1, now=902) is True
    assert [(r["user_id"], r["scelta"]) for r in db.risposte_quiz(700)] == [(1, 2), (2, 1)]


def test_quiz_scaduti_e_chiusura_una_volta_sola(db):
    db.crea_quiz(700, 9, 0, [0, 1, 2, 3], scade_il=1000)
    db.crea_quiz(701, 8, 0, [0, 1, 2, 3], scade_il=2000)
    assert [q["message_id"] for q in db.quiz_scaduti(now=999)] == []
    assert [q["message_id"] for q in db.quiz_scaduti(now=1000)] == [700]
    assert [q["message_id"] for q in db.quiz_scaduti(now=5000)] == [700, 701]
    assert db.chiudi_quiz(700) is True and db.chiudi_quiz(700) is False
    assert [q["message_id"] for q in db.quiz_scaduti(now=5000)] == [701]
    assert db.quiz_aperto_nel_canale(9) is None  # chiuso: si può lanciarne un altro


def test_punteggi_e_classifica_del_quiz(db):
    assert db.classifica_quiz() == []
    db.assegna_punti_quiz([(1, 2, True), (2, 1, True), (3, 0, False)])
    db.assegna_punti_quiz([(1, 0, False), (3, 2, True)])
    righe = {r["user_id"]: (r["punti"], r["giuste"], r["giocate"]) for r in db.classifica_quiz()}
    assert righe == {1: (2, 1, 2), 2: (1, 1, 1), 3: (2, 1, 2)}
    # a pari punti e pari giuste conta chi ha giocato meno, poi l'id
    ordine = [r["user_id"] for r in db.classifica_quiz()]
    assert ordine == [1, 3, 2]
    assert len(db.classifica_quiz(limite=2)) == 2
    assert db.punteggio_quiz(2)["punti"] == 1 and db.punteggio_quiz(99) is None


def test_i_vecchi_database_ricevono_le_nuove_tabelle(tmp_path):
    """Un archivio creato dalla versione 1.0 si aggiorna da solo aprendolo con la nuova."""
    import sqlite3

    percorso = tmp_path / "vecchio.db"
    conn = sqlite3.connect(percorso)
    conn.executescript(
        "CREATE TABLE limiti (user_id INTEGER NOT NULL, tipo TEXT NOT NULL, ultimo INTEGER NOT NULL, PRIMARY KEY (user_id, tipo));"
        "INSERT INTO limiti VALUES (1, 'cerco', 50);"
    )
    conn.commit()
    conn.close()
    d = Database(percorso)
    d.salva_profilo(1, "Nome")
    assert d.profilo(1)["nome"] == "Nome"
    assert d.secondi_di_attesa(1, "cerco", 100, now=60) == 90  # i dati di prima ci sono ancora
    d.close()
