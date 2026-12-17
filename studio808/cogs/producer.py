"""Altri strumenti da producer: /808, /accordi, /loudness e /split."""

import discord
from discord import app_commands
from discord.ext import commands

from .. import calcoli, config, music
from ..logic import decimale
from ..utilita import rispondi
from .strumenti import NOTE_SCELTE

MODI_SCELTI = [
    app_commands.Choice(name="Maggiore", value="maggiore"),
    app_commands.Choice(name="Minore", value="minore"),
]
GENERI_ACCORDI = [
    app_commands.Choice(name="Trap", value="trap"),
    app_commands.Choice(name="Hip hop", value="hip hop"),
    app_commands.Choice(name="Pop", value="pop"),
]
NOMI_GENERI = {"trap": "Trap", "hip hop": "Hip hop", "pop": "Pop"}

RUOLI_SPLIT = (
    ("producer", "🎛️", "Producer"),
    ("autore", "✍️", "Autore"),
    ("cantante", "🎤", "Cantante"),
    ("altri", "🤝", "Altri"),
)


# ----------------------------------------------------------------------------
# /808
# ----------------------------------------------------------------------------


def costruisci_808(nota: int) -> discord.Embed:
    righe = calcoli.tabella_808(nota)
    tabella = [f"{'Nota':<7}{'FL Studio':<11}{'Hz':>8}"]
    for r in righe:
        tabella.append(f"{r.scientifica:<7}{r.fl:<11}{calcoli.hz_testo(r.hz):>8}  {r.emoji}")
    e = discord.Embed(
        title=f"🔊 Accordare un 808 su {music.NOMI_TONICA[nota]}",
        description=calcoli.consiglio_808(righe),
        color=config.COLORE,
    )
    e.add_field(name="📋 Le ottave", value="```\n" + "\n".join(tabella) + "\n```", inline=False)
    e.add_field(name="🧭 Come leggere", value=calcoli.LEGENDA_808, inline=False)
    e.add_field(
        name="💡 Consigli",
        value=(
            "• Accorda l'808 sulla tonica (o sulla quinta) della tonalità del brano.\n"
            "• Sotto i 40 Hz telefoni e casse piccole non riproducono quasi nulla: "
            "una punta di saturazione crea le armoniche che si sentono.\n"
            "• Nel piano roll di FL Studio il Do centrale si chiama **C5** (in altri programmi C3 o C4): "
            "è solo il nome, la nota è la stessa."
        ),
        inline=False,
    )
    e.set_footer(text="Frequenze con il La a 440 Hz.")
    return e


# ----------------------------------------------------------------------------
# /accordi
# ----------------------------------------------------------------------------


def costruisci_accordi(nota: int, modo: str, genere: str) -> discord.Embed:
    e = discord.Embed(
        title=f"🎼 Accordi {NOMI_GENERI[genere]} in {music.nome_tonalita(nota, modo)}",
        description=(
            "Idee di partenza per un loop. Suona gli accordi in ripetizione: "
            "un accordo per battuta, oppure due battute per accordo nei beat lenti."
        ),
        color=config.COLORE,
    )
    for nome, gradi, accordi in music.progressioni_genere(nota, modo, genere):
        e.add_field(name=f"{nome} · {gradi}", value=accordi, inline=False)
    e.add_field(name="💡 Consiglio", value=music.CONSIGLI_GENERE[genere], inline=False)
    e.set_footer(text="Vuoi vedere tutta la scala e le tonalità compatibili? Prova /tonalita.")
    return e


# ----------------------------------------------------------------------------
# /loudness
# ----------------------------------------------------------------------------


def _lufs_testo(valore: float) -> str:
    return f"{valore:.0f}" if float(valore).is_integer() else decimale(valore, 1)


def costruisci_loudness(lufs: float | None = None) -> discord.Embed:
    e = discord.Embed(
        title="🔊 Che volume per lo streaming?",
        description=(
            "Le piattaforme portano tutti i brani più o meno allo stesso volume: "
            "se il tuo master è più forte, viene **abbassato**. Più forte non vuol dire più alto!"
        ),
        color=config.COLORE,
    )
    tabella = [f"{'Piattaforma':<14}{'Target':>12}"]
    for p in calcoli.PIATTAFORME:
        marca = "" if p.ufficiale else " *"
        tabella.append(f"{p.nome:<14}{_lufs_testo(p.target) + ' LUFS':>12}{marca}")
    e.add_field(
        name="🎯 Target (volume medio)",
        value="```\n" + "\n".join(tabella) + "\n```\n* valore stimato dal settore: la piattaforma non lo pubblica.",
        inline=False,
    )
    e.add_field(
        name="📈 Picchi (true peak)",
        value=(
            f"Tieni i picchi sotto **{_lufs_testo(calcoli.PICCO_CONSIGLIATO)} dBTP**. "
            f"Se il master è più forte di -14 LUFS scendi a **{_lufs_testo(calcoli.PICCO_SE_FORTE)} dBTP**: "
            "così non nasce distorsione extra quando il brano viene convertito in MP3, AAC o Ogg."
        ),
        inline=False,
    )
    if lufs is not None:
        righe = [calcoli.riga_esito(p, lufs) for p in calcoli.PIATTAFORME]
        e.add_field(
            name=f"🎚️ Il tuo master: {decimale(lufs)} LUFS",
            value="```\n" + "\n".join(righe) + "\n```\n" + calcoli.consiglio_loudness(lufs),
            inline=False,
        )
    e.add_field(
        name="ℹ️ Da sapere",
        value=(
            "• Spotify: il player web e le casse o TV di altre marche non normalizzano. "
            "Chi ha Premium può scegliere Loud (-11), Normal (-14) o Quiet (-19).\n"
            "• YouTube abbassa i brani forti ma non alza quelli piano.\n"
            "• Per sapere quanto misura il tuo master serve un misuratore LUFS (integrated) nel mixer o nel limiter."
        ),
        inline=False,
    )
    e.set_footer(text="Valori indicativi: le piattaforme possono cambiarli. Prova /loudness lufs:-9 con il tuo valore.")
    return e


