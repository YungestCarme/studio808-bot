"""Prova i calcoli per i producer: 808, volumi di streaming, split e ora in Italia."""

from datetime import datetime, timezone
from decimal import Decimal

import pytest

from studio808 import calcoli, music


def utc(*args):
    return datetime(*args, tzinfo=timezone.utc).timestamp()


# ------------------------------------------------------------------ 808


def test_frequenze_note_note():
    la4 = calcoli.frequenza_midi(calcoli.midi_da_nota(9, 4))
    assert la4 == pytest.approx(440.0)
    assert calcoli.midi_da_nota(0, 4) == 60  # Do centrale
    assert calcoli.frequenza_midi(60) == pytest.approx(261.626, abs=0.001)
    assert calcoli.frequenza_midi(calcoli.midi_da_nota(5, 1)) == pytest.approx(43.654, abs=0.001)  # F1
    assert calcoli.frequenza_midi(calcoli.midi_da_nota(4, 1)) == pytest.approx(41.203, abs=0.001)  # E1
    assert calcoli.frequenza_midi(calcoli.midi_da_nota(9, 0)) == pytest.approx(27.5)  # A0, la nota più bassa del piano


def test_ottave_scientifica_e_fl_studio():
    assert calcoli.etichetta_scientifica(60) == "C4"
    assert calcoli.etichetta_fl(60) == "C5"  # FL Studio chiama C5 il Do centrale
    assert calcoli.etichetta_scientifica(29) == "F1" and calcoli.etichetta_fl(29) == "F2"
    assert calcoli.etichetta_scientifica(61) == "C#4" and calcoli.etichetta_fl(61) == "C#5"


def test_zone_808():
    assert calcoli.zona_808(25)[0] == "🔇"
    assert calcoli.zona_808(30)[0] == "⚠️" and calcoli.zona_808(39.9)[0] == "⚠️"
    assert calcoli.zona_808(40)[0] == "✅" and calcoli.zona_808(60)[0] == "✅"
    assert calcoli.zona_808(60.1)[0] == "🟡" and calcoli.zona_808(100)[0] == "🟡"
    assert calcoli.zona_808(100.1)[0] == "🔼"


def test_tabella_808_di_ogni_nota():
    for nota in range(12):
        righe = calcoli.tabella_808(nota)
        assert [r.hz for r in righe] == sorted(r.hz for r in righe)
        assert all(r.hz == pytest.approx(righe[0].hz * 2 ** i) for i, r in enumerate(righe))
        testo = calcoli.consiglio_808(righe)
        assert testo and "FL Studio" in testo or "piano roll" in testo
    f = calcoli.tabella_808(5)
    assert [r.scientifica for r in f] == ["F0", "F1", "F2", "F3"]
    assert [r.fl for r in f] == ["F1", "F2", "F3", "F4"]
    assert "**F1** (43,65 Hz)" in calcoli.consiglio_808(f) and "**F2**" in calcoli.consiglio_808(f)


def test_consiglio_quando_nessuna_ottava_e_ideale():
    testo = calcoli.consiglio_808(calcoli.tabella_808(0))  # Do: C1 = 32,7 Hz, C2 = 65,4 Hz
    assert "nessuna ottava" in testo and "C1" in testo and "C2" in testo
    testo = calcoli.consiglio_808(calcoli.tabella_808(11))  # Si
    assert "B0" in testo and "B1" in testo


# ------------------------------------------------------------- loudness


def test_target_delle_piattaforme():
    per_nome = {p.nome: p for p in calcoli.PIATTAFORME}
    assert per_nome["Spotify"].target == -14 and per_nome["Spotify"].ufficiale
    assert per_nome["Apple Music"].target == -16 and not per_nome["Apple Music"].ufficiale
    assert per_nome["YouTube"].alza is False
    assert per_nome["SoundCloud"].ufficiale
    assert len({p.nome for p in calcoli.PIATTAFORME}) == len(calcoli.PIATTAFORME)


def test_esito_del_loudness():
    spotify = calcoli.PIATTAFORME[0]
    youtube = next(p for p in calcoli.PIATTAFORME if p.nome == "YouTube")
    tidal = next(p for p in calcoli.PIATTAFORME if p.nome == "Tidal")
    assert calcoli.esito_loudness(spotify, -9.0) == (-5.0, "abbassato")
    assert calcoli.esito_loudness(spotify, -14.0) == (0.0, "giusto così")
    assert calcoli.esito_loudness(spotify, -20.0) == (6.0, "alzato (se c'è margine)")
    assert calcoli.esito_loudness(youtube, -20.0) == (0.0, "non alzato")
    assert calcoli.esito_loudness(tidal, -20.0) == (6.0, "forse alzato")


def test_righe_del_loudness_hanno_la_virgola():
    assert "-5,0 dB" in calcoli.riga_esito(calcoli.PIATTAFORME[0], -9.0)
    assert "+6,0 dB" in calcoli.riga_esito(calcoli.PIATTAFORME[0], -20.0)
    assert "0 dB" in calcoli.riga_esito(calcoli.PIATTAFORME[0], -14.0)


def test_consigli_loudness_per_ogni_zona():
    testi = {calcoli.consiglio_loudness(x) for x in (-5, -10, -14, -18, -30)}
    assert len(testi) == 5


# ---------------------------------------------------------------- split


def test_formato_euro():
    assert calcoli.formatta_euro(0) == "0,00 €"
    assert calcoli.formatta_euro(5) == "0,05 €"
    assert calcoli.formatta_euro(123456) == "1.234,56 €"
    assert calcoli.formatta_euro(100000) == "1.000,00 €"
    assert calcoli.formatta_euro(123456789012) == "1.234.567.890,12 €"


