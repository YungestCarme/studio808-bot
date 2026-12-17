"""Testi e domande del bot (senza Discord dentro): domande del giorno, quiz musicale, nomi d'arte."""

import random
from dataclasses import dataclass

# ----------------------------------------------------------------------------
# Scelta senza ripetizioni
# ----------------------------------------------------------------------------


def scegli_indice(totale: int, usati, rng=None):
    """Sceglie a caso un elemento non ancora usato. Quando sono finiti tutti, si ricomincia da capo.

    Restituisce (indice, nuova lista degli indici usati).
    """
    rng = rng or random.Random()
    usati = [i for i in usati if isinstance(i, int) and 0 <= i < totale]
    liberi = [i for i in range(totale) if i not in usati]
    if not liberi:
        usati, liberi = [], list(range(totale))
    scelto = rng.choice(liberi)
    return scelto, usati + [scelto]


# ----------------------------------------------------------------------------
# Domanda del giorno
# ----------------------------------------------------------------------------


@dataclass(frozen=True)
class Domanda:
    testo: str
    scelte: tuple = ()  # se ci sono due scelte, il bot aggiunge 1️⃣ e 2️⃣ per votare


def _aperte(*testi):
    return [Domanda(t) for t in testi]


def _o(testo, a, b):
    return Domanda(testo, (a, b))


DOMANDE_GIORNO = _aperte(
    "Qual è la prima canzone che hai ascoltato fino a consumarla?",
    "Qual è il plugin o lo strumento senza cui non riusciresti a produrre?",
    "Che DAW usi e cosa ti piace di più di quella?",
    "Qual è l'ultimo beat che hai iniziato e non hai ancora finito? Raccontaci l'idea!",
    "Quale artista ti ha fatto venire voglia di fare musica?",
    "Se potessi produrre un beat per qualsiasi artista, vivo o no, chi sceglieresti?",
    "Qual è il tuo trucco preferito per sbloccarti quando non hai idee?",
    "A che ora del giorno produci meglio: mattina, pomeriggio o notte?",
    "Qual è il suono (un kick, uno snare, un campione...) che ti ha cambiato la vita?",
    "Una sola canzone da portare su un'isola deserta: quale?",
    "Qual è l'errore di mix che facevi all'inizio e che ora non fai più?",
    "Cosa ascolti per caricarti prima di una sessione in studio?",
    "Qual è il tuo ricordo musicale più bello? Un concerto, una canzone, una serata...",
    "Qual è la collaborazione che ti ha insegnato di più?",
    "Qual è il consiglio migliore che hai ricevuto sulla musica?",
    "Che strumento vero ti piacerebbe imparare a suonare?",
    "Qual è la canzone che ti fa sempre venire i brividi?",
    "Quanto tempo ci metti di solito a finire un beat, dall'idea al mix?",
    "Il tuo rituale prima di iniziare a produrre? Caffè, playlist, luci spente...",
    "Qual è la cosa più strana che hai campionato (sampled)?",
    "Quale album riascolteresti adesso dall'inizio alla fine?",
    "Se dovessi dare un titolo al tuo ultimo mese in musica, quale sarebbe?",
    "Qual è il tuo plugin gratuito preferito?",
    "Cosa ami di più della produzione: melodia, drum, mix o master?",
    "Qual è la parte della produzione che rimandi sempre?",
    "Cuffie o monitor? Cosa usi per mixare e perché?",
    "Qual è la tua regola d'oro per registrare le voci? Ci servono i trucchi!",
    "Dicci un tuo punto di forza, senza modestia! 💪",
    "Una canzone che pochi conoscono ma che tutti dovrebbero ascoltare: titolo e artista!",
    "Qual è l'ultimo brano che hai scoperto e ti ha sorpreso?",
    "Qual è il tuo genere preferito da produrre e quale vorresti provare?",
    "Nei tuoi progetti ci sono pochi elementi o tanti strati? Quante tracce di solito?",
    "Hai un 808 o un kick preferito? Descrivicelo!",
    "Qual è il momento in cui hai pensato: «ok, questa è la mia strada»?",
    "Preferisci lavorare da solo o in studio con altri? Come ti trovi meglio?",
    "Cosa vorresti che qualcuno ti avesse spiegato quando hai iniziato?",
    "Raccontaci il tuo nome d'arte: da dove viene?",
    "Qual è il tuo obiettivo musicale per i prossimi 3 mesi?",
    "Come organizzi i tuoi progetti e i tuoi file? Ordine maniacale o caos creativo?",
    "Quale emozione cerchi di trasmettere di più con la tua musica?",
    "Cosa ti ispira di più: film, videogiochi, città, persone, sogni...?",
    "Una canzone con un testo che ti rappresenta?",
    "Quando un beat non ti convince più dopo 10 ore, cosa fai? Lo butti, lo riprendi domani o lo rivoluzioni?",
    "Qual è la prima cosa che aggiungi a un loop quando vuoi farlo suonare «pieno»?",
    "Se il tuo ultimo beat fosse un posto, che posto sarebbe?",
) + [
    _o("Meglio un 808 pulito e profondo o un 808 distorto e aggressivo?", "808 pulito e profondo", "808 distorto e aggressivo"),
    _o("Hi-hat veloci a raffica o groove lento e pesante?", "Hi-hat a raffica", "Groove lento e pesante"),
    _o("Voci: tante take da assemblare o una sola take buona?", "Tante take", "Una take buona"),
    _o("Mixi di più in cuffia o sui monitor?", "In cuffia", "Sui monitor"),
    _o("Parti dalla melodia o dalla batteria?", "Dalla melodia", "Dalla batteria"),
    _o("Campioni da dischi vecchi o suoni di sintetizzatore da zero?", "Campioni da dischi", "Sintetizzatori da zero"),
    _o("Un beat finito in un'ora o rifinito per una settimana?", "Finito in un'ora", "Rifinito per una settimana"),
    _o("Meglio un ritornello orecchiabile o una strofa super tecnica?", "Ritornello orecchiabile", "Strofa tecnica"),
    _o("Studio di notte o studio all'alba?", "Di notte", "All'alba"),
    _o("Collaborazioni online o in studio dal vivo?", "Online", "Dal vivo"),
    _o("Autotune come effetto creativo o voce al naturale?", "Autotune creativo", "Voce al naturale"),
    _o("Boom bap anni '90 o trap moderna?", "Boom bap anni '90", "Trap moderna"),
    _o("Una hit che esplode adesso o un classico che dura vent'anni?", "Una hit adesso", "Un classico per sempre"),
    _o("Concerto in un piccolo club o in un grande festival?", "Piccolo club", "Grande festival"),
    _o("Meglio chiudere un brano in fretta o lasciarlo «maturare» per mesi?", "Chiuderlo in fretta", "Farlo maturare"),
]


