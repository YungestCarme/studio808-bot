"""Uscite dal mondo: il bot controlla da solo le novità musicali (da Deezer) e le annuncia nel canale scelto dallo staff.

Non pubblica "tutto": prende le novità che Deezer mette in evidenza per i generi scelti, mai la stessa due volte
e con un tetto al giorno, così il canale resta leggibile.

Deezer decide le novità in base al paese da cui arriva la richiesta: se dal server del bot risponde ma senza niente,
il bot prova l'elenco di tutti i generi e poi le classifiche album di Apple Music (che hanno la data di uscita),
tenendo solo gli album recenti dei generi scelti. A ogni controllo registra cosa ha trovato, così lo staff vede il perché.
"""

import asyncio
import logging
import re
import time
from dataclasses import dataclass, field
from datetime import date
from urllib.parse import urlparse

import aiohttp
import discord
from discord import app_commands
from discord.ext import commands, tasks

from .. import __version__, calcoli, config
from ..logic import contiene_invito, escapa_markdown, normalizza, tronca
from ..utilita import canale_per_chiave, e_staff, permessi_mancanti, rispondi

log = logging.getLogger("studio808.uscite")

FONTE = "deezer"
PERMESSI_USCITE = ("view_channel", "send_messages", "embed_links", "add_reactions", "read_message_history")
REAZIONI = (config.EMOJI_VOTO, "👏")
PAUSA_FONTE = 0.3  # secondi tra una richiesta e l'altra a Deezer
PAUSA_INVIO = 2.0  # secondi tra un annuncio e il successivo
CONSERVA_GIORNI = 120  # per quanto tempo ricorda le uscite già viste

# Chiavi nell'archivio (tabella impostazioni)
K_ATTIVA = "uscite_attiva"
K_CANALE = "uscite_canale"
K_OGNI = "uscite_ogni_ore"
K_MAX = "uscite_max_giorno"
K_GENERI = "uscite_generi"
K_GIORNO = "uscite_giorno"  # il giorno (italiano) a cui si riferisce il contatore qui sotto
K_OGGI = "uscite_oggi"  # quante uscite pubblicate in quel giorno
K_ULTIMO = "uscite_ultimo_controllo"  # quando ha controllato l'ultima volta (secondi)
K_ESITO = "uscite_ultimo_esito"  # com'è andato l'ultimo controllo (testo breve)
K_NOTE = "uscite_ultime_note"  # cosa ha trovato l'ultimo controllo, fonte per fonte (testo a righe)

_TIPI = {"album": "Album", "single": "Singolo", "ep": "EP", "compile": "Raccolta"}


class ErroreFonte(Exception):
    """La fonte (Deezer) non risponde oppure risponde in un modo che non capisco."""


@dataclass(frozen=True)
class Uscita:
    id: str
    titolo: str
    artista: str
    tipo: str
    data: date | None
    link: str
    copertina: str | None
    esplicita: bool
    genere: str
    fonte: str = "Deezer"  # da dove arriva: cambia il testo del link e la firma dell'annuncio


@dataclass
class Esito:
    """Com'è andato un controllo."""

    trovate: int = 0  # uscite lette dalla fonte
    nuove: int = 0  # mai viste, già uscite e abbastanza recenti
    pubblicate: int = 0
    limite_giorno: bool = False  # il tetto di oggi è stato raggiunto
    problemi: list = field(default_factory=list)  # cosa non ha risposto (per genere)
    errore: str | None = None  # se il controllo non è potuto partire o è finito male
    fonte: str = "Deezer"  # la fonte da cui arrivano le uscite di questo controllo
    note: list = field(default_factory=list)  # cosa ha trovato ogni passo (per spiegare i controlli a vuoto)

    def riassunto(self) -> str:
        if self.errore and not self.trovate:
            return f"⚠️ {self.errore}"
        testo = f"{self.fonte} · in elenco: {self.trovate} · nuove: {self.nuove} · pubblicate: {self.pubblicate}"
        if self.limite_giorno:
            testo += " · limite di oggi raggiunto"
        if self.problemi:
            testo += " · ⚠️ " + "; ".join(self.problemi)
        if self.errore:
            testo += f" · ⚠️ {self.errore}"
        return testo

    def dettagli(self) -> str:
        """Le note, una per riga: cosa ha trovato ogni passo del controllo."""
        return "\n".join(f"• {nota}" for nota in self.note)


