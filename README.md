# TV Italia per R36S

App DVB-T, radio e playlist M3U/M3U8 per R36S con ArkOS.

## Installazione

Sviluppata su ArkOS 2.0 AeUX, Ubuntu 19.10 ARM64, Linux 4.4.189.
Richiede Python 3, pygame 1.9, SDL2 e mpv con DVB/SDL/ALSA e IPC, presenti sulla console verificata. L'installer aggiunge w-scan, dvb-tools e ffmpeg.

```sh
bash scripts/install.sh
```

App in `/roms/ports/tv-italia`, launcher in `/roms/ports/TV Italia.sh`. Canali e registrazioni esistenti vengono conservati. Riavviare EmulationStation se la voce non compare. I driver si compilano separatamente: vedere [drivers/README.md](drivers/README.md).

## Funzioni e comandi

- Scansione italiana DVB-T, conteggi TV/radio e rilettura dei nomi trasmessi.
- Indicatore di segnale relativo e aggancio; N/D se non disponibile.
- Radio e playlist M3U/M3U8, streaming HTTP/HLS e file locali.
- Su/Giu seleziona; tenere premuto per scorrere continuamente.
- L1 e R1 avanzano di una pagina; A conferma o avvia; B torna indietro o interrompe.
- Start, L2 o R2 aprono e chiudono l'OSD. A conferma, B chiude il menu.
- Lettura diretta di `/dev/input/js0` per i pulsanti durante il video.
- Sfondo Stekio steampunk e display SDL2 640x480.

Start apre l'OSD anche nelle liste e nel menu iniziale; per registrare serve un canale in riproduzione. I nomi service_id indicano un nome non ricevuto: non vengono inventati. Il segnale non e una misura calibrata in dBm.

## Playlist

Copiare `.m3u` o `.m3u8` in `/roms/playlists` oppure nella sottocartella `playlists` dell'app. Scegliere Playlist M3U, file e canale con A. Supportati EXTINF, UTF-8/BOM, CP1252, percorsi relativi e HLS come singolo stream. Per gli stream online serve rete.

Playlist richiesta: [Free-TV/IPTV](https://raw.githubusercontent.com/Free-TV/IPTV/master/playlist.m3u8). Per scaricarla sulla console, se curl e disponibile:

```sh
curl --fail --location 'https://raw.githubusercontent.com/Free-TV/IPTV/master/playlist.m3u8' -o /roms/playlists/Free-TV.m3u8
```

I singoli stream non sono tutti verificati.

## OSD e registrazione

![Menu OSD](docs/osd-start.png)

Durante la riproduzione premere Start e scegliere Registra audio MP3 oppure Registra video MP4. Per le radio scegliere MP3. Ferma e salva completa la registrazione in `/roms/recordings`; REC mostra formato e durata. B, a menu chiuso, termina la riproduzione e salva la registrazione attiva.

Il player registra il flusso corrente senza seconda connessione o secondo tuner. Un processo separato converte in MP3 a 192 kb/s o MP4 con video copiato e audio AAC. Attendere il completamento prima di spegnere; il salvataggio continua anche dopo l'uscita dall'app. La sorgente temporanea viene conservata se la conversione fallisce.

mpv 0.29.1 non registra ogni tipo di flusso; eventuali errori compaiono nell'OSD. La cattura puo attendere il prossimo keyframe e non recupera il programma trascorso. Avvio bloccato sotto 200 MiB liberi; arresto automatico sotto 60 MiB o oltre 3 GiB temporanei.

## Driver e verifiche

Driver ITE IT9135 USB 048d:9006, Hauppauge Nova-T Stick 2040:7070 e LAN Realtek RTL8153. I tuner indicati supportano DVB-T, non DVB-T2. Il launcher tenta di caricare entrambi i driver DVB. La configurazione deve corrispondere al kernel della console; la sola versione 4.4.189 non garantisce compatibilita. Nessuna modifica a Image o DTB.

Verificati sulla console display reale, parser M3U, riproduzione HTTP con clip, registrazioni MP3 e MP4 H.264+AAC e percorso OSD/salvataggio. Elenco reale piu recente: 166 servizi (148 TV, 18 radio). L'utente ha confermato Start durante la riproduzione. Ricezione e registrazione di tutti i canali DVB/IPTV non sono verificate.

## Componenti e diritti

Licenze e sorgenti driver in drivers/README.md. Moduli compilati, firmware, canali personali e registrazioni non sono inclusi. Nessuna nuova licenza assegnata all'app o allo sfondo fornito dall'utente; i componenti di terze parti conservano le proprie licenze.