# ----------------------------------------------------------------------------
# Quiz musicale
# ----------------------------------------------------------------------------

TEORIA = "🎼 Teoria"
PRODUZIONE = "🎛️ Produzione e mix"
STORIA = "📜 Storia e strumenti"


@dataclass(frozen=True)
class Quiz:
    categoria: str
    domanda: str
    opzioni: tuple  # 4 risposte; la prima di queste è sempre quella giusta (il bot le mescola)
    spiegazione: str


def _q(categoria, domanda, giusta, sbagliate, spiegazione):
    return Quiz(categoria, domanda, (giusta, *sbagliate), spiegazione)


QUIZ = [
    # ----------------------------------------------------------------- teoria
    _q(TEORIA, "Quante note diverse ha una scala maggiore (senza ripetere la prima in cima)?",
       "7", ("5", "8", "12"),
       "Sono 7 (Do–Re–Mi–Fa–Sol–La–Si): l'ottava nota è di nuovo il Do."),
    _q(TEORIA, "Quanti semitoni ci sono in un'ottava?",
       "12", ("8", "10", "14"),
       "Sono 12: tutti i tasti, bianchi e neri, da un Do al Do successivo."),
    _q(TEORIA, "Qual è la relativa minore di Do maggiore?",
       "La minore", ("Mi minore", "Re minore", "Sol minore"),
       "Le due tonalità hanno le stesse note: la relativa minore parte dal sesto grado, il La."),
    _q(TEORIA, "Quali note formano l'accordo di Do maggiore?",
       "Do – Mi – Sol", ("Do – Re – Mi", "Do – Fa – La", "Do – Mi♭ – Sol"),
       "Fondamentale, terza maggiore e quinta: Do, Mi, Sol. Con il Mi♭ sarebbe un accordo minore."),
    _q(TEORIA, "Come si chiama l'intervallo tra Do e Sol?",
       "Quinta giusta", ("Terza maggiore", "Quarta giusta", "Sesta minore"),
       "Do–Sol sono 7 semitoni: una quinta giusta."),
    _q(TEORIA, "In un tempo di 4/4, quanti quarti ci sono in una battuta?",
       "4", ("2", "3", "8"),
       "Il numero in alto dice quanti movimenti ci sono, quello in basso di che valore: 4 quarti."),
    _q(TEORIA, "Cosa significa BPM?",
       "Battiti per minuto", ("Basso per melodia", "Beat per mix", "Bit per messaggio"),
       "BPM sta per beats per minute: quanti battiti (quarti) passano in un minuto."),
    _q(TEORIA, "Quale scala maggiore non ha né diesis né bemolle?",
       "Do maggiore", ("Sol maggiore", "Fa maggiore", "Re maggiore"),
       "Do maggiore usa solo i tasti bianchi del pianoforte."),
    _q(TEORIA, "Quante note ha una scala pentatonica?",
       "5", ("4", "6", "7"),
       "«Penta» significa cinque: è la scala di tantissimi riff, melodie e assoli."),
    _q(TEORIA, "Da quanti semitoni è formato il tritono?",
       "6", ("4", "5", "7"),
       "Il tritono sono 6 semitoni, esattamente mezza ottava (per esempio Do–Fa♯)."),
    _q(TEORIA, "Qual è il quinto grado (la dominante) della scala di Do maggiore?",
       "Sol", ("Fa", "La", "Si"),
       "Do(1) Re(2) Mi(3) Fa(4) Sol(5): il Sol è la dominante."),
    _q(TEORIA, "A quale frequenza è accordato di solito il La centrale (A4)?",
       "440 Hz", ("220 Hz", "330 Hz", "880 Hz"),
       "Il La a 440 Hz è il riferimento standard per accordare strumenti e plugin."),
    _q(TEORIA, "Rispetto a un accordo maggiore, un accordo minore ha la terza...",
       "abbassata di un semitono", ("alzata di un semitono", "abbassata di un'ottava", "uguale"),
       "La terza minore è un semitono sotto la terza maggiore: è lei a dare il colore «triste»."),
    _q(TEORIA, "Quanto dura una battuta in 4/4 a 120 BPM?",
       "2 secondi", ("1 secondo", "4 secondi", "8 secondi"),
       "A 120 BPM un quarto dura 0,5 s: 4 quarti = 2 secondi."),
    _q(TEORIA, "A 140 BPM, quanto dura circa un quarto (1/4)?",
       "429 ms", ("214 ms", "600 ms", "857 ms"),
       "60000 ÷ 140 = 428,6 ms. 214 ms è un ottavo, 857 ms è una minima."),
    _q(TEORIA, "Quanti diesis ha la tonalità di Sol maggiore?",
       "Uno (Fa♯)", ("Nessuno", "Due", "Tre"),
       "Sol maggiore ha un solo diesis: il Fa♯."),
    _q(TEORIA, "Quante battute dura classicamente una strofa nell'hip hop?",
       "16", ("4", "8", "64"),
       "Le «16 bars» sono la misura classica di una strofa rap."),
    _q(TEORIA, "Come si chiama la parte di una canzone che ritorna uguale e ti resta in testa?",
       "Ritornello (hook)", ("Bridge", "Intro", "Outro"),
       "Il ritornello, o hook, è il pezzo più memorabile: quello che tutti cantano."),
    # ---------------------------------------------------- produzione e mix
    _q(PRODUZIONE, "Cos'è il sidechain?",
       "Abbassare un suono a tempo con un altro (es. il basso sul kick)",
       ("Un tipo di cavo", "Un effetto di riverbero", "Un formato audio"),
       "Il sidechain fa «ducking»: per esempio il basso si abbassa a ogni colpo di kick, così i due non si pestano."),
    _q(PRODUZIONE, "Cosa fa un filtro passa-alto (high-pass)?",
       "Taglia le frequenze basse", ("Taglia le frequenze alte", "Alza il volume", "Aggiunge riverbero"),
       "Lascia passare gli alti e taglia i bassi: utile per pulire il rimbombo da voci e strumenti."),
    _q(PRODUZIONE, "Cosa fa un compressore?",
       "Riduce la differenza tra le parti forti e quelle deboli",
       ("Cambia la tonalità", "Allunga la durata", "Aggiunge riverbero"),
       "Comprime la dinamica: i picchi vengono abbassati e il suono diventa più compatto."),
    _q(PRODUZIONE, "Cosa fa un equalizzatore (EQ)?",
       "Alza o abbassa certe frequenze", ("Cambia il tempo (BPM)", "Registra la voce", "Crea la melodia"),
       "L'EQ regola il volume di zone precise dello spettro: bassi, medi, alti."),
    _q(PRODUZIONE, "Cosa misura l'unità LUFS?",
       "Il volume medio percepito", ("La tonalità", "La velocità in BPM", "La durata del file"),
       "LUFS misura la loudness, cioè quanto forte ci sembra un brano nel suo insieme."),
    _q(PRODUZIONE, "Nel digitale, qual è il livello massimo da non superare per evitare il clipping?",
       "0 dBFS", ("+3 dBFS", "-20 dBFS", "-60 dBFS"),
       "0 dBFS è il fondo scala: oltre, il segnale digitale si taglia e distorce."),
    _q(PRODUZIONE, "Quale di questi formati è «lossless» (senza perdita di qualità)?",
       "FLAC", ("MP3", "AAC", "OGG Vorbis"),
       "FLAC comprime senza perdere nulla. MP3, AAC e OGG Vorbis buttano via un po' di informazione."),
    _q(PRODUZIONE, "Qual è la frequenza di campionamento di un CD audio?",
       "44,1 kHz", ("22,05 kHz", "96 kHz", "192 kHz"),
       "Il CD audio usa 44.100 campioni al secondo (e 16 bit)."),
    _q(PRODUZIONE, "Come si chiama in FL Studio la finestra dove scrivi le note della melodia?",
       "Piano roll", ("Playlist", "Channel Rack", "Browser"),
       "Nel Piano roll disegni le note di uno strumento su una tastiera verticale."),
    _q(PRODUZIONE, "In FL Studio, come si chiama la griglia a step dove si programmano le batterie?",
       "Channel Rack", ("Mixer", "Piano roll", "Edison"),
       "Il Channel Rack contiene i suoni e lo step sequencer. Edison è l'editor audio."),
    _q(PRODUZIONE, "Cos'è uno «stem»?",
       "Una traccia (o gruppo di tracce) esportata a parte, per esempio tutte le batterie",
       ("Un tipo di microfono", "Un effetto di delay", "Un plugin gratuito"),
       "Gli stem servono a chi deve mixare o remixare: ricevi i gruppi di suoni separati."),
    _q(PRODUZIONE, "Perché di solito si tiene il sub-basso in mono?",
       "Per un low-end solido e senza problemi di fase su ogni impianto",
       ("Per far sembrare il brano più largo", "Per risparmiare spazio sul disco", "Perché i microfoni registrano solo in mono"),
       "I bassi molto bassi in stereo possono annullarsi (fase) su certi impianti: in mono restano compatti."),
    _q(PRODUZIONE, "Cosa significa «quantize»?",
       "Allineare le note alla griglia ritmica", ("Cambiare tonalità", "Aggiungere riverbero", "Esportare in MP3"),
       "La quantizzazione sposta le note sul ritmo più vicino della griglia."),
    _q(PRODUZIONE, "Cosa si aggiunge di solito a un 808 perché si senta anche su telefono e casse piccole?",
       "Saturazione o distorsione, per creare armoniche",
       ("Altro sub sotto i 20 Hz", "Un high-pass a 500 Hz", "Più compressione sulla voce"),
       "Le casse piccole non riproducono le note più basse, ma le armoniche create dalla saturazione sì."),
    _q(PRODUZIONE, "A circa quanti LUFS Spotify porta i brani quando li riproduce?",
       "-14 LUFS", ("-6 LUFS", "-23 LUFS", "0 LUFS"),
       "Spotify normalizza intorno a -14 LUFS: un master più forte viene semplicemente abbassato."),
    _q(PRODUZIONE, "Cos'è il «glide» di un 808?",
       "Lo scivolamento dell'altezza da una nota all'altra",
       ("Un tipo di riverbero", "Un effetto sulla voce", "Il volume massimo"),
       "Con il glide l'808 «scivola» da una nota alla successiva: è uno dei suoni tipici della trap."),
    _q(PRODUZIONE, "Quale effetto ripete il suono con echi che si spengono?",
       "Delay", ("Chorus", "Flanger", "Gate"),
       "Il delay ripete il segnale a intervalli regolari, calcolati di solito sui BPM."),
    _q(PRODUZIONE, "A cosa serve un noise gate?",
       "A silenziare il suono sotto una certa soglia di volume",
       ("Ad alzare i volumi bassi", "Ad aggiungere fruscio", "A cambiare l'altezza delle note"),
       "Il gate «chiude» quando il segnale è troppo debole: toglie fruscii e rumori di fondo."),
    _q(PRODUZIONE, "Cos'è il clipping?",
       "Distorsione che nasce quando il segnale supera il livello massimo",
       ("Un effetto di chorus", "Il taglio di una traccia in due", "Un formato audio"),
       "Quando il segnale supera il massimo, le punte dell'onda vengono tagliate e il suono si rovina."),
    _q(PRODUZIONE, "Cosa fa il pan in un mixer?",
       "Posiziona il suono tra sinistra e destra", ("Alza il volume", "Cambia il tempo", "Esporta il brano"),
       "Il pan decide dove senti un suono nello spazio stereo."),
    # ------------------------------------------------- storia e strumenti
    _q(STORIA, "Quale azienda ha costruito la drum machine TR-808?",
       "Roland", ("Yamaha", "Korg", "Akai"),
       "La Roland TR-808 è del 1980: il suo kick lungo e profondo è l'«808» della trap."),
    _q(STORIA, "In che anno è uscita la Roland TR-808?",
       "1980", ("1972", "1991", "2001"),
       "Roland la presentò nel 1980. All'inizio vendette poco, poi divenne leggendaria."),
    _q(STORIA, "In quale decennio è nato l'hip hop nel Bronx, a New York?",
       "Anni '70", ("Anni '50", "Anni '90", "Anni 2000"),
       "L'hip hop nasce negli anni '70 nelle feste di quartiere del Bronx."),
    _q(STORIA, "Chi è considerato uno dei pionieri dei party hip hop nel Bronx, con la festa del 1973?",
       "DJ Kool Herc", ("Timbaland", "Rick Rubin", "Metro Boomin"),
       "DJ Kool Herc ha dato il via alla cultura dei block party, con i break prolungati dei dischi."),
    _q(STORIA, "Quale azienda ha creato le MPC, storiche macchine di campionamento usate da tanti producer hip hop?",
       "Akai", ("Roland", "Native Instruments", "Behringer"),
       "La MPC nasce in casa Akai (la prima, l'MPC60, è del 1988)."),
    _q(STORIA, "Cos'è il sampling?",
       "Riutilizzare un frammento di un'altra registrazione",
       ("Registrare solo la voce", "Un tipo di microfono", "Un formato di file"),
       "Campionare significa prendere un pezzetto di una registrazione e usarlo in un brano nuovo."),
    _q(STORIA, "Quale DAW è creata da Image-Line?",
       "FL Studio", ("Logic Pro", "Ableton Live", "Pro Tools"),
       "FL Studio, nato come FruityLoops, è di Image-Line."),
    _q(STORIA, "Quale di queste DAW è fatta da Apple?",
       "Logic Pro", ("Cubase", "Reaper", "Studio One"),
       "Logic Pro è la DAW professionale di Apple."),
    _q(STORIA, "Quale di queste NON è tradizionalmente uno dei quattro elementi dell'hip hop?",
       "Chitarra elettrica", ("Graffiti", "Breakdance", "DJing"),
       "I quattro elementi sono rap (MCing), DJing, breakdance e graffiti."),
    _q(STORIA, "Cosa significa MIDI?",
       "Musical Instrument Digital Interface",
       ("Music Input Data Interface", "Micro Instrument Digital Input", "Mixed Instrument Data Interface"),
       "MIDI è il linguaggio con cui tastiere, computer e plugin si scambiano le note (non è audio!)."),
    _q(STORIA, "Qual è il numero MIDI del Do centrale?",
       "60", ("48", "69", "72"),
       "Il Do centrale è la nota MIDI 60 (il La a 440 Hz è la 69). Ogni DAW lo chiama in modo diverso, ma la nota è la stessa."),
]


