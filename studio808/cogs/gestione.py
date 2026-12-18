"""Comandi di servizio: /aiuto e /bot-controllo."""

import discord
from discord import app_commands
from discord.ext import commands

from .. import config
from ..utilita import (
    controlla_comandi,
    controlla_facoltativi,
    controlla_server,
    descrivi_pezzo,
    e_staff,
    menzione_canale_comandi,
    rispondi,
)


def costruisci_controllo(risultati, comandi=None, facoltativi=None, extra=None) -> discord.Embed:
    """risultati: lista di (chiave, canale o None, permessi mancanti).

    comandi: (canale dei comandi o None, i membri possono usare i comandi lì?)
    facoltativi: come risultati, per i canali che non sono obbligatori (feedback, vendita)
    extra: altre righe di testo da mostrare in fondo all'elenco
    """
    righe = []
    problemi = 0
    for chiave, canale, mancanti in risultati:
        if canale is None:
            problemi += 1
            righe.append(f"❌ **{chiave}**: non trovo un canale con «{config.CANALI[chiave]}» nel nome")
        elif mancanti:
            problemi += 1
            righe.append(f"⚠️ **{chiave}** ({canale.mention}): manca {', '.join(mancanti)}")
        else:
            righe.append(f"✅ **{chiave}** ({canale.mention})")
    if comandi is not None:
        canale_cmd, possono = comandi
        if canale_cmd is None:
            righe.append(f"ℹ️ Non trovo il canale «{config.CANALE_COMANDI}»: i membri useranno i comandi dove permesso.")
        elif possono:
            righe.append(f"✅ **comandi dei membri** ({canale_cmd.mention}): i membri possono usare i comandi")
        else:
            problemi += 1
            righe.append(
                f"⚠️ **comandi dei membri** ({canale_cmd.mention}): i membri non possono usare i comandi "
                "(serve il permesso «Usa comandi applicazioni»)"
            )
    for chiave, canale, mancanti in facoltativi or []:
        pezzi = " / ".join(descrivi_pezzo(p) for p in config.CANALI_FACOLTATIVI[chiave])
        if canale is None:
            righe.append(f"ℹ️ **{chiave}**: nessun canale con {pezzi} nel nome, uso il canale in cui si scrive il comando")
        elif mancanti:
            problemi += 1
            righe.append(f"⚠️ **{chiave}** ({canale.mention}): manca {', '.join(mancanti)}")
        else:
            righe.append(f"✅ **{chiave}** ({canale.mention})")
    righe.extend(extra or [])
    e = discord.Embed(
        title="🔍 Controllo del bot",
        description="\n".join(righe),
        color=config.COLORE if problemi == 0 else config.COLORE_ERRORE,
    )
    if problemi == 0:
        e.add_field(name="Tutto a posto!", value="Il bot vede tutti i canali e può scrivere dove serve. 🎉", inline=False)
    else:
        e.add_field(
            name="Come sistemare",
            value=(
                "• **Canale non trovato**: controlla il nome del canale (o cambia i nomi in `studio808/config.py`).\n"
                "• **Permessi mancanti**: dai al ruolo del bot lo stesso accesso dei membri "
                "(per esempio assegnagli il ruolo Verificato), oppure nel canale vai su "
                "Modifica canale → Permessi e aggiungi il ruolo del bot con i permessi indicati."
            ),
            inline=False,
        )
    return e


