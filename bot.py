"""Punto di partenza del bot. Sul PC si avvia con avvia.bat, su un host con start.py."""

import sys

if sys.version_info < (3, 10):
    print("Serve Python 3.10 o più recente.")
    print("Sul PC: installa l'ultima versione da python.org e riprova.")
    print("Su un host: nelle impostazioni del server scegli Python 3.11 o più nuovo.")
    raise SystemExit(1)

from studio808.avvio import assicura_dipendenze

assicura_dipendenze()

from studio808.app import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