# ----------------------------------------------------------------------------
# Generatore di nomi d'arte
# ----------------------------------------------------------------------------

STILI_NOME = {
    "trap": {
        "etichetta": "Trap",
        "prefissi": ["Lil", "Young", "Kid", "Sir", "Mister"],
        "parole": [
            "Nebbia", "Cobra", "Ghost", "Onyx", "Venom", "Nova", "Zero", "Blaze", "Rogue", "Lupo",
            "Fenice", "Storm", "Cobalto", "Vortex", "Ombra", "Titano", "Razor", "Falco", "Rocket", "Drift",
        ],
        "suffissi": ["808", "XL", "Jr", "Wave", "Gold", "Zero"],
        "modelli": ["{pre} {par}", "{par} {suf}", "{par}808", "{par} {par2}", "{pre} {par} {suf}"],
    },
    "hip hop": {
        "etichetta": "Hip hop",
        "prefissi": ["MC", "DJ", "Lord", "Professor", "Il", "Maestro"],
        "parole": [
            "Rima", "Ritmo", "Vinile", "Quartiere", "Asfalto", "Strada", "Penna", "Tempo", "Groove", "Cipher",
            "Vibe", "Scratch", "Flow", "Verso", "Metropoli", "Skyline", "Cassetta", "Marciapiede",
        ],
        "suffissi": ["Beats", "Flow", "Sound", "Crew", "Soul"],
        "modelli": ["{pre} {par}", "{par} {suf}", "{par} & {par2}", "{pre} {par} {suf}"],
    },
    "pop": {
        "etichetta": "Pop",
        "prefissi": ["Miss", "Luna", "Stella", "Dolce", "Sunny", "Velvet"],
        "parole": [
            "Aurora", "Mirage", "Cielo", "Neon", "Sunset", "Aria", "Rosa", "Coral", "Lumen", "Miele",
            "Brezza", "Opale", "Alba", "Magnolia", "Zefiro", "Pastello", "Cometa", "Velluto",
        ],
        "suffissi": ["Dream", "Light", "Club", "Sound", "Rose"],
        "modelli": ["{pre} {par}", "{par} {suf}", "{par} & Co.", "{par} {par2}", "{pre} {par} {suf}"],
    },
    "misterioso": {
        "etichetta": "Scuro e misterioso",
        "prefissi": ["Nox", "Void", "Black", "Mr.", "Saint"],
        "parole": [
            "Eclissi", "Ombra", "Abisso", "Corvo", "Notturno", "Mistero", "Velo", "Echo", "Lunare", "Nebula",
            "Raven", "Silenzio", "Labirinto", "Tenebra", "Crepuscolo", "Miraggio",
        ],
        "suffissi": ["Noir", "Zero", "XIII", "Ghost"],
        "modelli": ["{par} Noir", "{pre} {par}", "{par} {suf}", "{par} {par2}"],
    },
    "futuristico": {
        "etichetta": "Futuristico",
        "prefissi": ["Neo", "Cyber", "Synth", "Hyper", "Proto"],
        "parole": [
            "Pixel", "Laser", "Orbita", "Quasar", "Vettore", "Circuito", "Nova", "Matrice", "Fotone", "Neon",
            "Plasma", "Turbo", "Zenit", "Atlante", "Cometa", "Ologramma",
        ],
        "suffissi": ["2077", "OS", "Prime", "X", "Mk2"],
        "modelli": ["{pre} {par}", "{par}-{n}", "{par} {suf}", "{par} {par2}"],
    },
}

LUNGHEZZA_MASSIMA_PAROLA = 20


def genera_nomi(stile: str, parola=None, quanti: int = 6, rng=None):
    """Alcune idee di nomi d'arte nello stile scelto. Con una `parola` tua, la usa in ogni nome."""
    rng = rng or random.Random()
    cfg = STILI_NOME[stile]
    parola = (parola or "").strip()[:LUNGHEZZA_MASSIMA_PAROLA] or None
    modelli = [m for m in cfg["modelli"] if parola is None or "{par}" in m]
    nomi, visti = [], set()
    for _ in range(300):
        if len(nomi) >= quanti:
            break
        par = parola or rng.choice(cfg["parole"])
        par2 = rng.choice([p for p in cfg["parole"] if p != par])
        nome = rng.choice(modelli).format(
            pre=rng.choice(cfg["prefissi"]), par=par, par2=par2, suf=rng.choice(cfg["suffissi"]), n=rng.randint(2, 99)
        )
        if nome.lower() not in visti:
            visti.add(nome.lower())
            nomi.append(nome)
    return nomi