@dataclass
class Ricerca:
    """Quello che ha trovato la ricerca delle novità, e come ci è arrivata."""

    uscite: list = field(default_factory=list)  # Uscita, senza doppioni
    problemi: list = field(default_factory=list)
    note: list = field(default_factory=list)
    fonte: str = "Deezer"
    provato_apple: bool = False  # Deezer era vuoto e ho provato anche Apple Music


# ----------------------------------------------------------------------------
# Piccole funzioni di aiuto (senza Discord dentro)
# ----------------------------------------------------------------------------


def _intero(valore, predefinito):
    try:
        return int(valore)
    except (TypeError, ValueError):
        return predefinito


def _host_ok(url, domini) -> bool:
    """True se è un link https che porta a uno dei domini (o a un loro sottodominio)."""
    if not isinstance(url, str):
        return False
    try:
        pezzi = urlparse(url.strip())
        host = (pezzi.hostname or "").lower()
    except ValueError:
        return False
    return pezzi.scheme == "https" and any(host == d or host.endswith("." + d) for d in domini)


_FORMATO_DATA = re.compile(r"(\d{4})-(\d{2})-(\d{2})")


def _data(valore):
    """La data di uscita (AAAA-MM-GG), o None se manca o non ha senso (per esempio la "data zero" 0000-00-00)."""
    trovato = _FORMATO_DATA.match(str(valore))
    if not trovato:
        return None
    try:
        return date(*(int(pezzo) for pezzo in trovato.groups()))
    except ValueError:
        return None


def chiavi_uscita(u: Uscita):
    """Come riconosco un'uscita già vista: dal suo numero e dal nome (stessa uscita con un altro numero)."""
    return f"id:{u.id}", f"nome:{normalizza(u.artista + u.titolo)}:{normalizza(u.tipo)}"


def _uscita(elemento: dict, genere: str):
    numero = elemento.get("id")
    if isinstance(numero, bool) or not isinstance(numero, (int, str)) or not str(numero).strip().isdigit():
        return None
    numero = str(numero).strip()
    titolo = " ".join(str(elemento.get("title") or "").split())
    if not titolo:
        return None
    autore = elemento.get("artist")
    artista = " ".join(str(autore.get("name") or "").split()) if isinstance(autore, dict) else ""
    if contiene_invito(titolo, artista):
        return None  # niente inviti ad altri server, nemmeno nei titoli
    link = elemento.get("link")
    if not _host_ok(link, ("deezer.com",)):
        link = f"https://www.deezer.com/album/{numero}"
    copertina = next(
        (
            c
            for c in (elemento.get(k) for k in ("cover_big", "cover_xl", "cover_medium", "cover"))
            if _host_ok(c, ("dzcdn.net", "deezer.com"))
        ),
        None,
    )
    return Uscita(
        id=numero,
        titolo=titolo,
        artista=artista,
        tipo=_TIPI.get(str(elemento.get("record_type") or "").lower(), "Uscita"),
        data=_data(elemento.get("release_date")),
        link=link.strip(),
        copertina=copertina.strip() if copertina else None,
        esplicita=bool(elemento.get("explicit_lyrics")),
        genere=genere,
    )