# ----------------------------------------------------------------------------
# /split
# ----------------------------------------------------------------------------


def costruisci_split(importo: float, quote: dict) -> discord.Embed:
    """quote: {chiave del ruolo: percentuale}. Solleva SplitNonValido se le percentuali non fanno 100."""
    nomi = {chiave: (emoji, nome) for chiave, emoji, nome in RUOLI_SPLIT}
    risultato = calcoli.calcola_split(importo, quote)
    righe = []
    for chiave, percentuale, centesimi in risultato:
        emoji, nome = nomi[chiave]
        righe.append(f"{emoji} **{nome}** · {calcoli.percentuale_testo(percentuale)}% → **{calcoli.formatta_euro(centesimi)}**")
    totale = calcoli.in_centesimi(importo)
    e = discord.Embed(
        title=f"💶 Ripartizione di {calcoli.formatta_euro(totale)}",
        description="\n".join(righe),
        color=config.COLORE,
    )
    e.add_field(
        name="📝 Prima di pubblicare",
        value=(
            "Scrivete le percentuali in un messaggio chiaro (o in una «split sheet») e conservatelo: "
            "da soli, a voce, i conti si dimenticano."
        ),
        inline=False,
    )
    e.set_footer(text="È solo un calcolo: non è un contratto né una consulenza legale.")
    return e


def _numero(valore) -> str:
    """Numero con la virgola e al massimo due decimali: 99.5 -> '99,5', 110 -> '110'."""
    testo = f"{float(valore):.2f}".rstrip("0").rstrip(".")
    return testo.replace(".", ",")


def messaggio_somma_sbagliata(somma) -> str:
    somma = float(somma)
    if somma <= 0:
        return "Scrivi almeno una percentuale: per esempio `producer:50 cantante:50`."
    if somma < 100:
        verso = f"ne mancano {_numero(100 - somma)}"
    else:
        verso = f"ne hai messe {_numero(somma - 100)} di troppo"
    return f"Le percentuali devono fare **100**: adesso fanno {_numero(somma)} ({verso})."


class ProducerCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @app_commands.command(name="808", description="Frequenza e ottava giusta per accordare il tuo 808")
    @app_commands.describe(nota="La nota (di solito la tonica del tuo brano)", pubblico="Mostra il risultato a tutti nel canale")
    @app_commands.choices(nota=NOTE_SCELTE)
    async def comando_808(self, interaction: discord.Interaction, nota: app_commands.Choice[int], pubblico: bool = False):
        await interaction.response.send_message(embed=costruisci_808(nota.value), ephemeral=not pubblico)

    @app_commands.command(name="accordi", description="Progressioni di accordi per trap, hip hop e pop")
    @app_commands.describe(
        nota="La nota di partenza della tonalità",
        modo="Maggiore o minore",
        genere="Che stile vuoi?",
        pubblico="Mostra il risultato a tutti nel canale",
    )
    @app_commands.choices(nota=NOTE_SCELTE, modo=MODI_SCELTI, genere=GENERI_ACCORDI)
    async def comando_accordi(
        self,
        interaction: discord.Interaction,
        nota: app_commands.Choice[int],
        modo: app_commands.Choice[str],
        genere: app_commands.Choice[str],
        pubblico: bool = False,
    ):
        embed = costruisci_accordi(nota.value, modo.value, genere.value)
        await interaction.response.send_message(embed=embed, ephemeral=not pubblico)

    @app_commands.command(name="loudness", description="Che volume (LUFS) per Spotify, YouTube, Apple Music e le altre")
    @app_commands.describe(
        lufs="Facoltativo: quanto misura il tuo master (es. -9). Ti dico cosa farà ogni piattaforma",
        pubblico="Mostra il risultato a tutti nel canale",
    )
    async def comando_loudness(
        self,
        interaction: discord.Interaction,
        lufs: app_commands.Range[float, -40.0, 0.0] | None = None,
        pubblico: bool = False,
    ):
        await interaction.response.send_message(embed=costruisci_loudness(lufs), ephemeral=not pubblico)

    @app_commands.command(name="split", description="Dividi i guadagni di un brano tra producer, autore e cantante")
    @app_commands.describe(
        importo="Quanto c'è da dividere, in euro (es. 1000)",
        producer="Percentuale del producer",
        autore="Percentuale di chi ha scritto il testo",
        cantante="Percentuale del cantante",
        altri="Percentuale di altri (es. fonico o featuring)",
        pubblico="Mostra il risultato a tutti nel canale",
    )
    async def comando_split(
        self,
        interaction: discord.Interaction,
        importo: app_commands.Range[float, 0.01, 100_000_000.0],
        producer: app_commands.Range[float, 0.0, 100.0] | None = None,
        autore: app_commands.Range[float, 0.0, 100.0] | None = None,
        cantante: app_commands.Range[float, 0.0, 100.0] | None = None,
        altri: app_commands.Range[float, 0.0, 100.0] | None = None,
        pubblico: bool = False,
    ):
        quote = {"producer": producer, "autore": autore, "cantante": cantante, "altri": altri}
        try:
            embed = costruisci_split(importo, quote)
        except calcoli.SplitNonValido as errore:
            await rispondi(interaction, messaggio_somma_sbagliata(errore.somma))
            return
        await interaction.response.send_message(embed=embed, ephemeral=not pubblico)


async def setup(bot):
    await bot.add_cog(ProducerCog(bot))
