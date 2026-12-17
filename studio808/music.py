"""Funzioni musicali (senza Discord): tempi in ms, scale, accordi, idee per i beat."""

import random
from dataclasses import dataclass

# Note scritte con i diesis, come le mostra FL Studio
NOTE = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
NOMI_TONICA = ["C", "C#/Db", "D", "D#/Eb", "E", "F", "F#/Gb", "G", "G#/Ab", "A", "A#/Bb", "B"]
MODI = ("maggiore", "minore")

_SCALE = {
    "maggiore": (0, 2, 4, 5, 7, 9, 11),
    "minore": (0, 2, 3, 5, 7, 8, 10),
}
_QUALITA = {
    "maggiore": ("", "m", "m", "", "", "m", "dim"),
    "minore": ("m", "dim", "", "m", "m", "", ""),
}
_GRADI = {
    "maggiore": ("I", "ii", "iii", "IV", "V", "vi", "vii°"),
    "minore": ("i", "ii°", "III", "iv", "v", "VI", "VII"),
}
_PROGRESSIONI = {
    "maggiore": [
        ("Pop classica", [0, 4, 5, 3]),
        ("Emotiva", [5, 3, 0, 4]),
        ("Anni '50", [0, 5, 3, 4]),
    ],
    "minore": [
        ("Epica", [0, 5, 2, 6]),
        ("Loop scuro", [0, 6, 5, 6]),
        ("Malinconica", [0, 3, 6, 2]),
    ],
}


def _controlla(tonica: int, modo: str) -> int:
    if modo not in MODI:
        raise ValueError(f"modo sconosciuto: {modo}")
    return tonica % 12


# ----------------------------------------------------------------------------
# Tempi (BPM -> millisecondi)
# ----------------------------------------------------------------------------

DIVISIONI = (1, 2, 4, 8, 16, 32)


def tempi_ms(bpm: float):
    """Per ogni valore di nota: (nome, normale, puntata, terzina) in millisecondi."""
    if bpm <= 0:
        raise ValueError("i BPM devono essere maggiori di zero")
    quarto = 60000.0 / bpm
    righe = []
    for d in DIVISIONI:
        normale = 4 * quarto / d
        righe.append((f"1/{d}", normale, normale * 1.5, normale * 2 / 3))
    return righe


def secondi_battute(bpm: float, battute: int = 1, tempi_per_battuta: int = 4) -> float:
    return 60.0 / bpm * tempi_per_battuta * battute


# ----------------------------------------------------------------------------
# Tonalità, scale, accordi
# ----------------------------------------------------------------------------


def nome_tonalita(tonica: int, modo: str) -> str:
    t = _controlla(tonica, modo)
    return f"{NOMI_TONICA[t]} {modo}"


def note_scala(tonica: int, modo: str):
    t = _controlla(tonica, modo)
    return [NOTE[(t + passo) % 12] for passo in _SCALE[modo]]


def accordi_scala(tonica: int, modo: str):
    """I sette accordi della scala, es. Do maggiore -> C, Dm, Em, F, G, Am, Bdim."""
    note = note_scala(tonica, modo)
    return [nota + q for nota, q in zip(note, _QUALITA[modo])]


def relativa(tonica: int, modo: str):
    t = _controlla(tonica, modo)
    if modo == "maggiore":
        return (t + 9) % 12, "minore"
    return (t + 3) % 12, "maggiore"


def parallela(tonica: int, modo: str):
    t = _controlla(tonica, modo)
    return t, ("minore" if modo == "maggiore" else "maggiore")


def codice_camelot(tonica: int, modo: str) -> str:
    """Codice della ruota Camelot (usata dai DJ per mixare in armonia), es. 8B."""
    t = _controlla(tonica, modo)
    if modo == "minore":
        base, lettera = (t + 3) % 12, "A"
    else:
        base, lettera = t, "B"
    numero = ((7 + (base * 7) % 12) % 12) + 1
    return f"{numero}{lettera}"


_DA_CODICE = {codice_camelot(t, m): (t, m) for t in range(12) for m in MODI}


def tonalita_da_codice(codice: str):
    return _DA_CODICE[codice]


