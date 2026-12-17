"""Social: /instagram, per annunciare nel canale dei nuovi post quelli pubblicati su Instagram.

Instagram non permette ai bot di leggere un profilo da soli (serve un account professionale collegato a
un'app Meta con un token), quindi l'annuncio lo lancia lo staff: incolla il link del post o del reel e il bot
lo pubblica nel canale dei nuovi post.

L'annuncio è una scheda ordinata con un pulsante «Guarda su Instagram»: Discord non sempre riesce a mostrare
l'anteprima dei link di Instagram, e un link nudo nel canale sembra trascurato.
"""

import logging
from typing import Optional

import discord
from discord import app_commands
from discord.ext import commands

from .. import config
from ..logic import contiene_invito, tronca, valida_post_instagram
from ..utilita import canale_per_chiave, e_staff, permessi_mancanti, rispondi

log = logging.getLogger("studio808.social")

PERMESSI_SOCIAL = ("view_channel", "send_messages", "embed_links", "add_reactions", "read_message_history")
LUNGHEZZA_TESTO = 500
TITOLO_CARD = "📸 Nuovo post su Instagram!"
FRASE_INVITO = "Passa a dare un'occhiata e lascia un like! 🔥"
ETICHETTA_PULSANTE = "Guarda su Instagram"


def costruisci_card(link: str, testo: str = "") -> discord.Embed:
    """La scheda dell'annuncio: titolo (cliccabile), la riga dello staff se c'è, altrimenti una frase d'invito."""
    testo = (testo or "").strip()
    e = discord.Embed(
        title=TITOLO_CARD,
        url=link,
        description=tronca(testo, LUNGHEZZA_TESTO) if testo else FRASE_INVITO,
        color=config.COLORE,
    )
    e.set_footer(text="Studio 808 · Instagram")
    return e


def vista_post(link: str) -> discord.ui.View:
    """Il pulsante che apre il post su Instagram. Un pulsante-link lo gestisce Discord: non serve altro al bot."""
    vista = discord.ui.View(timeout=None)
    vista.add_item(discord.ui.Button(style=discord.ButtonStyle.link, label=ETICHETTA_PULSANTE, url=link, emoji="📸"))
    return vista


class SocialCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @app_commands.command(name="instagram", description="Annuncia un nuovo post di Instagram nel canale dei nuovi post")
    @app_commands.describe(
        link="Il link del post o del reel (su Instagram: Condividi > Copia link)",
        testo="Una riga per presentarlo (facoltativa)",
    )
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_messages=True)
    async def instagram(
        self,
        interaction: discord.Interaction,
        link: str,
        testo: Optional[app_commands.Range[str, 1, LUNGHEZZA_TESTO]] = None,
    ):
        if not e_staff(interaction.user):
            await rispondi(interaction, "Questo comando è solo per lo staff.")
            return
        testo = (testo or "").strip()
        if contiene_invito(link, testo):
            await rispondi(interaction, "I link d'invito ad altri server non sono ammessi.")
            return
        url = valida_post_instagram(link)
        if url is None:
            await rispondi(
                interaction,
                "Mi serve il link di un **post** o di un **reel** di Instagram: su Instagram premi "
                "«Condividi» > «Copia link» e incollalo qui (deve iniziare con https://www.instagram.com/p/ "
                "oppure /reel/). Il link del profilo non va bene.",
            )
            return
        guild = interaction.guild
        canale = canale_per_chiave(guild, "social-post")
        if canale is None:
            log.warning("Canale dei nuovi post non trovato")
            await rispondi(
                interaction,
                f"Non trovo il canale dei nuovi post: dev'esserci un canale con «{config.CANALI['social-post']}» "
                "nel nome. Controlla con `/bot-controllo`.",
            )
            return
        mancanti = permessi_mancanti(canale.permissions_for(guild.me), PERMESSI_SOCIAL)
        if mancanti:
            await rispondi(
                interaction,
                f"Non posso scrivere in {canale.mention}: al bot manca {', '.join(mancanti)}. "
                "Nel canale vai su Modifica canale → Permessi, aggiungi il ruolo del bot e concedigli "
                "Invia messaggi, Incorpora link, Aggiungi reazioni e Leggi la cronologia.",
            )
            return
        await interaction.response.defer(ephemeral=True)
        try:
            messaggio = await canale.send(
                embed=costruisci_card(url, testo),
                view=vista_post(url),
                allowed_mentions=discord.AllowedMentions.none(),
            )
        except discord.HTTPException:
            log.exception("Invio dell'annuncio Instagram non riuscito")
            await rispondi(interaction, "Discord ha rifiutato il messaggio. Riprova tra poco.")
            return
        for emoji in config.INSTAGRAM_REAZIONI:
            try:
                await messaggio.add_reaction(emoji)
            except discord.HTTPException:
                break
        await rispondi(interaction, f"Fatto! L'annuncio è online: {messaggio.jump_url}")


async def setup(bot):
    await bot.add_cog(SocialCog(bot))
