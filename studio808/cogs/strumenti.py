"""Strumenti per producer: /bpm, /tonalita, /idea."""

import discord
from discord import app_commands
from discord.ext import commands

from .. import config, music
from ..logic import decimale

NOTE_SCELTE = [app_commands.Choice(name=nome, value=i) for i, nome in enumerate(music.NOMI_TONICA)]
MODI_SCELTI = [
    app_commands.Choice(name="Maggiore", value="maggiore"),
    app_commands.Choice(name="Minore", value="minore"),
]
GENERI_SCELTI = [
    app_commands.Choice(name="Trap", value="trap"),
    app_commands.Choice(name="Hip hop", value="hip hop"),
    app_commands.Choice(name="Pop", value="pop"),
    app_commands.Choice(name="A sorpresa", value="sorpresa"),
]


def _bpm_testo(bpm: float) -> str:
    return decimale(bpm, 0) if float(bpm).is_integer() else decimale(bpm, 1)


def costruisci_bpm(bpm: float) -> discord.Embed:
    tabella = [f"{'Nota':<6}{'Normale':>10}{'Puntata':>9}{'Terzina':>9}"]
    for nome, normale, puntata, terzina in music.tempi_ms(bpm):
        tabella.append(f"{nome:<6}{decimale(normale):>10}{decimale(puntata):>9}{decimale(terzina):>9}")
    e = discord.Embed(
        title=f"⏱️ {_bpm_testo(bpm)} BPM",
        description="Tempi in **millisecondi** per delay, riverbero e compressori:\n```\n" + "\n".join(tabella) + "\n```",
        color=config.COLORE,
    )
    e.add_field(
        name="↔️ Mezzo tempo e doppio tempo",
        value=f"{_bpm_testo(bpm / 2)} BPM · {_bpm_testo(bpm * 2)} BPM",
        inline=False,
    )
    e.add_field(
        name="📏 Durata in 4/4",
        value=(
            f"1 battuta: {decimale(music.secondi_battute(bpm, 1), 2)} s\n"
            f"4 battute: {decimale(music.secondi_battute(bpm, 4), 2)} s\n"
            f"8 battute: {decimale(music.secondi_battute(bpm, 8), 2)} s"
        ),
        inline=False,
    )
    e.set_footer(text="Consiglio: per un delay che segue il groove prova l'1/8 puntato.")
    return e


def costruisci_tonalita(tonica: int, modo: str) -> discord.Embed:
    e = discord.Embed(title=f"🎹 {music.nome_tonalita(tonica, modo)}", color=config.COLORE)
    e.add_field(name="🎼 Note della scala", value=" · ".join(music.note_scala(tonica, modo)), inline=False)
    e.add_field(name="🎸 Accordi della scala", value=" · ".join(music.accordi_scala(tonica, modo)), inline=False)
    righe = [f"**{nome}** ({gradi}): {accordi}" for nome, gradi, accordi in music.progressioni(tonica, modo)]
    e.add_field(name="🔁 Progressioni pronte", value="\n".join(righe), inline=False)
    rel_t, rel_m = music.relativa(tonica, modo)
    par_t, par_m = music.parallela(tonica, modo)
    e.add_field(
        name="↔️ Tonalità parenti",
        value=f"Relativa: **{music.nome_tonalita(rel_t, rel_m)}**\nParallela: **{music.nome_tonalita(par_t, par_m)}**",
        inline=False,
    )
    vicine = [f"{c['etichetta']}: **{c['nome']}** ({c['codice']})" for c in music.tonalita_compatibili(tonica, modo)]
    e.add_field(
        name=f"🧭 Per mixare in armonia (Camelot {music.codice_camelot(tonica, modo)})",
        value="\n".join(vicine),
        inline=False,
    )
    e.set_footer(text="Le note sono scritte con i diesis, come in FL Studio.")
    return e


def costruisci_idea(idea: music.Idea) -> discord.Embed:
    e = discord.Embed(title="💡 Idea per un beat", description=f"Genere: **{idea.genere}**", color=config.COLORE)
    bpm = f"{idea.bpm} BPM"
    if idea.mezzo_tempo:
        bpm += f" (o {idea.mezzo_tempo} in mezzo tempo)"
    e.add_field(name="⏱️ Tempo", value=bpm, inline=True)
    e.add_field(name="🎹 Tonalità", value=idea.tonalita, inline=True)
    e.add_field(name="🌙 Atmosfera", value=idea.umore, inline=True)
    e.add_field(name="🎛️ Suono principale", value=idea.suono, inline=True)
    e.add_field(name="🎯 Sfida extra", value=idea.vincolo, inline=True)
    e.set_footer(text="Non ti piace? Rilancia /idea per un'altra.")
    return e


class StrumentiCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @app_commands.command(name="bpm", description="Tempi in millisecondi per delay e riverbero")
    @app_commands.describe(
        bpm="Il tempo del tuo beat (es. 140)",
        pubblico="Mostra il risultato a tutti nel canale",
    )
    async def comando_bpm(
        self,
        interaction: discord.Interaction,
        bpm: app_commands.Range[float, 20.0, 400.0],
        pubblico: bool = False,
    ):
        await interaction.response.send_message(embed=costruisci_bpm(bpm), ephemeral=not pubblico)

    @app_commands.command(name="tonalita", description="Scala, accordi e tonalità compatibili")
    @app_commands.describe(
        nota="La nota di partenza della tonalità",
        modo="Maggiore o minore",
        pubblico="Mostra il risultato a tutti nel canale",
    )
    @app_commands.choices(nota=NOTE_SCELTE, modo=MODI_SCELTI)
    async def comando_tonalita(
        self,
        interaction: discord.Interaction,
        nota: app_commands.Choice[int],
        modo: app_commands.Choice[str],
        pubblico: bool = False,
    ):
        await interaction.response.send_message(
            embed=costruisci_tonalita(nota.value, modo.value), ephemeral=not pubblico
        )

    @app_commands.command(name="idea", description="Uno spunto casuale per un nuovo beat")
    @app_commands.describe(
        genere="Il genere (se non scegli, lo decido io)",
        pubblico="Mostra il risultato a tutti nel canale",
    )
    @app_commands.choices(genere=GENERI_SCELTI)
    async def comando_idea(
        self,
        interaction: discord.Interaction,
        genere: app_commands.Choice[str] | None = None,
        pubblico: bool = False,
    ):
        scelto = genere.value if genere else None
        idea = music.genera_idea(scelto)
        await interaction.response.send_message(embed=costruisci_idea(idea), ephemeral=not pubblico)


async def setup(bot):
    await bot.add_cog(StrumentiCog(bot))