def tonalita_compatibili(tonica: int, modo: str):
    """Tonalità che stanno bene insieme (mix armonico): relativa e le due vicine."""
    codice = codice_camelot(tonica, modo)
    numero, lettera = int(codice[:-1]), codice[-1]
    altra = "A" if lettera == "B" else "B"
    su = numero % 12 + 1
    giu = (numero - 2) % 12 + 1
    risultato = []
    for etichetta, cod in (
        ("Relativa", f"{numero}{altra}"),
        ("Quinta sopra", f"{su}{lettera}"),
        ("Quinta sotto", f"{giu}{lettera}"),
    ):
        t, m = _DA_CODICE[cod]
        risultato.append({"etichetta": etichetta, "codice": cod, "tonica": t, "modo": m, "nome": nome_tonalita(t, m)})
    return risultato


def progressioni(tonica: int, modo: str):
    """Progressioni di accordi pronte: (nome, gradi, accordi)."""
    _controlla(tonica, modo)
    accordi = accordi_scala(tonica, modo)
    gradi = _GRADI[modo]
    risultato = []
    for nome, indici in _PROGRESSIONI[modo]:
        risultato.append((nome, "–".join(gradi[i] for i in indici), " – ".join(accordi[i] for i in indici)))
    return risultato


# Progressioni per genere: (nome, posizioni degli accordi nella scala, 0 = primo grado).
# Sono punti di partenza molto usati, non regole.
_PROGRESSIONI_GENERE = {
    ("trap", "minore"): [
        ("Epica", [0, 5, 2, 6]),
        ("Loop scuro", [0, 6, 5, 6]),
        ("Due soli accordi", [0, 5]),
        ("Discesa drammatica", [0, 6, 5, 4]),
    ],
    ("trap", "maggiore"): [
        ("Melodica luminosa", [0, 4, 5, 3]),
        ("Emo trap", [5, 3, 0, 4]),
        ("Due soli accordi", [0, 5]),
        ("Sognante", [0, 2, 5, 3]),
    ],
    ("hip hop", "minore"): [
        ("Boom bap malinconica", [0, 3, 6, 2]),
        ("Soul notturno", [0, 5, 3, 6]),
        ("Loop classico", [0, 6]),
        ("Nostalgica", [5, 6, 0]),
    ],
    ("hip hop", "maggiore"): [
        ("Jazzy / neo soul", [1, 4, 0, 5]),
        ("Turnaround classico", [0, 5, 1, 4]),
        ("Loop da sample soul", [0, 3]),
        ("Gospel", [0, 3, 0, 4]),
    ],
    ("pop", "minore"): [
        ("Pop in minore", [0, 5, 2, 6]),
        ("Ritornello", [0, 2, 6, 5]),
        ("Drammatica", [0, 3, 5, 4]),
        ("Dance malinconica", [0, 2, 5, 6]),
    ],
    ("pop", "maggiore"): [
        ("Il classico del pop", [0, 4, 5, 3]),
        ("Emotiva", [5, 3, 0, 4]),
        ("Anni '50", [0, 5, 3, 4]),
        ("Ritornello aperto", [3, 0, 4, 5]),
    ],
}

CONSIGLI_GENERE = {
    "trap": "Nella trap l'808 segue la tonica di ogni accordo: un accordo = una nota di basso.",
    "hip hop": "Prova gli accordi con la settima (maj7 / m7) per un suono più soul, e dai un po' di swing al loop.",
    "pop": "Fai cadere le note importanti della melodia sulle note dell'accordo, soprattutto sui tempi forti.",
}


def progressioni_genere(tonica: int, modo: str, genere: str):
    """Progressioni di accordi tipiche di un genere: (nome, gradi, accordi)."""
    _controlla(tonica, modo)
    if (genere, modo) not in _PROGRESSIONI_GENERE:
        raise ValueError(f"genere sconosciuto: {genere}")
    accordi = accordi_scala(tonica, modo)
    gradi = _GRADI[modo]
    return [
        (nome, "–".join(gradi[i] for i in indici), " – ".join(accordi[i] for i in indici))
        for nome, indici in _PROGRESSIONI_GENERE[(genere, modo)]
    ]


