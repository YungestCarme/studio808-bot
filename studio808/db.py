"""Archivio del bot (un piccolo file SQLite nella cartella data/)."""

import json
import sqlite3
import time
from pathlib import Path

# Promemoria "ultime 24 ore": solo se la sfida dura almeno 2 giorni
PROMEMORIA_PRIMA = 24 * 3600
DURATA_MINIMA_PROMEMORIA = 48 * 3600


class SfidaGiaAperta(Exception):
    """Esiste già una sfida aperta in questo server."""


SCHEMA = """
CREATE TABLE IF NOT EXISTS sfide (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id INTEGER NOT NULL,
    channel_id INTEGER NOT NULL,
    message_id INTEGER,
    tema TEXT NOT NULL,
    dettagli TEXT,
    premio TEXT,
    creata_da INTEGER,
    creata_il INTEGER NOT NULL,
    scade_il INTEGER NOT NULL,
    promemoria_il INTEGER,
    promemoria_inviato INTEGER NOT NULL DEFAULT 0,
    stato TEXT NOT NULL DEFAULT 'aperta',
    chiusa_il INTEGER
);

CREATE TABLE IF NOT EXISTS partecipazioni (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sfida_id INTEGER NOT NULL REFERENCES sfide(id) ON DELETE CASCADE,
    user_id INTEGER NOT NULL,
    channel_id INTEGER NOT NULL,
    message_id INTEGER NOT NULL,
    titolo TEXT,
    creata_il INTEGER NOT NULL,
    UNIQUE (sfida_id, user_id)
);

CREATE TABLE IF NOT EXISTS vincitori (
    sfida_id INTEGER NOT NULL REFERENCES sfide(id) ON DELETE CASCADE,
    user_id INTEGER NOT NULL,
    voti INTEGER NOT NULL,
    PRIMARY KEY (sfida_id, user_id)
);

CREATE TABLE IF NOT EXISTS limiti (
    user_id INTEGER NOT NULL,
    tipo TEXT NOT NULL,
    ultimo INTEGER NOT NULL,
    PRIMARY KEY (user_id, tipo)
);

CREATE TABLE IF NOT EXISTS impostazioni (
    chiave TEXT PRIMARY KEY,
    valore TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS profili (
    user_id INTEGER PRIMARY KEY,
    nome TEXT NOT NULL,
    ruolo TEXT NOT NULL DEFAULT '',
    generi TEXT NOT NULL DEFAULT '',
    strumenti TEXT NOT NULL DEFAULT '',
    link TEXT NOT NULL DEFAULT '',
    aggiornato_il INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS feedback_post (
    message_id INTEGER PRIMARY KEY,
    channel_id INTEGER NOT NULL,
    autore_id INTEGER NOT NULL,
    titolo TEXT NOT NULL,
    creato_il INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS feedback_voti (
    message_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    scelta TEXT NOT NULL,
    PRIMARY KEY (message_id, user_id)
);

CREATE TABLE IF NOT EXISTS quiz_attivi (
    message_id INTEGER PRIMARY KEY,
    channel_id INTEGER NOT NULL,
    domanda_idx INTEGER NOT NULL,
    ordine TEXT NOT NULL,
    creato_da INTEGER,
    scade_il INTEGER NOT NULL,
    chiuso INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS quiz_risposte (
    message_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    scelta INTEGER NOT NULL,
    risposto_il INTEGER NOT NULL,
    PRIMARY KEY (message_id, user_id)
);

CREATE TABLE IF NOT EXISTS quiz_punteggi (
    user_id INTEGER PRIMARY KEY,
    punti INTEGER NOT NULL DEFAULT 0,
    giuste INTEGER NOT NULL DEFAULT 0,
    giocate INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS uscite_viste (
    fonte TEXT NOT NULL,
    chiave TEXT NOT NULL,
    titolo TEXT NOT NULL DEFAULT '',
    artista TEXT NOT NULL DEFAULT '',
    pubblicata INTEGER NOT NULL DEFAULT 0,
    visto_il INTEGER NOT NULL,
    PRIMARY KEY (fonte, chiave)
);
"""


