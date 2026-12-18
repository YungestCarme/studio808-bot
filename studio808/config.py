"""Impostazioni del bot Studio 808.

Se un giorno cambi il nome di un canale, modifica qui la parte corrispondente.
Non serve scrivere il nome completo: basta un pezzo (es. "beat-battle");
le emoji davanti al nome del canale vengono ignorate.
"""

from pathlib import Path

import discord

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
DB_PATH = DATA_DIR / "studio808.db"
LOG_PATH = DATA_DIR / "bot.log"
INVITO_PATH = DATA_DIR / "link-invito.txt"
ENV_PATH = BASE_DIR / ".env"

# Colori degli embed
COLORE = 0x8B5CF6  # viola Studio 808
COLORE_ORO = 0xF5B301  # risultati e vincitori
COLORE_ERRORE = 0xEF4444

# Emoji con cui si vota i beat della sfida
EMOJI_VOTO = "🔥"

# chiave interna -> pezzo del nome del canale su Discord
CANALI = {
    "beat-battle": "beat-battle",
    "presentazioni": "presentazioni",
    "nuove-uscite": "nuove-uscite",
    "cerco-cantante": "cerco-cantante",
    "cerco-producer": "cerco-producer",
    "cerco-strumentista": "cerco-strumentista",
    "mix-master": "richieste-mix-master",
    "social-post": "nuovi-post",
    "beat-showcase": "beat-showcase",
}

# Canali facoltativi: se nel server non c'è un canale con uno di questi pezzi nel nome,
# il bot usa il canale in cui scrivi il comando (nessun errore). Si guardano anche i forum.
# Un pezzo che inizia con "=" deve essere il nome intero del canale (emoji escluse).
CANALI_FACOLTATIVI = {
    "feedback-beat": ("feedback-beat", "feedback-beatmaker", "=feedback"),
    "feedback-producer": ("feedback-producer", "feedback-produzione", "feedback-mix", "=feedback"),
    "feedback-voce": ("feedback-voce", "feedback-cantant", "feedback-canto", "=feedback"),
    "vendita": ("vendita", "beat-store", "beatstore"),
}

# Comando /feedback: scelta -> (nome in italiano, chiave del canale)
TIPI_FEEDBACK = {
    "beat": ("🥁 Beat", "feedback-beat"),
    "producer": ("🎛️ Produzione e mix", "feedback-producer"),
    "voce": ("🎤 Voce e testi", "feedback-voce"),
}

# Comando /instagram (solo staff): le reazioni che il bot mette sotto l'annuncio di un nuovo post
INSTAGRAM_REAZIONI = ("🔥", "❤️")

# Beat della settimana: ogni domenica il bot guarda i beat postati nel canale "beat-showcase" (vedi CANALI)
# e risponde al più apprezzato con un messaggio di complimenti. Il voto è una reazione dei membri.
BEAT_SETTIMANA_GIORNO = 6  # 0 = lunedì ... 6 = domenica
BEAT_SETTIMANA_ORA = 19  # ora italiana
# Se il bot era spento all'ora giusta, può partire comunque fino a queste ore dopo (mai oltre la mezzanotte)
BEAT_SETTIMANA_FINESTRA_ORE = 5
BEAT_SETTIMANA_GIORNI = 7  # quanti giorni indietro guarda
BEAT_SETTIMANA_VOTI_MINIMI = 2  # voti (di persone diverse dall'autore) per poter vincere
BEAT_SETTIMANA_EMOJI = ("🔥", "❤️", "💯")  # le reazioni che contano come voto (una persona conta una volta sola)
BEAT_SETTIMANA_MESSAGGI_MAX = 300  # al massimo quanti messaggi legge dal canale

# Il canale dove i membri usano i comandi dei bot (se non esiste, il bot non lo nomina)
CANALE_COMANDI = "comandi-bot"

# Comando /cerco: scelta -> (nome in italiano, emoji, chiave del canale)
TIPI_CERCO = {
    "cantante": ("cantante", "🎤", "cerco-cantante"),
    "producer": ("producer", "🎛️", "cerco-producer"),
    "strumentista": ("strumentista", "🎸", "cerco-strumentista"),
    "mix-master": ("mix/mastering", "🎚️", "mix-master"),
}

# Chi può usare i comandi dello staff (oltre a chi ha i permessi di moderazione)
RUOLI_STAFF = ("Moderatore", "Admin", "Amministratore", "Staff")

# Ogni quanto (in secondi) un membro può usare di nuovo certi comandi
LIMITI = {
    "sfida": 5 * 60,
    "presentati": 24 * 3600,
    "uscita": 6 * 3600,
    "cerco": 6 * 3600,
    "feedback": 3 * 3600,
    "vendita": 3 * 3600,
    "quiz": 2 * 60,
}

# Domanda del giorno: orario predefinito (ora italiana) quando lo staff la attiva
ORA_DOMANDA = 18
# Se il bot era spento all'ora giusta, la domanda parte comunque entro queste ore
FINESTRA_DOMANDA_ORE = 6

# Quiz musicale: secondi per rispondere
DURATA_QUIZ = 30

# Uscite dal mondo: il bot legge le novità musicali di Deezer (servizio gratuito, senza chiavi)
DEEZER_API = "https://api.deezer.com"
# chiave -> (nome in italiano, numero del genere su Deezer)
USCITE_GENERI = {
    "hiphop": ("Hip-hop / Rap", 116),
    "pop": ("Pop", 132),
    "rnb": ("R&B", 165),
    "elettronica": ("Elettronica", 106),
}
USCITE_GENERI_PREDEFINITI = ("hiphop", "pop", "rnb", "elettronica")
# Piano B, se Deezer non dà novità dal paese del server: le classifiche album di Apple Music (feed pubblico, senza chiavi).
# {paese} è la vetrina (us, it...). Ogni album ha la data di uscita e i generi: tengo solo quelli recenti dei generi scelti.
APPLE_FEED = "https://rss.marketingtools.apple.com/api/v2/{paese}/music/most-played/50/albums.json"
USCITE_PAESI_APPLE = ("us", "gb", "it", "fr", "de", "es", "br", "mx")
# chiave del genere -> numeri dei generi su Apple Music (18 hip-hop/rap, 14 pop, 15 R&B/soul, 7 elettronica, 17 dance)
USCITE_GENERI_APPLE = {
    "hiphop": ("18",),
    "pop": ("14",),
    "rnb": ("15",),
    "elettronica": ("7", "17"),
}
USCITE_OGNI_ORE = 3  # ogni quante ore controlla Deezer
USCITE_AL_GIORNO = 6  # al massimo quante uscite pubblica ogni giorno
USCITE_PER_GIRO = 3  # al massimo quante ne pubblica a ogni controllo
USCITE_PER_GIRO_MANUALE = 5  # quando lo staff accende la funzione o controlla a mano
USCITE_ETA_MASSIMA_GIORNI = 14  # più vecchie di così non sono "nuove": le salta
USCITE_ORE_ATTIVE = (8, 23)  # pubblica solo tra le 08:00 e le 23:00 (ora italiana)
USCITE_TIMEOUT = 15  # secondi di attesa massima per ogni risposta di Deezer

# Permessi che servono al bot (usati nel link per aggiungerlo al server)
PERMESSI_BOT = discord.Permissions(
    view_channel=True,
    send_messages=True,
    embed_links=True,
    attach_files=True,
    read_message_history=True,
    add_reactions=True,
    create_public_threads=True,
    send_messages_in_threads=True,
)
