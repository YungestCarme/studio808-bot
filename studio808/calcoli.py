"""Calcoli per i producer, senza Discord dentro: 808, volumi di streaming, ripartizione dei guadagni, ora in Italia."""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import ROUND_FLOOR, ROUND_HALF_UP, Decimal

from .logic import decimale
from .music import NOTE

# ----------------------------------------------------------------------------
# 808: da nota a frequenza
# ----------------------------------------------------------------------------

LA4_HZ = 440.0


def midi_da_nota(nota: int, ottava: int) -> int:
    """Numero MIDI di una nota. Ottava in notazione scientifica: il Do centrale è C4 = 60."""
    return 12 * (ottava + 1) + (nota % 12)


def frequenza_midi(midi: int) -> float:
    return LA4_HZ * 2 ** ((midi - 69) / 12)


def etichetta_scientifica(midi: int) -> str:
    """Nome della nota come lo scrivono di solito i musicisti (Do centrale = C4)."""
    return f"{NOTE[midi % 12]}{midi // 12 - 1}"


def etichetta_fl(midi: int) -> str:
    """Nome della nota nel piano roll di FL Studio, che chiama C5 il Do centrale (un'ottava più su)."""
    return f"{NOTE[midi % 12]}{midi // 12}"


ZONE_808 = {
    "troppo_basso": ("🔇", "troppo basso: su quasi tutti gli impianti sparisce"),
    "profondo": ("⚠️", "molto profondo: serve saturazione per farlo sentire"),
    "ideale": ("✅", "zona ideale per un 808"),
    "alto": ("🟡", "808 alto: si sente bene anche su casse piccole"),
    "oltre": ("🔼", "oltre il range tipico (qui è più un basso)"),
}

LEGENDA_808 = (
    "✅ zona ideale (circa 40–60 Hz)\n"
    "⚠️ molto profondo (30–40 Hz): aggiungi saturazione\n"
    "🟡 più alto (60–100 Hz) · 🔇 sotto i 30 Hz · 🔼 oltre i 100 Hz"
)


def zona_808(hz: float):
    """(emoji, spiegazione) per una frequenza."""
    if hz < 30:
        return ZONE_808["troppo_basso"]
    if hz < 40:
        return ZONE_808["profondo"]
    if hz <= 60:
        return ZONE_808["ideale"]
    if hz <= 100:
        return ZONE_808["alto"]
    return ZONE_808["oltre"]


@dataclass(frozen=True)
class Nota808:
    midi: int
    hz: float
    scientifica: str
    fl: str
    emoji: str
    zona: str


def tabella_808(nota: int, ottave=(0, 1, 2, 3)):
    """Una nota in più ottave: nome, frequenza e se è adatta a un 808."""
    righe = []
    for ottava in ottave:
        midi = midi_da_nota(nota, ottava)
        hz = frequenza_midi(midi)
        emoji, zona = zona_808(hz)
        righe.append(Nota808(midi, hz, etichetta_scientifica(midi), etichetta_fl(midi), emoji, zona))
    return righe


def consiglio_808(righe) -> str:
    """Una frase su quale ottava scegliere per quella nota (testo con grassetti Discord)."""
    ideali = [r for r in righe if r.emoji == ZONE_808["ideale"][0]]
    if ideali:
        r = ideali[0]
        return (
            f"La scelta classica per un 808 è **{r.scientifica}** ({hz_testo(r.hz)} Hz): "
            f"nel piano roll di FL Studio la trovi come **{r.fl}**."
        )
    profonda = next((r for r in righe if r.emoji == ZONE_808["profondo"][0]), None)
    alta = next((r for r in righe if r.emoji == ZONE_808["alto"][0]), None)
    scelte = []
    if profonda:
        scelte.append(
            f"**{profonda.scientifica}** ({hz_testo(profonda.hz)} Hz, in FL Studio **{profonda.fl}**) è molto profonda: "
            "serve saturazione per farla sentire"
        )
    if alta:
        scelte.append(
            f"**{alta.scientifica}** ({hz_testo(alta.hz)} Hz, in FL Studio **{alta.fl}**) è più alta ma si sente meglio"
        )
    return "Per questa nota nessuna ottava cade nella zona ideale: " + "; ".join(scelte) + "."


# ----------------------------------------------------------------------------
# Volume (loudness) sulle piattaforme di streaming
# ----------------------------------------------------------------------------


@dataclass(frozen=True)
class Piattaforma:
    nome: str
    target: float  # LUFS integrati a cui la piattaforma porta i brani
    ufficiale: bool  # True se il valore lo dichiara la piattaforma stessa
    alza: object  # True: alza anche i brani piano · False: li abbassa soltanto · None: non dichiarato


# Spotify e SoundCloud pubblicano il valore. Per le altre sono misure e stime del settore
# (Apple Music: -16 riportato dal settore, YouTube: abbassa soltanto, Tidal e Amazon: circa -14, Deezer: circa -15).
PIATTAFORME = (
    Piattaforma("Spotify", -14.0, True, True),
    Piattaforma("Apple Music", -16.0, False, True),
    Piattaforma("YouTube", -14.0, False, False),
    Piattaforma("Tidal", -14.0, False, None),
    Piattaforma("Amazon Music", -14.0, False, None),
    Piattaforma("Deezer", -15.0, False, None),
    Piattaforma("SoundCloud", -14.0, True, None),
)

PICCO_CONSIGLIATO = -1.0  # dBTP
PICCO_SE_FORTE = -2.0  # dBTP, se il master è più forte di -14 LUFS (consiglio ufficiale di Spotify e SoundCloud)


