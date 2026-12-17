import random

import pytest

from studio808 import music


def test_tempi_a_140_bpm():
    righe = {nome: (n, p, t) for nome, n, p, t in music.tempi_ms(140)}
    assert righe["1/4"][0] == pytest.approx(428.571, abs=0.001)
    assert righe["1/8"][0] == pytest.approx(214.286, abs=0.001)
    assert righe["1/16"][0] == pytest.approx(107.143, abs=0.001)
    assert righe["1/4"][1] == pytest.approx(642.857, abs=0.001)  # puntata = x1.5
    assert righe["1/8"][2] == pytest.approx(142.857, abs=0.001)  # terzina = x2/3
    assert righe["1/1"][0] == pytest.approx(4 * 428.571, abs=0.01)


def test_tempi_bpm_non_validi():
    with pytest.raises(ValueError):
        music.tempi_ms(0)


def test_durata_battute():
    assert music.secondi_battute(120, 1) == pytest.approx(2.0)
    assert music.secondi_battute(120, 4) == pytest.approx(8.0)


def test_do_maggiore():
    assert music.note_scala(0, "maggiore") == ["C", "D", "E", "F", "G", "A", "B"]
    assert music.accordi_scala(0, "maggiore") == ["C", "Dm", "Em", "F", "G", "Am", "Bdim"]
    assert music.codice_camelot(0, "maggiore") == "8B"
    assert music.relativa(0, "maggiore") == (9, "minore")
    assert music.parallela(0, "maggiore") == (0, "minore")


def test_la_minore():
    assert music.note_scala(9, "minore") == ["A", "B", "C", "D", "E", "F", "G"]
    assert music.accordi_scala(9, "minore") == ["Am", "Bdim", "C", "Dm", "Em", "F", "G"]
    assert music.codice_camelot(9, "minore") == "8A"
    assert music.relativa(9, "minore") == (0, "maggiore")


def test_do_diesis_minore_con_i_diesis():
    assert music.note_scala(1, "minore") == ["C#", "D#", "E", "F#", "G#", "A", "B"]
    assert music.nome_tonalita(1, "minore") == "C#/Db minore"
    assert music.codice_camelot(1, "minore") == "12A"


def test_ruota_camelot_completa():
    # Valori noti della ruota Camelot
    attesi_maggiori = {0: "8B", 7: "9B", 2: "10B", 9: "11B", 4: "12B", 11: "1B", 6: "2B", 1: "3B", 8: "4B", 3: "5B", 10: "6B", 5: "7B"}
    for tonica, codice in attesi_maggiori.items():
        assert music.codice_camelot(tonica, "maggiore") == codice
    attesi_minori = {9: "8A", 4: "9A", 11: "10A", 6: "11A", 1: "12A", 8: "1A", 3: "2A", 10: "3A", 5: "4A", 0: "5A", 7: "6A", 2: "7A"}
    for tonica, codice in attesi_minori.items():
        assert music.codice_camelot(tonica, "minore") == codice
    # i 24 codici sono tutti diversi
    codici = {music.codice_camelot(t, m) for t in range(12) for m in music.MODI}
    assert len(codici) == 24


def test_tonalita_compatibili():
    vicine = {c["etichetta"]: c for c in music.tonalita_compatibili(0, "maggiore")}
    assert vicine["Relativa"]["codice"] == "8A" and vicine["Relativa"]["tonica"] == 9
    assert vicine["Quinta sopra"]["codice"] == "9B" and vicine["Quinta sopra"]["tonica"] == 7  # G
    assert vicine["Quinta sotto"]["codice"] == "7B" and vicine["Quinta sotto"]["tonica"] == 5  # F


def test_compatibili_con_giro_della_ruota():
    # 12B (E maggiore) -> sopra torna a 1B, sotto 11B; 1A -> sotto 12A
    sopra = {c["etichetta"]: c["codice"] for c in music.tonalita_compatibili(4, "maggiore")}
    assert sopra["Quinta sopra"] == "1B" and sopra["Quinta sotto"] == "11B"
    sotto = {c["etichetta"]: c["codice"] for c in music.tonalita_compatibili(8, "minore")}  # 1A
    assert sotto["Quinta sotto"] == "12A" and sotto["Quinta sopra"] == "2A"


def test_progressioni():
    prog = {nome: (gradi, accordi) for nome, gradi, accordi in music.progressioni(0, "maggiore")}
    assert prog["Pop classica"] == ("I–V–vi–IV", "C – G – Am – F")
    prog = {nome: (gradi, accordi) for nome, gradi, accordi in music.progressioni(9, "minore")}
    assert prog["Loop scuro"] == ("i–VII–VI–VII", "Am – G – F – G")
    assert prog["Epica"] == ("i–VI–III–VII", "Am – F – C – G")


def test_modo_sbagliato():
    with pytest.raises(ValueError):
        music.note_scala(0, "dorico")


def test_idea_rispetta_il_genere():
    rng = random.Random(1)
    for _ in range(200):
        idea = music.genera_idea("trap", rng)
        assert idea.genere == "Trap" and 130 <= idea.bpm <= 160
        assert idea.mezzo_tempo == idea.bpm // 2
        idea = music.genera_idea("hip hop", rng)
        assert 80 <= idea.bpm <= 100 and idea.mezzo_tempo == 0
        idea = music.genera_idea("pop", rng)
        assert 95 <= idea.bpm <= 125
        idea = music.genera_idea(None, rng)
        assert idea.genere in {"Trap", "Hip hop", "Pop"}
        assert 0 <= idea.tonica < 12 and idea.modo in music.MODI


def test_idea_ripetibile_con_lo_stesso_seme():
    assert music.genera_idea(None, random.Random(7)) == music.genera_idea(None, random.Random(7))


def test_tema_casuale():
    titolo, dettagli = music.tema_casuale(random.Random(3))
    assert titolo in music.TITOLI_TEMA
    assert "BPM" in dettagli and len(titolo) <= 100 and len(dettagli) < 400
