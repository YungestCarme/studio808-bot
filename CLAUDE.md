# Studio 808 Bot: note per chi ci lavora

Bot Discord in Python (discord.py 2.x, SQLite) per la community «Studio 808».
L'amministratore parla italiano, preferisce risposte brevi e passaggi semplici, uno alla volta.

## Comandi utili

- Test: `python -m pytest -q` (devono passare tutti)
- Creare `start.py`: `python tools/build_host.py` (scrive `start.py` nella radice del repository)
- La versione è in `studio808/__init__.py` (`__version__`): va alzata a ogni rilascio.
- Il codice e `start.py` vanno nello stesso commit (la «versione del pacchetto» in `start.py` è l'impronta del codice).

## Come arriva in produzione (Wispbyte)

1. Si modifica il codice, si alza la versione, passano i test, si rigenera `start.py`.
2. Commit e push su `main`.
3. Sul server Wispbyte il comando di avvio, a ogni avvio, scarica da questo repository l'ultima versione
   (`git fetch` e `git reset --hard`: tocca solo i file del repository, mai `.env` e `data/`).
   Se GitHub non risponde parte la versione già presente. Poi `start.py` apre i file del bot se la versione è cambiata.
4. Per mettere online l'aggiornamento serve un Restart del server dalla console Wispbyte. Si fa solo con il consenso
   dell'amministratore: il bot resta spento circa un minuto.
5. Si controlla la console: deve comparire `=== Studio 808 Bot vX.Y.Z ===` con la versione nuova e «N comandi pronti».

## Regole

- Mai nel repository: il token (`DISCORD_TOKEN`), il file `.env`, la cartella `data/` (database).
  Non chiedere mai all'utente di incollare token o password in chat: li scrive lui nei campi giusti.
- Il repository è pubblico: niente dati personali, niente ID o link privati.
- I nomi dei canali che il bot cerca sono in `studio808/config.py` (`CANALI`). `PERMESSI_PER_CANALE`
  in `studio808/utilita.py` deve avere le stesse chiavi (c'è un test).
- Quando cambiano i comandi: aggiornare `LEGGIMI.txt`, l'elenco di `/aiuto` in `studio808/cogs/gestione.py`
  e `tests/test_comandi.py`.
- Gli annunci nel server non devono mai usare `@everyone`, salvo richiesta esplicita dell'amministratore.
