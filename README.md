# Studio 808 Bot

Bot Discord della community **Studio 808**: producer, beatmaker, cantanti, DJ e tutti i ruoli del mondo musicale.
Scritto in Python con [discord.py](https://discordpy.readthedocs.io/).

## Cosa fa

Comandi per la community (sfida settimanale, quiz musicale, domanda del giorno, uscite musicali dal mondo,
presentazioni, feedback, beat in vendita, beat della settimana, annuncio dei nuovi post di Instagram) e strumenti da producer
(BPM, tonalità, accordi, frequenza delle 808, loudness e altri).
L'elenco completo è in [`LEGGIMI.txt`](LEGGIMI.txt) e, nel server, con `/aiuto`.

## Com'è fatto

- `studio808/`: il pacchetto del bot (`cogs/` contiene i gruppi di comandi)
- `bot.py`: avvio
- `start.py`: il bot intero in un solo file, generato da `tools/build_host.py` (serve agli host gratuiti)
- `tests/`: i test (`python -m pytest -q`)

## Il token

Il token del bot **non è mai** in questo repository. Sta solo nelle variabili del server (`DISCORD_TOKEN`)
oppure nel file `.env` locale, che git ignora.

## Aggiornare il bot

1. Modifica il codice e alza `__version__` in `studio808/__init__.py`.
2. `python -m pytest -q` (devono passare tutti i test).
3. `python tools/build_host.py` rigenera `start.py`.
4. Commit e push su `main`.
5. Sul server, al prossimo riavvio, il bot scarica da solo l'ultima versione da questo repository.

Per chi lavora con Claude: le note operative sono in [`CLAUDE.md`](CLAUDE.md).