def _ora(now):
    return int(time.time() if now is None else now)


class Database:
    def __init__(self, percorso):
        self.percorso = str(percorso)
        if self.percorso != ":memory:":
            Path(self.percorso).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(self.percorso)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    def close(self):
        self.conn.close()

    # ------------------------------------------------------------------ sfide

    def crea_sfida(self, guild_id, channel_id, tema, scade_il, creata_da=None, dettagli=None, premio=None, now=None):
        adesso = _ora(now)
        with self.conn:
            aperta = self.conn.execute(
                "SELECT 1 FROM sfide WHERE guild_id = ? AND stato = 'aperta'", (guild_id,)
            ).fetchone()
            if aperta:
                raise SfidaGiaAperta()
            promemoria = None
            if scade_il - adesso >= DURATA_MINIMA_PROMEMORIA:
                promemoria = scade_il - PROMEMORIA_PRIMA
            cur = self.conn.execute(
                "INSERT INTO sfide (guild_id, channel_id, tema, dettagli, premio, creata_da, creata_il,"
                " scade_il, promemoria_il) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (guild_id, channel_id, tema, dettagli, premio, creata_da, adesso, scade_il, promemoria),
            )
            return cur.lastrowid

    def imposta_messaggio_sfida(self, sfida_id, message_id):
        with self.conn:
            self.conn.execute("UPDATE sfide SET message_id = ? WHERE id = ?", (message_id, sfida_id))

    def sfida_per_id(self, sfida_id):
        return self.conn.execute("SELECT * FROM sfide WHERE id = ?", (sfida_id,)).fetchone()

    def sfida_aperta(self, guild_id):
        return self.conn.execute(
            "SELECT * FROM sfide WHERE guild_id = ? AND stato = 'aperta' ORDER BY id DESC LIMIT 1",
            (guild_id,),
        ).fetchone()

    def sfide_scadute(self, now=None):
        return self.conn.execute(
            "SELECT * FROM sfide WHERE stato = 'aperta' AND scade_il <= ? ORDER BY scade_il", (_ora(now),)
        ).fetchall()

    def sfide_da_ricordare(self, now=None):
        adesso = _ora(now)
        return self.conn.execute(
            "SELECT * FROM sfide WHERE stato = 'aperta' AND promemoria_inviato = 0"
            " AND promemoria_il IS NOT NULL AND promemoria_il <= ? AND scade_il > ?",
            (adesso, adesso),
        ).fetchall()

    def segna_promemoria(self, sfida_id):
        with self.conn:
            self.conn.execute("UPDATE sfide SET promemoria_inviato = 1 WHERE id = ?", (sfida_id,))

    def chiudi_sfida(self, sfida_id, stato="chiusa", now=None):
        """Chiude la sfida. Restituisce False se non era più aperta."""
        with self.conn:
            cur = self.conn.execute(
                "UPDATE sfide SET stato = ?, chiusa_il = ? WHERE id = ? AND stato = 'aperta'",
                (stato, _ora(now), sfida_id),
            )
            return cur.rowcount > 0

    # --------------------------------------------------------- partecipazioni

    def salva_partecipazione(self, sfida_id, user_id, channel_id, message_id, titolo=None, now=None):
        """Salva (o sostituisce) il beat di un utente. Restituisce l'id del vecchio messaggio, se c'era."""
        with self.conn:
            vecchio = self.conn.execute(
                "SELECT message_id FROM partecipazioni WHERE sfida_id = ? AND user_id = ?", (sfida_id, user_id)
            ).fetchone()
            self.conn.execute(
                "INSERT INTO partecipazioni (sfida_id, user_id, channel_id, message_id, titolo, creata_il)"
                " VALUES (?, ?, ?, ?, ?, ?)"
                " ON CONFLICT (sfida_id, user_id) DO UPDATE SET channel_id = excluded.channel_id,"
                " message_id = excluded.message_id, titolo = excluded.titolo, creata_il = excluded.creata_il",
                (sfida_id, user_id, channel_id, message_id, titolo, _ora(now)),
            )
        return vecchio["message_id"] if vecchio else None

    def partecipazioni(self, sfida_id):
        return self.conn.execute(
            "SELECT * FROM partecipazioni WHERE sfida_id = ? ORDER BY creata_il, id", (sfida_id,)
        ).fetchall()

    def numero_partecipanti(self, sfida_id):
        riga = self.conn.execute(
            "SELECT COUNT(*) AS n FROM partecipazioni WHERE sfida_id = ?", (sfida_id,)
        ).fetchone()
        return riga["n"]

    # ------------------------------------------------------------- vincitori

    def salva_vincitori(self, sfida_id, vincitori):
        """vincitori: lista di (user_id, voti)."""
        with self.conn:
            for user_id, voti in vincitori:
                self.conn.execute(
                    "INSERT OR REPLACE INTO vincitori (sfida_id, user_id, voti) VALUES (?, ?, ?)",
                    (sfida_id, user_id, voti),
                )

    def classifica(self, guild_id, limite=10):
        return self.conn.execute(
            "SELECT v.user_id AS user_id, COUNT(*) AS vittorie, SUM(v.voti) AS voti"
            " FROM vincitori v JOIN sfide s ON s.id = v.sfida_id"
            " WHERE s.guild_id = ?"
            " GROUP BY v.user_id"
            " ORDER BY vittorie DESC, voti DESC, MIN(s.chiusa_il) ASC"
            " LIMIT ?",
            (guild_id, limite),
        ).fetchall()

    # ---------------------------------------------------------------- limiti

    def secondi_di_attesa(self, user_id, tipo, intervallo, now=None):
        """Quanti secondi deve ancora aspettare l'utente (0 = può procedere)."""
        riga = self.conn.execute(
            "SELECT ultimo FROM limiti WHERE user_id = ? AND tipo = ?", (user_id, tipo)
        ).fetchone()
        if not riga:
            return 0
        return max(0, riga["ultimo"] + intervallo - _ora(now))

    def segna_uso(self, user_id, tipo, now=None):
        with self.conn:
            self.conn.execute(
                "INSERT INTO limiti (user_id, tipo, ultimo) VALUES (?, ?, ?)"
                " ON CONFLICT (user_id, tipo) DO UPDATE SET ultimo = excluded.ultimo",
                (user_id, tipo, _ora(now)),
            )

    # --------------------------------------------------------- impostazioni

    def leggi_impostazione(self, chiave, predefinito=None):
        riga = self.conn.execute("SELECT valore FROM impostazioni WHERE chiave = ?", (chiave,)).fetchone()
        return riga["valore"] if riga else predefinito

    def scrivi_impostazione(self, chiave, valore):
        with self.conn:
            self.conn.execute(
                "INSERT INTO impostazioni (chiave, valore) VALUES (?, ?)"
                " ON CONFLICT (chiave) DO UPDATE SET valore = excluded.valore",
                (chiave, str(valore)),
            )

    def cancella_impostazione(self, chiave):
        with self.conn:
            self.conn.execute("DELETE FROM impostazioni WHERE chiave = ?", (chiave,))

    def leggi_lista(self, chiave):
        """Una lista di numeri interi salvata con scrivi_lista (vuota se manca o è rovinata)."""
        try:
            valori = json.loads(self.leggi_impostazione(chiave, "[]"))
        except ValueError:
            return []
        return [v for v in valori if isinstance(v, int)] if isinstance(valori, list) else []

    def scrivi_lista(self, chiave, valori):
        self.scrivi_impostazione(chiave, json.dumps(list(valori)))

    # --------------------------------------------------------------- profili

    def salva_profilo(self, user_id, nome, ruolo="", generi="", strumenti="", link="", now=None):
        with self.conn:
            self.conn.execute(
                "INSERT INTO profili (user_id, nome, ruolo, generi, strumenti, link, aggiornato_il)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)"
                " ON CONFLICT (user_id) DO UPDATE SET nome = excluded.nome, ruolo = excluded.ruolo,"
                " generi = excluded.generi, strumenti = excluded.strumenti, link = excluded.link,"
                " aggiornato_il = excluded.aggiornato_il",
                (user_id, nome, ruolo, generi, strumenti, link, _ora(now)),
            )

    def profilo(self, user_id):
        return self.conn.execute("SELECT * FROM profili WHERE user_id = ?", (user_id,)).fetchone()

    def elimina_profilo(self, user_id) -> bool:
        with self.conn:
            return self.conn.execute("DELETE FROM profili WHERE user_id = ?", (user_id,)).rowcount > 0

    # -------------------------------------------------------------- feedback

    def crea_feedback(self, message_id, channel_id, autore_id, titolo, now=None):
        with self.conn:
            self.conn.execute(
                "INSERT OR REPLACE INTO feedback_post (message_id, channel_id, autore_id, titolo, creato_il)"
                " VALUES (?, ?, ?, ?, ?)",
                (message_id, channel_id, autore_id, titolo, _ora(now)),
            )

    def feedback(self, message_id):
        return self.conn.execute("SELECT * FROM feedback_post WHERE message_id = ?", (message_id,)).fetchone()

    def vota_feedback(self, message_id, user_id, scelta):
        """Un voto per persona. Stesso pulsante due volte = ritira il voto. Restituisce la scelta attuale o None."""
        with self.conn:
            riga = self.conn.execute(
                "SELECT scelta FROM feedback_voti WHERE message_id = ? AND user_id = ?", (message_id, user_id)
            ).fetchone()
            if riga and riga["scelta"] == scelta:
                self.conn.execute(
                    "DELETE FROM feedback_voti WHERE message_id = ? AND user_id = ?", (message_id, user_id)
                )
                return None
            self.conn.execute(
                "INSERT INTO feedback_voti (message_id, user_id, scelta) VALUES (?, ?, ?)"
                " ON CONFLICT (message_id, user_id) DO UPDATE SET scelta = excluded.scelta",
                (message_id, user_id, scelta),
            )
            return scelta

    def voti_feedback(self, message_id):
        """{scelta: quanti}"""
        righe = self.conn.execute(
            "SELECT scelta, COUNT(*) AS n FROM feedback_voti WHERE message_id = ? GROUP BY scelta", (message_id,)
        ).fetchall()
        return {r["scelta"]: r["n"] for r in righe}

    # ------------------------------------------------------------------ quiz

    def crea_quiz(self, message_id, channel_id, domanda_idx, ordine, scade_il, creato_da=None):
        with self.conn:
            self.conn.execute(
                "INSERT OR REPLACE INTO quiz_attivi (message_id, channel_id, domanda_idx, ordine, creato_da, scade_il)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (message_id, channel_id, domanda_idx, json.dumps(list(ordine)), creato_da, scade_il),
            )

    def quiz(self, message_id):
        return self.conn.execute("SELECT * FROM quiz_attivi WHERE message_id = ?", (message_id,)).fetchone()

    def quiz_aperto_nel_canale(self, channel_id):
        return self.conn.execute(
            "SELECT * FROM quiz_attivi WHERE channel_id = ? AND chiuso = 0 ORDER BY message_id DESC LIMIT 1",
            (channel_id,),
        ).fetchone()

    def quiz_scaduti(self, now=None):
        return self.conn.execute(
            "SELECT * FROM quiz_attivi WHERE chiuso = 0 AND scade_il <= ? ORDER BY scade_il", (_ora(now),)
        ).fetchall()

    def rispondi_quiz(self, message_id, user_id, scelta, now=None) -> bool:
        """Registra la risposta. False se questa persona aveva già risposto (la prima conta)."""
        with self.conn:
            cur = self.conn.execute(
                "INSERT OR IGNORE INTO quiz_risposte (message_id, user_id, scelta, risposto_il) VALUES (?, ?, ?, ?)",
                (message_id, user_id, scelta, _ora(now)),
            )
            return cur.rowcount > 0

    def risposte_quiz(self, message_id):
        """Le risposte in ordine di arrivo."""
        return self.conn.execute(
            "SELECT user_id, scelta FROM quiz_risposte WHERE message_id = ? ORDER BY rowid", (message_id,)
        ).fetchall()

    def chiudi_quiz(self, message_id) -> bool:
        """Segna il quiz come chiuso. False se qualcuno l'aveva già chiuso (così i punti si danno una volta sola)."""
        with self.conn:
            cur = self.conn.execute(
                "UPDATE quiz_attivi SET chiuso = 1 WHERE message_id = ? AND chiuso = 0", (message_id,)
            )
            return cur.rowcount > 0

    def assegna_punti_quiz(self, risultati):
        """risultati: lista di (user_id, punti, giusta?). Tutti hanno giocato; chi ha indovinato conta una giusta."""
        with self.conn:
            for user_id, punti, giusta in risultati:
                self.conn.execute(
                    "INSERT INTO quiz_punteggi (user_id, punti, giuste, giocate) VALUES (?, ?, ?, 1)"
                    " ON CONFLICT (user_id) DO UPDATE SET punti = punti + excluded.punti,"
                    " giuste = giuste + excluded.giuste, giocate = giocate + 1",
                    (user_id, punti, 1 if giusta else 0),
                )

    def classifica_quiz(self, limite=10):
        return self.conn.execute(
            "SELECT user_id, punti, giuste, giocate FROM quiz_punteggi"
            " ORDER BY punti DESC, giuste DESC, giocate ASC, user_id ASC LIMIT ?",
            (limite,),
        ).fetchall()

    def punteggio_quiz(self, user_id):
        return self.conn.execute("SELECT * FROM quiz_punteggi WHERE user_id = ?", (user_id,)).fetchone()

    # --------------------------------------------------------- uscite dal mondo

    def uscita_vista(self, fonte, chiavi) -> bool:
        """True se almeno una delle chiavi (numero dell'uscita, nome artista+titolo) è già stata vista."""
        chiavi = list(chiavi)
        if not chiavi:
            return False
        segnaposto = ",".join("?" * len(chiavi))
        riga = self.conn.execute(
            f"SELECT 1 FROM uscite_viste WHERE fonte = ? AND chiave IN ({segnaposto}) LIMIT 1", (fonte, *chiavi)
        ).fetchone()
        return riga is not None

    def segna_uscita(self, fonte, chiavi, titolo, artista, pubblicata, now=None):
        """Ricorda l'uscita (con tutte le sue chiavi) così non viene più riproposta. Titolo e artista solo sulla prima."""
        adesso = _ora(now)
        with self.conn:
            for posto, chiave in enumerate(chiavi):
                self.conn.execute(
                    "INSERT OR IGNORE INTO uscite_viste (fonte, chiave, titolo, artista, pubblicata, visto_il)"
                    " VALUES (?, ?, ?, ?, ?, ?)",
                    (fonte, chiave, titolo if posto == 0 else "", artista if posto == 0 else "", 1 if pubblicata else 0, adesso),
                )

    def ultima_uscita_pubblicata(self, fonte):
        return self.conn.execute(
            "SELECT titolo, artista, visto_il FROM uscite_viste"
            " WHERE fonte = ? AND pubblicata = 1 AND titolo != '' ORDER BY visto_il DESC, rowid DESC LIMIT 1",
            (fonte,),
        ).fetchone()

    def pulisci_uscite(self, fonte, prima_di) -> int:
        """Dimentica le uscite viste prima di quel momento (l'archivio non cresce per sempre)."""
        with self.conn:
            return self.conn.execute(
                "DELETE FROM uscite_viste WHERE fonte = ? AND visto_il < ?", (fonte, int(prima_di))
            ).rowcount