def leggi_uscite(dati, genere: str):
    """Trasforma la risposta di Deezer in una lista di Uscita. Quello che non è chiaro viene saltato."""
    if not isinstance(dati, dict):
        raise ErroreFonte("risposta inattesa")
    errore = dati.get("error")
    if errore:
        messaggio = errore.get("message") if isinstance(errore, dict) else errore
        raise ErroreFonte(f"Deezer dice: {tronca(str(messaggio), 80)}")
    elementi = dati.get("data")
    if not isinstance(elementi, list):
        raise ErroreFonte("risposta inattesa")
    uscite = []
    for elemento in elementi:
        if isinstance(elemento, dict):
            uscita = _uscita(elemento, genere)
            if uscita is not None:
                uscite.append(uscita)
    return uscite


_SUFFISSI_APPLE = ((" - Single", "Singolo"), (" - EP", "EP"))  # Apple scrive "Titolo - Single" e "Titolo - EP"


def _uscita_apple(elemento: dict, generi):
    """Un album del feed di Apple Music, se è di uno dei generi scelti e ha tutto quello che serve."""
    numero = str(elemento.get("id") or "").strip()
    if not numero.isdigit():
        return None
    presenti = {
        str(g.get("genreId")).strip() for g in (elemento.get("genres") or []) if isinstance(g, dict)
    }
    scelto = next((c for c in generi if c in config.USCITE_GENERI_APPLE and presenti & set(config.USCITE_GENERI_APPLE[c])), None)
    if scelto is None:
        return None
    titolo = " ".join(str(elemento.get("name") or "").split())
    tipo = "Album"
    for suffisso, nome_tipo in _SUFFISSI_APPLE:
        if titolo.endswith(suffisso):
            titolo, tipo = titolo[: -len(suffisso)].rstrip(), nome_tipo
            break
    if not titolo:
        return None
    artista = " ".join(str(elemento.get("artistName") or "").split())
    if contiene_invito(titolo, artista):
        return None  # niente inviti ad altri server, nemmeno nei titoli
    link = elemento.get("url")
    if not _host_ok(link, ("apple.com",)):
        return None  # senza un link per ascoltarla l'uscita non serve a nessuno
    copertina = elemento.get("artworkUrl100")
    copertina = copertina.strip().replace("/100x100bb", "/600x600bb") if _host_ok(copertina, ("mzstatic.com",)) else None
    return Uscita(
        id=f"apple:{numero}",
        titolo=titolo,
        artista=artista,
        tipo=tipo,
        data=_data(elemento.get("releaseDate")),
        link=link.strip(),
        copertina=copertina,
        esplicita=str(elemento.get("contentAdvisoryRating") or "").strip().lower() == "explicit",
        genere=config.USCITE_GENERI[scelto][0],
        fonte="Apple Music",
    )


def leggi_apple(dati, generi):
    """Trasforma il feed di Apple Music in uscite dei generi scelti. Restituisce (uscite, quanti album ha letto)."""
    if not isinstance(dati, dict):
        raise ErroreFonte("risposta inattesa")
    feed = dati.get("feed")
    elementi = feed.get("results") if isinstance(feed, dict) else None
    if not isinstance(elementi, list):
        raise ErroreFonte("risposta inattesa")
    uscite = []
    for elemento in elementi:
        if isinstance(elemento, dict):
            uscita = _uscita_apple(elemento, generi)
            if uscita is not None:
                uscite.append(uscita)
    return uscite, len(elementi)


async def scarica_json(url: str, timeout: float | None = None):
    """Scarica un indirizzo e restituisce il JSON. Se qualcosa non va solleva ErroreFonte."""
    timeout = config.USCITE_TIMEOUT if timeout is None else timeout
    intestazioni = {
        "User-Agent": f"Studio808Bot/{__version__} (bot di una community Discord)",
        "Accept": "application/json",
    }
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=timeout), headers=intestazioni) as sessione:
            async with sessione.get(url) as risposta:
                if risposta.status != 200:
                    raise ErroreFonte(f"risposta {risposta.status}")
                try:
                    return await risposta.json(content_type=None)
                except ValueError as errore:
                    raise ErroreFonte("risposta non valida") from errore
    except asyncio.TimeoutError as errore:
        raise ErroreFonte("tempo scaduto") from errore
    except (aiohttp.ClientError, OSError) as errore:
        raise ErroreFonte(f"nessuna connessione ({type(errore).__name__})") from errore


