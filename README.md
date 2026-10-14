# TV Italia per R36S

App Python per cercare, vedere e ascoltare i servizi DVB-T su R36S con ArkOS.

![Schermata iniziale](docs/anteprima.png)

## Funzioni

- Scansione terrestre per l'Italia con w_scan.
- Conteggio dei servizi trovati, separati tra TV e radio.
- Elenchi navigabili con i pulsanti della console e riproduzione tramite mpv.
- Ascolto radio senza video, con schermata dedicata.
- Rilettura dei nomi trasmessi sulle frequenze già trovate con dvbv5-scan.
- Barra del segnale relativo e stato di aggancio; N/D se la misura non è disponibile.
- Sfondo Stekio steampunk e rendering SDL2 sul display 640x480.
- Conservazione dell'elenco precedente quando una ricerca fallisce o viene annullata.

## Hardware e ambiente

Sviluppata su R36S, ArkOS 2.0 AeUX, Ubuntu 19.10 ARM64, Linux 4.4.189.
Tuner utilizzato: ITE IT9135 USB `048d:9006`, DVB-T. Non supporta DVB-T2.
Per ricevere serve un'antenna con segnale disponibile. La scansione non richiede Internet.
LAN/Wi-Fi e tuner contemporanei richiedono un hub USB con collegamento e alimentazione adeguati.

Dipendenze: Python 3, pygame 1.9, SDL2, mpv con DVB/SDL/ALSA, w-scan e dvb-tools.
ArkOS usata dispone già di Python, pygame, SDL2 e mpv; lo script installa gli strumenti DVB.

## Installazione sulla console

Trasferire il progetto sulla R36S, aprire una shell nella sua cartella ed eseguire:

```sh
bash scripts/install.sh
```

L'app viene copiata in `/roms/ports/tv-italia`; il launcher in `/roms/ports/TV Italia.sh`.
Il file canali e i log esistenti vengono conservati. Riavviare EmulationStation se la voce
non compare nel menu Ports. Se i driver DVB sono assenti, ricompilarli come indicato sotto.

## Comandi

Su/Giu seleziona, A/Start conferma o avvia TV/radio, B torna indietro o interrompe.
Con il tuner collegato, scegliere "Cerca canali in Italia".
"Rileggi nomi dei canali" interroga le frequenze già salvate con timeout più lunghi.
Un nome `service_id` indica che la scansione non ha ricevuto il nome: non viene sostituito
con un nome presunto. La barra è un livello relativo, non una misura calibrata in dBm.

File nella cartella dell'app: `channels.conf`, `channels.previous.conf`, `scansione.log`,
`riproduzione.log` e `avvio.log`. Questi file dipendono dalla ricezione locale e non sono nel repository.

## Driver

La cartella `drivers` contiene configurazione, riferimenti ai sorgenti e script di build.
I moduli compilati non sono inclusi nel repository. La configurazione è specifica per il
kernel verificato: la versione 4.4.189 da sola non garantisce compatibilità con altre immagini.

Su Ubuntu Linux/WSL, installare gli strumenti di sviluppo indicati in `drivers/README.md`,
poi eseguire `bash drivers/build.sh`. Non sostituire il kernel o i DTB della console.

## Verifiche e limiti

Verificati avvio reale sul display, sintassi, lettura di un elenco reale di 98 servizi
(87 TV e 11 radio), player video con clip locale e uscita audio ALSA con campione a volume zero.
La scansione ha prodotto risultati sulla console. Le nuove funzioni di TV/radio live e
misura del segnale richiedono ancora la prova finale con il tuner collegato.
La ricezione e la fluidità dipendono da antenna, trasmissione, codec e risorse della console.

## Componenti e diritti

Sorgenti dei driver e relative licenze sono indicati in `drivers/README.md`.
Questo repository non assegna una nuova licenza all'app o allo sfondo fornito dall'utente.
I componenti di terze parti conservano le proprie licenze.
