# Build driver ARM64

Preparati per ArkOS Linux 4.4.189 SMP mod_unload aarch64.
Modulo originale usato per il confronto: authencesn.ko, struttura modulo 704 byte,
offset init 0x170 ed exit 0x278. Nessun Image o DTB viene generato/installato dallo script.

Installare su Ubuntu 24.04:

```sh
sudo apt-get install build-essential gcc-aarch64-linux-gnu bc flex bison libssl-dev git curl
bash drivers/build.sh
```

Output in `build/modules`. I moduli DVB sono dvb-core, af9033, it913x, dvb_usb_v2 e dvb-usb-af9035.
r8152 è il driver Ethernet aggiornato per Realtek RTL8153 USB 0bda:8153, revisione 0x6010.
Sono inclusi anche i moduli Hauppauge Nova-T Stick USB `2040:7070`, dib0700 e dipendenze,
compreso dib7000p. La patch `dib0700-rc-api.patch` aggiorna i nomi della API RC agli
header del kernel; lo script la applica prima della compilazione.
Serve `/lib/firmware/dvb-usb-dib0700-1.20.fw`, già presente sulla console verificata.
Caricamento dei moduli verificato; ricezione del tuner Hauppauge non verificata.
Il kernel originale è privo di tracing/KALLSYMS; build.config conserva le impostazioni usate.
La configurazione originale completa non è disponibile, quindi verificare prima di caricare
su una console differente. Module.symvers originale non disponibile; MODVERSIONS disabilitato.

Sorgenti e licenze:

- Linux ArkOS: https://github.com/christianhaitian/linux/tree/rg351
  commit d8402159c04b1044106b4f27b7ed7c22ed09228f, GPL-2.0, vedere COPYING upstream.
- exFAT: https://github.com/christianhaitian/exfat-linux
  commit 68072a2dc3bf9d73e8bda9b82fa3f93a7e9ff0a5, vedere licenza upstream.
- Ethernet Realtek: https://github.com/wget/realtek-r8152-linux
  commit 9ff8b9d961f3927a211a25b187c749daf0769318, vedere LICENSE upstream.

Per IT9135 servono inoltre dvb-usb-it9135-01.fw / dvb-usb-it9135-02.fw in /lib/firmware.
Erano già presenti sulla console verificata; non sono distribuiti qui.

La LAN è stata verificata collegata direttamente: link 1 Gb/s, USB 480 Mb/s e ping senza perdite.
Un vecchio hub negoziava 12 Mb/s e causava disconnessioni: un driver non corregge quel problema.