def test_in_centesimi_senza_errori_di_float():
    assert calcoli.in_centesimi(10.10) == 1010
    assert calcoli.in_centesimi(0.07) == 7
    assert calcoli.in_centesimi(1234.565) == 123457  # .5 si arrotonda per eccesso
    assert calcoli.in_centesimi(1000) == 100000


def test_la_somma_delle_parti_fa_sempre_il_totale():
    for totale in (1, 2, 3, 100, 9999, 100001, 123456789):
        for percentuali in ([50, 50], [33.33, 33.33, 33.34], [40, 30, 20, 10], [33.33, 33.33, 33.33], [0.01, 99.99], [70, 30]):
            parti = calcoli.ripartisci(totale, percentuali)
            assert sum(parti) == totale and all(p >= 0 for p in parti)


def test_i_centesimi_avanzati_vanno_a_chi_ha_il_resto_piu_grande():
    # 1 centesimo diviso in tre: lo prende il primo (a pari resto vince chi viene prima)
    assert calcoli.ripartisci(1, [Decimal("33.33"), Decimal("33.33"), Decimal("33.34")]) == [0, 0, 1]
    assert calcoli.ripartisci(100, [1, 1, 1]) == [34, 33, 33]
    assert calcoli.ripartisci(1000, [50, 25, 25]) == [500, 250, 250]


def test_calcola_split_normale():
    r = calcoli.calcola_split(1000, {"producer": 50, "autore": 25, "cantante": 25, "altri": None})
    assert [(n, c) for n, _, c in r] == [("producer", 50000), ("autore", 25000), ("cantante", 25000)]
    assert [str(p) for _, p, _ in r] == ["50", "25", "25"]


def test_calcola_split_con_tolleranza_di_un_centesimo():
    r = calcoli.calcola_split(100, {"a": 33.33, "b": 33.33, "c": 33.33})  # 99,99%
    assert sum(c for _, _, c in r) == 10000


@pytest.mark.parametrize("quote", [{}, {"a": None, "b": 0}, {"a": 40, "b": 40}, {"a": 60, "b": 50}, {"a": 99.9}])
def test_split_non_valido(quote):
    with pytest.raises(calcoli.SplitNonValido):
        calcoli.calcola_split(100, quote)


def test_percentuale_testo():
    assert calcoli.percentuale_testo(Decimal("50")) == "50"
    assert calcoli.percentuale_testo(Decimal("33.30")) == "33,3"
    assert calcoli.percentuale_testo(Decimal("100")) == "100"
    assert calcoli.percentuale_testo(Decimal("0.5")) == "0,5"


# ------------------------------------------------------------- ora Roma


def test_ora_in_italia_inverno_ed_estate():
    assert calcoli.ora_roma(utc(2026, 12, 16, 15, 0)) == datetime(2026, 12, 16, 16, 0)  # CET = UTC+1
    assert calcoli.ora_roma(utc(2026, 7, 1, 12, 0)) == datetime(2026, 7, 1, 14, 0)  # CEST = UTC+2


def test_cambio_dell_ora_legale_2026():
    # l'ultima domenica di marzo 2026 è il 29: alle 01:00 UTC si passa all'ora legale
    assert calcoli.ora_roma(utc(2026, 3, 29, 0, 59)) == datetime(2026, 3, 29, 1, 59)
    assert calcoli.ora_roma(utc(2026, 3, 29, 1, 0)) == datetime(2026, 3, 29, 3, 0)
    # l'ultima domenica di ottobre è il 25: alle 01:00 UTC si torna all'ora solare
    assert calcoli.ora_roma(utc(2026, 10, 25, 0, 59)) == datetime(2026, 10, 25, 2, 59)
    assert calcoli.ora_roma(utc(2026, 10, 25, 1, 0)) == datetime(2026, 10, 25, 2, 0)


def test_cambio_ora_in_altri_anni():
    # 2025: 30 marzo e 26 ottobre · 2027: 28 marzo e 31 ottobre
    assert calcoli.ora_roma(utc(2025, 3, 30, 1, 0)).hour == 3
    assert calcoli.ora_roma(utc(2025, 10, 26, 1, 0)).hour == 2
    assert calcoli.ora_roma(utc(2027, 3, 28, 1, 0)).hour == 3
    assert calcoli.ora_roma(utc(2027, 10, 31, 1, 0)).hour == 2


def test_ora_roma_cambia_giorno_a_mezzanotte_italiana():
    assert calcoli.ora_roma(utc(2026, 12, 16, 23, 30)).date().isoformat() == "2026-12-17"
    assert calcoli.ora_roma(utc(2026, 7, 16, 21, 59)).date().isoformat() == "2026-07-16"
    assert calcoli.ora_roma(utc(2026, 7, 16, 22, 0)).date().isoformat() == "2026-07-17"


def test_hz_testo():
    assert calcoli.hz_testo(43.654) == "43,65" and calcoli.hz_testo(174.614) == "174,6"


def test_progressioni_per_genere():
    for genere in ("trap", "hip hop", "pop"):
        for modo in music.MODI:
            for t in range(12):
                p = music.progressioni_genere(t, modo, genere)
                assert 3 <= len(p) <= 4 and len({x[0] for x in p}) == len(p)
                for nome, gradi, accordi in p:
                    assert len(gradi.split("–")) == len(accordi.split(" – ")) >= 2
    assert music.progressioni_genere(9, "minore", "trap")[0] == ("Epica", "i–VI–III–VII", "Am – F – C – G")
    assert music.progressioni_genere(0, "maggiore", "pop")[0] == ("Il classico del pop", "I–V–vi–IV", "C – G – Am – F")
    with pytest.raises(ValueError):
        music.progressioni_genere(0, "minore", "jazz")
    assert set(music.CONSIGLI_GENERE) == {"trap", "hip hop", "pop"}