def costruisci_uscita(u: Uscita) -> discord.Embed:
    e = discord.Embed(title=tronca(f"🆕 {u.titolo}", 250), url=u.link, color=config.COLORE)
    righe = []
    if u.artista:
        righe.append(f"**{escapa_markdown(tronca(u.artista, 200))}**")
    dettagli = [u.tipo]
    if u.esplicita:
        dettagli.append("Explicit")
    if u.data:
        dettagli.append(u.data.strftime("%d/%m/%Y"))
    righe.append(" · ".join(dettagli))
    e.description = "\n".join(righe)
    e.add_field(name="🎧 Ascolta", value=f"[Apri su {u.fonte}]({u.link.replace(')', '%29')})", inline=True)
    if u.genere:
        e.add_field(name="🎼 Genere", value=tronca(u.genere, 100), inline=True)
    if u.copertina:
        e.set_thumbnail(url=u.copertina)
    e.set_footer(text=f"Dal mondo · fonte {u.fonte}")
    return e


# ----------------------------------------------------------------------------
# I comandi e il controllo automatico
# ----------------------------------------------------------------------------


class UsciteCog(commands.Cog):
    gestione = app_commands.Group(
        name="uscite-gestione",
        description="Gestisci le nuove uscite dal mondo (solo staff)",
        guild_only=True,
        default_permissions=discord.Permissions(manage_messages=True),
    )

    def __init__(self, bot):
        self.bot = bot
        self.db = bot.db
        self.scarica = scarica_json  # nei test lo sostituisco con una risposta finta
        self._lock = asyncio.Lock()

    async def cog_load(self):
        self.controllo.start()

    async def cog_unload(self):
        self.controllo.cancel()

    # ---------------------------------------------------------- staff

    async def _solo_staff(self, interaction) -> bool:
        if e_staff(interaction.user):
            return True
        await rispondi(interaction, "Questo comando è solo per lo staff.")
        return False

    @gestione.command(name="imposta", description="Accendi le nuove uscite dal mondo nel canale scelto")
    @app_commands.describe(
        canale="Dove pubblicarle (se non scrivi nulla: il canale nuove-uscite)",
        ogni_ore="Ogni quante ore controllo le novità (1-24). Se non scrivi nulla: 3",
        max_al_giorno="Quante uscite al massimo ogni giorno (1-20). Se non scrivi nulla: 6",
    )
    async def imposta(
        self,
        interaction: discord.Interaction,
        canale: discord.TextChannel | None = None,
        ogni_ore: app_commands.Range[int, 1, 24] = config.USCITE_OGNI_ORE,
        max_al_giorno: app_commands.Range[int, 1, 20] = config.USCITE_AL_GIORNO,
    ):
        if not await self._solo_staff(interaction):
            return
        canale = canale or canale_per_chiave(interaction.guild, "nuove-uscite")
        if canale is None:
            await rispondi(interaction, "Non trovo il canale delle nuove uscite: scegline uno con l'opzione `canale`.")
            return
        mancanti = permessi_mancanti(canale.permissions_for(interaction.guild.me), PERMESSI_USCITE)
        if mancanti:
            await rispondi(interaction, f"Il bot non ha tutti i permessi in {canale.mention}: manca {', '.join(mancanti)}.")
            return
        self.db.scrivi_impostazione(K_CANALE, canale.id)
        self.db.scrivi_impostazione(K_OGNI, ogni_ore)
        self.db.scrivi_impostazione(K_MAX, max_al_giorno)
        self.db.scrivi_impostazione(K_ATTIVA, 1)
        await interaction.response.defer(ephemeral=True)
        esito = await self.giro(time.time(), massimo=config.USCITE_PER_GIRO_MANUALE)
        await rispondi(
            interaction,
            tronca(
                f"Fatto! Ogni **{ogni_ore} ore** controllo le novità musicali e pubblico in {canale.mention} "
                f"al massimo **{max_al_giorno} uscite al giorno**.\n"
                f"Primo controllo: {tronca(esito.riassunto(), 600)}\n"
                + self._spiegazione(esito)
                + "Per vedere come va usa `/uscite-gestione stato`, per fermarmi `/uscite-gestione spegni`.",
                1950,
            ),
        )

    @gestione.command(name="stato", description="Guarda come vanno le nuove uscite dal mondo")
    async def stato(self, interaction: discord.Interaction):
        if not await self._solo_staff(interaction):
            return
        await rispondi(interaction, tronca(self.testo_stato(), 1950))

    @gestione.command(name="spegni", description="Ferma le nuove uscite dal mondo")
    async def spegni(self, interaction: discord.Interaction):
        if not await self._solo_staff(interaction):
            return
        self.db.scrivi_impostazione(K_ATTIVA, 0)
        await rispondi(interaction, "Nuove uscite dal mondo spente. Per riaccenderle usa `/uscite-gestione imposta`.")

    @gestione.command(name="controlla-ora", description="Controlla le novità adesso e pubblica le uscite nuove")
    async def controlla_ora(self, interaction: discord.Interaction):
        if not await self._solo_staff(interaction):
            return
        if self.db.leggi_impostazione(K_CANALE) is None:
            await rispondi(interaction, "Prima scegli il canale con `/uscite-gestione imposta`.")
            return
        await interaction.response.defer(ephemeral=True)
        esito = await self.giro(time.time(), massimo=config.USCITE_PER_GIRO_MANUALE)
        testo = tronca(esito.riassunto(), 600)
        spiegazione = self._spiegazione(esito).rstrip("\n")
        if spiegazione:
            testo += "\n" + spiegazione
        await rispondi(interaction, tronca(testo, 1950))

    @gestione.command(name="generi", description="Scegli quali generi seguire (senza opzioni: li mostra)")
    @app_commands.describe(
        hiphop="Hip-hop / Rap: sì o no",
        pop="Pop: sì o no",
        rnb="R&B: sì o no",
        elettronica="Elettronica: sì o no",
    )
    async def generi(
        self,
        interaction: discord.Interaction,
        hiphop: bool | None = None,
        pop: bool | None = None,
        rnb: bool | None = None,
        elettronica: bool | None = None,
    ):
        if not await self._solo_staff(interaction):
            return
        attivi = self.generi_attivi()
        for chiave, scelta in (("hiphop", hiphop), ("pop", pop), ("rnb", rnb), ("elettronica", elettronica)):
            if scelta is True and chiave not in attivi:
                attivi.append(chiave)
            elif scelta is False and chiave in attivi:
                attivi.remove(chiave)
        if not attivi:
            await rispondi(interaction, "Deve restare acceso almeno un genere.")
            return
        ordine = list(config.USCITE_GENERI)
        attivi.sort(key=ordine.index)
        self.db.scrivi_impostazione(K_GENERI, ",".join(attivi))
        elenco = ", ".join(config.USCITE_GENERI[c][0] for c in attivi)
        await rispondi(interaction, f"Seguo questi generi: **{elenco}**.")

    @staticmethod
    def _spiegazione(esito: Esito) -> str:
        """Le note del controllo, se non è stato pubblicato niente (per capire perché). Finisce con un a capo, o è vuota."""
        if esito.pubblicate or not esito.note:
            return ""
        return esito.dettagli() + "\n"

    def generi_attivi(self):
        testo = self.db.leggi_impostazione(K_GENERI)
        if testo is None:
            return list(config.USCITE_GENERI_PREDEFINITI)
        return [c for c in testo.split(",") if c in config.USCITE_GENERI]

    def testo_stato(self) -> str:
        canale_id = self.db.leggi_impostazione(K_CANALE)
        if canale_id is None:
            return "Le nuove uscite dal mondo non sono ancora impostate: usa `/uscite-gestione imposta`."
        acceso = self.db.leggi_impostazione(K_ATTIVA) == "1"
        ogni = _intero(self.db.leggi_impostazione(K_OGNI), config.USCITE_OGNI_ORE)
        tetto = _intero(self.db.leggi_impostazione(K_MAX), config.USCITE_AL_GIORNO)
        inizio, fine = config.USCITE_ORE_ATTIVE
        oggi = calcoli.ora_roma(time.time()).date().isoformat()
        generi = ", ".join(config.USCITE_GENERI[c][0] for c in self.generi_attivi()) or "nessuno"
        ultimo = _intero(self.db.leggi_impostazione(K_ULTIMO), 0)
        quando = f"<t:{ultimo}:R>" if ultimo else "ancora mai"
        testo = (
            f"{'🟢 Accese' if acceso else '⚪ Spente'} · canale <#{canale_id}> · controllo ogni {ogni} ore "
            f"(tra le {inizio:02d}:00 e le {fine:02d}:00, ora italiana)\n"
            f"Generi: {generi}\n"
            f"Pubblicate oggi: {self._pubblicate_oggi(oggi)} su {tetto}\n"
            f"Ultimo controllo: {quando}\n"
            f"{self.db.leggi_impostazione(K_ESITO) or 'Nessun controllo fatto finora.'}"
        )
        note = self.db.leggi_impostazione(K_NOTE)
        if note:
            testo += f"\n{note}"
        ultima = self.db.ultima_uscita_pubblicata(FONTE)
        if ultima:
            testo += f"\nUltima uscita pubblicata: {escapa_markdown(ultima['artista'])} – {escapa_markdown(ultima['titolo'])}"
        return testo

    # ------------------------------------------------------- il controllo

    def _pubblicate_oggi(self, oggi: str) -> int:
        if self.db.leggi_impostazione(K_GIORNO) != oggi:
            return 0
        return _intero(self.db.leggi_impostazione(K_OGGI), 0)

    async def _canale(self, channel_id):
        canale = self.bot.get_channel(channel_id)
        if canale is None:
            try:
                canale = await self.bot.fetch_channel(channel_id)
            except (discord.NotFound, discord.Forbidden):
                return None
        return canale

    async def _chiedi_deezer(self, percorso: str, genere: str):
        return leggi_uscite(await self.scarica(f"{config.DEEZER_API}{percorso}"), genere)

    async def cerca(self, generi) -> Ricerca:
        """Cerca le novità. Prima Deezer, genere per genere; solo se Deezer risponde ma è vuoto prova altre strade."""
        ricerca = Ricerca()
        trovate = {}

        # 1) le novità che Deezer mette in evidenza, genere per genere
        conteggi = []
        for posto, chiave in enumerate(generi):
            nome, numero = config.USCITE_GENERI[chiave]
            if posto:
                await asyncio.sleep(PAUSA_FONTE)
            try:
                elenco = await self._chiedi_deezer(f"/editorial/{numero}/releases?limit=50", nome)
            except ErroreFonte as errore:
                ricerca.problemi.append(f"{nome}: {errore}")
                conteggi.append(f"{nome} non risponde")
                continue
            conteggi.append(f"{nome} {len(elenco)}")
            for uscita in elenco:
                trovate.setdefault(uscita.id, uscita)
        ricerca.note.append("Deezer, novità per genere: " + " · ".join(conteggi))
        if trovate or ricerca.problemi:  # se Deezer non risponde, riprovo al prossimo giro: inutile insistere
            ricerca.uscite = list(trovate.values())
            return ricerca

        # 2) Deezer ha risposto ma senza niente: provo l'elenco di tutti i generi
        await asyncio.sleep(PAUSA_FONTE)
        try:
            elenco = await self._chiedi_deezer("/editorial/0/releases?limit=50", "")
        except ErroreFonte as errore:
            ricerca.problemi.append(f"Deezer, tutti i generi: {errore}")
            ricerca.note.append("Deezer, novità di tutti i generi: non risponde")
        else:
            ricerca.note.append(f"Deezer, novità di tutti i generi: {len(elenco)}")
            for uscita in elenco:
                trovate.setdefault(uscita.id, uscita)
        if trovate:
            ricerca.uscite = list(trovate.values())
            return ricerca

        # 3) piano B: le classifiche album di Apple Music (hanno la data di uscita e i generi)
        ricerca.provato_apple = True
        apple, letti, risposte, ultimo_errore = {}, 0, 0, ""
        for posto, paese in enumerate(config.USCITE_PAESI_APPLE):
            if posto:
                await asyncio.sleep(PAUSA_FONTE)
            try:
                elenco, quanti = leggi_apple(await self.scarica(config.APPLE_FEED.format(paese=paese)), generi)
            except ErroreFonte as errore:
                ultimo_errore = str(errore)
                continue
            risposte += 1
            letti += quanti
            for uscita in elenco:
                apple.setdefault(uscita.id, uscita)
        paesi = len(config.USCITE_PAESI_APPLE)
        ricerca.note.append(
            f"Apple Music: {letti} album letti ({risposte} paesi su {paesi}), {len(apple)} dei generi scelti"
        )
        if risposte < paesi:
            ricerca.problemi.append(f"Apple Music: ha risposto in {risposte} paesi su {paesi} (ultimo errore: {ultimo_errore})")
        if apple:
            ricerca.uscite = list(apple.values())
            ricerca.fonte = "Apple Music"
        return ricerca

    async def paese_server(self):
        """Una riga che dice in che paese Deezer vede il server (aiuta a capire perché non dà novità), se me lo dice."""
        try:
            dati = await self.scarica(f"{config.DEEZER_API}/infos")
        except ErroreFonte:
            return None
        if not isinstance(dati, dict):
            return None
        nome = " ".join(str(dati.get("country") or dati.get("country_iso") or "").split())
        if not nome:
            return None
        riga = f"Deezer vede il server in: {tronca(nome, 40)}"
        if dati.get("open") is False:
            riga += " (lì Deezer non è attivo)"
        return riga

    async def giro(self, adesso: float, massimo: int = config.USCITE_PER_GIRO) -> Esito:
        """Un controllo completo: legge Deezer e pubblica le uscite nuove (non più di `massimo`)."""
        async with self._lock:
            self.db.scrivi_impostazione(K_ULTIMO, int(adesso))
            try:
                esito = await self._giro(adesso, massimo)
            except Exception:
                log.exception("Errore imprevisto nelle uscite dal mondo")
                esito = Esito(errore="Errore imprevisto: i dettagli sono nel file data/bot.log.")
            self.db.scrivi_impostazione(K_ESITO, tronca(esito.riassunto(), 600))  # entra sempre nei campi e nei messaggi
            self.db.scrivi_impostazione(K_NOTE, tronca(esito.dettagli(), 700))
        return esito

    async def _giro(self, adesso: float, massimo: int) -> Esito:
        esito = Esito()
        canale_id = _intero(self.db.leggi_impostazione(K_CANALE), 0)
        canale = await self._canale(canale_id) if canale_id else None
        if canale is None:
            esito.errore = "Non trovo più il canale scelto: impostalo di nuovo con `/uscite-gestione imposta`."
            return esito
        if permessi_mancanti(canale.permissions_for(canale.guild.me), PERMESSI_USCITE):
            esito.errore = f"Il bot non può scrivere in {canale.mention}: controlla i permessi (`/bot-controllo`)."
            return esito
        generi = self.generi_attivi()
        if not generi:
            esito.errore = "Nessun genere scelto: usa `/uscite-gestione generi`."
            return esito

        ricerca = await self.cerca(generi)
        trovate = ricerca.uscite
        esito.problemi, esito.note, esito.fonte = ricerca.problemi, ricerca.note, ricerca.fonte
        esito.trovate = len(trovate)
        if not trovate:
            if ricerca.problemi:
                fonti = "le fonti" if ricerca.provato_apple else "Deezer"
                esito.errore = f"Non riesco a leggere {fonti}: " + "; ".join(ricerca.problemi)
            else:
                paese = await self.paese_server()
                if paese:
                    esito.note.append(paese)
                esito.errore = "Deezer e Apple Music hanno risposto, ma senza nessuna uscita dei generi scelti."
            return esito

        oggi = calcoli.ora_roma(adesso).date()
        oggi_testo = oggi.isoformat()
        tetto = _intero(self.db.leggi_impostazione(K_MAX), config.USCITE_AL_GIORNO)
        fatte = self._pubblicate_oggi(oggi_testo)

        nuove, nomi_visti = [], set()
        for uscita in sorted(trovate, key=lambda u: u.data or oggi, reverse=True):  # prima le più recenti
            chiavi = chiavi_uscita(uscita)
            if chiavi[1] in nomi_visti or self.db.uscita_vista(FONTE, chiavi):
                continue
            nomi_visti.add(chiavi[1])
            if uscita.data and uscita.data > oggi:
                continue  # non è ancora uscita: la riprendo quando arriva il giorno
            if uscita.data and (oggi - uscita.data).days > config.USCITE_ETA_MASSIMA_GIORNI:
                self.db.segna_uscita(FONTE, chiavi, uscita.titolo, uscita.artista, False, now=adesso)
                continue  # troppo vecchia per essere una novità: la salto per sempre
            nuove.append((uscita, chiavi))
        esito.nuove = len(nuove)

        spazio = max(0, min(massimo, tetto - fatte))
        esito.limite_giorno = bool(nuove) and tetto - fatte <= 0
        for uscita, chiavi in nuove[:spazio]:
            try:
                messaggio = await canale.send(embed=costruisci_uscita(uscita))
            except discord.HTTPException as errore:
                log.warning("Non riesco a pubblicare l'uscita «%s»: %s", uscita.titolo, errore)
                esito.errore = f"Discord ha rifiutato un annuncio in {canale.mention}: controlla i permessi (`/bot-controllo`)."
                break
            self.db.segna_uscita(FONTE, chiavi, uscita.titolo, uscita.artista, True, now=adesso)
            esito.pubblicate += 1
            self.db.scrivi_impostazione(K_GIORNO, oggi_testo)
            self.db.scrivi_impostazione(K_OGGI, fatte + esito.pubblicate)
            for emoji in REAZIONI:
                try:
                    await messaggio.add_reaction(emoji)
                except discord.HTTPException:
                    break
            await asyncio.sleep(PAUSA_INVIO)

        self.db.pulisci_uscite(FONTE, adesso - CONSERVA_GIORNI * 86400)
        return esito

    async def controlla(self, adesso: float):
        """Se è accesa, è passato abbastanza tempo ed è un'ora decente, fa un controllo."""
        if self.db.leggi_impostazione(K_ATTIVA) != "1" or self._lock.locked():
            return
        ogni = _intero(self.db.leggi_impostazione(K_OGNI), config.USCITE_OGNI_ORE)
        if adesso - _intero(self.db.leggi_impostazione(K_ULTIMO), 0) < ogni * 3600:
            return
        inizio, fine = config.USCITE_ORE_ATTIVE
        if not inizio <= calcoli.ora_roma(adesso).hour < fine:
            return  # di notte non pubblico: il primo controllo dopo le 8 recupera
        esito = await self.giro(adesso)
        if esito.errore or esito.problemi:
            log.warning("Uscite dal mondo: %s | %s", esito.riassunto(), esito.dettagli().replace("\n", " "))
        else:
            log.info("Uscite dal mondo: %s", esito.riassunto())

    @tasks.loop(minutes=5)
    async def controllo(self):
        try:
            await self.controlla(time.time())
        except Exception:
            log.exception("Errore nel controllo delle uscite dal mondo")

    @controllo.before_loop
    async def prima_del_controllo(self):
        await self.bot.wait_until_ready()


async def setup(bot):
    await bot.add_cog(UsciteCog(bot))
