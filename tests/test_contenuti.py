"""Controlla che domande, quiz e nomi siano fatti bene (nessun errore di battitura nei dati)."""

import random

from studio808 import music
from studio808.contenuti import DOMANDE_GIORNO, QUIZ, STILI_NOME, genera_nomi, scegli_indice


def test_scegli_indice_non_ripete_finche_ce_ne_sono_di_nuovi():
    rng = random.Random(1)
    usati = []
    visti = []
    for _ in range(10):
        i, usati = scegli_indice(10, usati, rng)
        visti.append(i)
    assert sorted(visti) == list(range(10))
    # finiti tutti, si ricomincia da capo e il primo nuovo è l'unico usato
    i, usati = scegli_indice(10, usati, rng)
    assert usati == [i]


def test_scegli_indice_ignora_dati_rovinati():
    i, usati = scegli_indice(3, ["x", 99, -1, None, 1], random.Random(0))
    assert i in (0, 2) and usati == [1, i]
    i, usati = scegli_indice(3, [0, 1, 2], random.Random(0))
    assert usati == [i]


def test_domande_del_giorno():
    assert len(DOMANDE_GIORNO) >= 50
    testi = [d.testo for d in DOMANDE_GIORNO]
    assert len(set(testi)) == len(testi), "domande ripetute"
    for d in DOMANDE_GIORNO:
        assert 10 <= len(d.testo) <= 200 and d.testo == d.testo.strip() and ("?" in d.testo or "!" in d.testo)
        assert len(d.scelte) in (0, 2)
        assert all(1 <= len(s) <= 40 for s in d.scelte)
    assert sum(1 for d in DOMANDE_GIORNO if d.scelte) >= 10


def test_quiz_ben_formati():
    assert len(QUIZ) >= 40
    domande = [q.domanda for q in QUIZ]
    assert len(set(domande)) == len(domande), "quiz ripetuti"
    categorie = {q.categoria for q in QUIZ}
    assert len(categorie) == 3
    for q in QUIZ:
        assert len(q.opzioni) == 4 and len(set(q.opzioni)) == 4, q.domanda
        assert all(1 <= len(o) <= 110 for o in q.opzioni), q.domanda
        assert 10 <= len(q.domanda) <= 200 and 10 <= len(q.spiegazione) <= 300, q.domanda
        assert q.domanda.endswith(("?", "...")) , q.domanda
    # ogni categoria ha un po' di domande
    for c in categorie:
        assert sum(1 for q in QUIZ if q.categoria == c) >= 9


def test_le_risposte_numeriche_del_quiz_sono_giuste():
    """Ricalcolo con le funzioni del bot i quiz che si possono calcolare."""
    per_domanda = {q.domanda: q for q in QUIZ}
    q = per_domanda["Quanto dura una battuta in 4/4 a 120 BPM?"]
    assert q.opzioni[0] == f"{music.secondi_battute(120, 1):.0f} secondi"
    q = per_domanda["A 140 BPM, quanto dura circa un quarto (1/4)?"]
    quarto = next(n for nome, n, _, _ in music.tempi_ms(140) if nome == "1/4")
    assert q.opzioni[0] == f"{quarto:.0f} ms"
    ottavo = next(n for nome, n, _, _ in music.tempi_ms(140) if nome == "1/8")
    assert f"{ottavo:.0f} ms" in q.opzioni[1:]
    q = per_domanda["Quanti semitoni ci sono in un'ottava?"]
    assert q.opzioni[0] == str(len(music.NOTE))
    q = per_domanda["Quante note diverse ha una scala maggiore (senza ripetere la prima in cima)?"]
    assert q.opzioni[0] == str(len(music.note_scala(0, "maggiore")))
    q = per_domanda["Qual è la relativa minore di Do maggiore?"]
    tonica, modo = music.relativa(0, "maggiore")
    assert modo == "minore" and music.NOTE[tonica] == "A" and q.opzioni[0] == "La minore"
    q = per_domanda["Quali note formano l'accordo di Do maggiore?"]
    assert music.accordi_scala(0, "maggiore")[0] == "C" and q.opzioni[0] == "Do – Mi – Sol"
    q = per_domanda["Qual è il quinto grado (la dominante) della scala di Do maggiore?"]
    assert music.note_scala(0, "maggiore")[4] == "G" and q.opzioni[0] == "Sol"


def test_nomi_d_arte_per_ogni_stile():
    rng = random.Random(7)
    for stile, cfg in STILI_NOME.items():
        assert cfg["etichetta"] and len(cfg["parole"]) >= 12 and len(set(cfg["parole"])) == len(cfg["parole"])
        for _ in range(30):
            nomi = genera_nomi(stile, rng=rng)
            assert len(nomi) == 6 and len({n.lower() for n in nomi}) == 6
            assert all(2 <= len(n) <= 40 and "{" not in n and "}" not in n for n in nomi)


def test_nomi_d_arte_con_la_tua_parola():
    for stile in STILI_NOME:
        for _ in range(20):
            nomi = genera_nomi(stile, "Carmelo")
            assert nomi and all("Carmelo" in n for n in nomi)
    # parola troppo lunga: viene accorciata
    lungo = genera_nomi("trap", "x" * 50)
    assert all(len(n) < 60 and "x" * 21 not in n for n in lungo)
    # parola vuota o solo spazi: come se non ci fosse
    assert genera_nomi("pop", "   ")


def test_nomi_d_arte_non_usano_nomi_di_artisti_famosi():
    vietati = {"baby", "thug", "uzi", "yachty", "cudi", "wayne", "nas", "sean", "keem", "tecca", "durk", "keef", "peep", "pump", "omar", "diablo", "gang"}
    for cfg in STILI_NOME.values():
        voci = [v.lower() for v in cfg["prefissi"] + cfg["parole"] + cfg["suffissi"]]
        assert not vietati & set(voci)