def esito_loudness(piattaforma: Piattaforma, lufs: float):
    """Cosa fa la piattaforma a un master di `lufs`: (differenza in dB, descrizione breve)."""
    differenza = round(piattaforma.target - lufs, 1)
    if abs(differenza) < 0.1:
        return 0.0, "giusto così"
    if differenza < 0:
        return differenza, "abbassato"
    if piattaforma.alza is False:
        return 0.0, "non alzato"
    if piattaforma.alza is None:
        return differenza, "forse alzato"
    return differenza, "alzato (se c'è margine)"


def riga_esito(piattaforma: Piattaforma, lufs: float) -> str:
    differenza, testo = esito_loudness(piattaforma, lufs)
    if differenza == 0.0:
        valore = "0 dB"
    else:
        valore = f"{differenza:+.1f}".replace(".", ",") + " dB"
    return f"{piattaforma.nome:<13}{valore:>9}  {testo}"


def consiglio_loudness(lufs: float) -> str:
    if lufs > -9.0:
        return (
            "Il tuo master è **molto** più forte del target: ovunque verrà abbassato. "
            "Meglio un master più dinamico (kick e 808 che respirano) di uno schiacciato: "
            "dopo la normalizzazione suona più pulito e non perde volume."
        )
    if lufs > -13.0:
        return (
            "Sei più forte del target, quindi le piattaforme ti abbassano. "
            "Tieni i picchi sotto -2 dBTP per non aggiungere distorsione quando il brano viene convertito."
        )
    if lufs >= -15.0:
        return "Sei in linea con il target delle piattaforme: ottimo punto di partenza. 👌"
    if lufs >= -20.0:
        return "Sei un po' sotto il target: alcune piattaforme ti alzano, altre (come YouTube) no."
    return "Il master è molto piano: su alcune piattaforme resterà più basso degli altri brani."


# ----------------------------------------------------------------------------
# Ripartizione dei guadagni (split)
# ----------------------------------------------------------------------------


class SplitNonValido(ValueError):
    """Le percentuali non fanno 100 (o non ce n'è nessuna)."""

    def __init__(self, somma):
        super().__init__(f"le percentuali fanno {somma}")
        self.somma = somma


def in_centesimi(importo) -> int:
    """Euro (anche con la virgola decimale dei float) -> centesimi interi, arrotondati per eccesso da .5."""
    cent = (Decimal(str(importo)) * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    return int(cent)


def formatta_euro(centesimi: int) -> str:
    """12345 -> '123,45 €', 123456789 -> '1.234.567,89 €'."""
    segno = "-" if centesimi < 0 else ""
    euro, cent = divmod(abs(centesimi), 100)
    return f"{segno}{euro:,}".replace(",", ".") + f",{cent:02d} €"


def ripartisci(totale_centesimi: int, percentuali) -> list:
    """Divide il totale secondo le percentuali. I centesimi avanzati vanno a chi ha il resto più grande,
    così la somma delle parti fa sempre esattamente il totale."""
    pesi = [Decimal(str(p)) for p in percentuali]
    somma = sum(pesi)
    if somma <= 0:
        raise SplitNonValido(somma)
    quote = [Decimal(totale_centesimi) * p / somma for p in pesi]
    parti = [int(q.to_integral_value(rounding=ROUND_FLOOR)) for q in quote]
    avanzo = totale_centesimi - sum(parti)
    ordine = sorted(range(len(pesi)), key=lambda i: quote[i] - parti[i], reverse=True)
    for i in ordine[:avanzo]:
        parti[i] += 1
    return parti


def calcola_split(importo, quote: dict):
    """quote: {nome: percentuale}. Restituisce [(nome, percentuale, centesimi)] solo per chi ha più di 0.

    Le percentuali devono fare 100 (con 0,01 di tolleranza: 33,33 + 33,33 + 33,33 va bene).
    """
    attive = {n: Decimal(str(p)) for n, p in quote.items() if p and Decimal(str(p)) > 0}
    somma = sum(attive.values(), Decimal(0))
    if not attive or abs(somma - 100) > Decimal("0.01"):
        raise SplitNonValido(somma)
    parti = ripartisci(in_centesimi(importo), list(attive.values()))
    return [(nome, perc, cent) for (nome, perc), cent in zip(attive.items(), parti)]


def percentuale_testo(p) -> str:
    """Decimal('33.30') -> '33,3', Decimal('40') -> '40'."""
    p = Decimal(p).normalize()
    testo = format(p, "f")
    return testo.replace(".", ",")


# ----------------------------------------------------------------------------
# Ora in Italia (con l'ora legale), senza bisogno del database dei fusi orari
# ----------------------------------------------------------------------------


def _ultima_domenica_utc(anno: int, mese: int) -> datetime:
    """L'ultima domenica del mese alle 01:00 UTC (quando in Europa cambia l'ora). Vale per marzo e ottobre."""
    giorno = datetime(anno, mese, 31, 1, tzinfo=timezone.utc)
    return giorno - timedelta(days=(giorno.weekday() + 1) % 7)


def ora_roma(timestamp: float) -> datetime:
    """Data e ora in Italia (senza fuso nell'oggetto). Ora legale: dall'ultima domenica di marzo a quella di ottobre."""
    utc = datetime.fromtimestamp(timestamp, tz=timezone.utc)
    legale = _ultima_domenica_utc(utc.year, 3) <= utc < _ultima_domenica_utc(utc.year, 10)
    return (utc + timedelta(hours=2 if legale else 1)).replace(tzinfo=None)


def hz_testo(hz: float) -> str:
    return decimale(hz, 1) if hz >= 100 else decimale(hz, 2)