def costruisci_aiuto(staff: bool, canale_comandi=None) -> discord.Embed:
    dove = f" in {canale_comandi}" if canale_comandi else ""
    e = discord.Embed(
        title="🎛️ Cosa può fare il bot di Studio 808",
        description=f"Scrivi `/`{dove} e scegli un comando. Ecco i principali:",
        color=config.COLORE,
    )
    e.add_field(
        name="🏆 Sfida della settimana",
        value=(
            "`/sfida partecipa` manda il tuo beat in gara\n"
            "`/sfida stato` guarda tema e scadenza\n"
            "`/sfida classifica` chi ha vinto di più"
        ),
        inline=False,
    )
    e.add_field(
        name="🎹 Strumenti da producer",
        value=(
            "`/bpm` tempi di delay e riverbero in millisecondi\n"
            "`/tonalita` scala, accordi e tonalità compatibili\n"
            "`/accordi` progressioni per trap, hip hop e pop\n"
            "`/808` frequenza e ottava giusta per il tuo 808\n"
            "`/loudness` che volume per Spotify, YouTube e le altre\n"
            "`/split` dividi i guadagni tra producer, autore e cantante\n"
            "`/idea` uno spunto casuale per un beat"
        ),
        inline=False,
    )
    e.add_field(
        name="📝 Schede e profilo",
        value=(
            "`/presentati` presentati alla community\n"
            "`/uscita` annuncia una tua nuova uscita\n"
            "`/cerco` cerca cantante, producer, strumentista o mix/mastering\n"
            "`/profilo modifica` crea o cambia il tuo profilo (poi `/profilo vedi`)"
        ),
        inline=False,
    )
    e.add_field(
        name="🤝 Community",
        value=(
            "`/feedback` posta un beat, un brano o una voce e chiedi un parere (va nel canale giusto)\n"
            "`/eventi` i prossimi eventi del server\n"
            "`/quiz gioca` una domanda di musica, `/quiz classifica` chi ne sa di più\n"
            "Ogni giorno, nel canale scelto dallo staff, c'è anche la **domanda del giorno**\n"
            "Ogni domenica sera il bot premia il **beat della settimana**: il più apprezzato di beat-showcase "
            "(metti 🔥 ai beat che ti piacciono)"
        ),
        inline=False,
    )
    e.add_field(
        name="🛒 Beat",
        value=(
            "`/vendita` metti un beat in vendita\n"
            "`/licenze` i tipi di licenza spiegati in breve\n"
            "`/nome-artista` idee per un nome d'arte"
        ),
        inline=False,
    )
    if staff:
        e.add_field(
            name="🛡️ Solo staff",
            value=(
                "`/sfida-gestione avvia` lancia una nuova sfida\n"
                "`/sfida-gestione chiudi` chiude la sfida e annuncia il vincitore\n"
                "`/sfida-gestione annulla` annulla la sfida\n"
                "`/domanda-gestione imposta` scegli canale e ora della domanda del giorno\n"
                "`/domanda-gestione stato`, `spegni`, `invia-ora`\n"
                "`/uscite-gestione imposta` accende le nuove uscite dal mondo, scritte da sole nel canale\n"
                "`/uscite-gestione stato`, `controlla-ora`, `generi`, `spegni`\n"
                "`/instagram` annuncia un nuovo post di Instagram nel canale dei nuovi post\n"
                "`/beat-settimana stato`, `accendi`, `spegni`, `pubblica-ora` il beat della settimana\n"
                "`/bot-controllo` controlla canali e permessi del bot"
            ),
            inline=False,
        )
    return e


class GestioneCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @app_commands.command(name="aiuto", description="Cosa può fare il bot di Studio 808")
    async def aiuto(self, interaction: discord.Interaction):
        embed = costruisci_aiuto(e_staff(interaction.user), menzione_canale_comandi(interaction.guild))
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @app_commands.command(name="bot-controllo", description="Controlla che il bot veda i canali e abbia i permessi")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_messages=True)
    async def comando_controllo(self, interaction: discord.Interaction):
        if not e_staff(interaction.user):
            await rispondi(interaction, "Questo comando è solo per lo staff.")
            return
        embed = costruisci_controllo(
            controlla_server(interaction.guild),
            controlla_comandi(interaction.guild),
            controlla_facoltativi(interaction.guild),
            [self.riga_domanda(), self.riga_uscite()],
        )
        await interaction.response.send_message(embed=embed, ephemeral=True)

    def riga_domanda(self) -> str:
        """Una riga per /bot-controllo: la domanda del giorno è impostata?"""
        db = self.bot.db
        canale_id = db.leggi_impostazione("domanda_canale")
        if canale_id is None or db.leggi_impostazione("domanda_attiva") != "1":
            return "ℹ️ **domanda del giorno**: spenta (la accende lo staff con `/domanda-gestione imposta`)"
        ora = int(db.leggi_impostazione("domanda_ora", config.ORA_DOMANDA))
        return f"✅ **domanda del giorno**: <#{canale_id}> ogni giorno alle {ora:02d}:00"

    def riga_uscite(self) -> str:
        """Una riga per /bot-controllo: le nuove uscite dal mondo sono accese e funzionano?"""
        db = self.bot.db
        canale_id = db.leggi_impostazione("uscite_canale")
        if canale_id is None or db.leggi_impostazione("uscite_attiva") != "1":
            return "ℹ️ **uscite dal mondo**: spente (le accende lo staff con `/uscite-gestione imposta`)"
        ogni = db.leggi_impostazione("uscite_ogni_ore", config.USCITE_OGNI_ORE)
        esito = db.leggi_impostazione("uscite_ultimo_esito") or "ancora nessun controllo"
        simbolo = "⚠️" if "⚠️" in esito else "✅"
        return f"{simbolo} **uscite dal mondo**: <#{canale_id}> ogni {ogni} ore · {esito}"


async def setup(bot):
    await bot.add_cog(GestioneCog(bot))