# ----------------------------------------------------------------------------
# Idee per i beat
# ----------------------------------------------------------------------------

GENERI = {
    "trap": {"nome": "Trap", "bpm": (130, 160), "modi": ("minore", "minore", "minore", "maggiore")},
    "hip hop": {"nome": "Hip hop", "bpm": (80, 100), "modi": ("minore", "minore", "maggiore")},
    "pop": {"nome": "Pop", "bpm": (95, 125), "modi": ("maggiore", "maggiore", "minore")},
}

UMORI = [
    "scuro e minaccioso",
    "malinconico",
    "sognante",
    "energico da club",
    "nostalgico anni 2000",
    "romantico",
    "aggressivo",
    "rilassato da notte in città",
    "epico da stadio",
    "misterioso",
]

SUONI = [
    "pianoforte",
    "chitarra acustica campionata",
    "pad sintetico ampio",
    "campana (bell)",
    "flauto",
    "archi",
    "vocal chop (voce tagliata)",
    "pluck sintetico",
    "chitarra elettrica con delay",
    "piano elettrico (Rhodes)",
]

VINCOLI = [
    "usa al massimo 4 elementi",
    "niente hi-hat nelle prime 4 battute",
    "un 808 che scivola (glide) almeno una volta",
    "un cambio di groove a metà beat",
    "chiudi con un break di sole percussioni",
    "usa solo suoni registrati da te",
    "una melodia con sole 3 note",
    "un fill ogni 8 battute",
    "campiona un rumore della tua giornata",
    "finisci il loop di 8 battute in 30 minuti",
]

TITOLI_TEMA = [
    "Mezzanotte in città",
    "Neon sotto la pioggia",
    "Estate infinita",
    "Ricordi d'infanzia",
    "Viaggio in autostrada",
    "Sogno lucido",
    "Cuore spezzato",
    "Festa in garage",
    "Anni 2000",
    "Domenica pigra",
    "Skyline al tramonto",
    "Cuffie addosso, stanza buia",
    "Cinema anni '80",
    "Fuga dalla realtà",
    "Piove nel mio quartiere",
    "Prima del concerto",
    "Giungla di cemento",
    "Luna piena",
    "Amore a distanza",
    "Ultimo giro in macchina",
    "Centro commerciale alle 3 di notte",
    "Videogioco retro",
    "Notte in discoteca",
    "Mattina d'inverno",
    "Lettera mai spedita",
    "Fuoco e ghiaccio",
    "Spiaggia deserta",
    "Metropolitana alle 6",
    "Nostalgia di casa",
    "Cielo stellato",
]


@dataclass(frozen=True)
class Idea:
    genere: str
    bpm: int
    tonica: int
    modo: str
    umore: str
    suono: str
    vincolo: str
    mezzo_tempo: int = 0  # 0 = non serve

    @property
    def tonalita(self) -> str:
        return nome_tonalita(self.tonica, self.modo)


def genera_idea(genere=None, rng=None) -> Idea:
    """Idea casuale per un beat. genere: 'trap', 'hip hop', 'pop' o None (a sorpresa)."""
    rng = rng or random.Random()
    chiave = genere if genere in GENERI else rng.choice(list(GENERI))
    cfg = GENERI[chiave]
    bpm = rng.randint(*cfg["bpm"])
    return Idea(
        genere=cfg["nome"],
        bpm=bpm,
        tonica=rng.randrange(12),
        modo=rng.choice(cfg["modi"]),
        umore=rng.choice(UMORI),
        suono=rng.choice(SUONI),
        vincolo=rng.choice(VINCOLI),
        mezzo_tempo=bpm // 2 if chiave == "trap" else 0,
    )


def tema_casuale(rng=None):
    """Titolo e spunti per una sfida, se lo staff non vuole sceglierli a mano."""
    rng = rng or random.Random()
    titolo = rng.choice(TITOLI_TEMA)
    idea = genera_idea(None, rng)
    dettagli = (
        f"Spunti facoltativi: {idea.bpm} BPM · {idea.tonalita} · atmosfera {idea.umore}.\n"
        f"Extra per i coraggiosi: {idea.vincolo}."
    )
    return titolo, dettagli
