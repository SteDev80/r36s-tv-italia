#!/bin/bash
source /etc/profile
cd /roms/ports/tv-italia || exit 1
sudo modprobe dvb_usb_af9035 >> avvio.log 2>&1
sudo modprobe dvb_usb_dib0700 >> avvio.log 2>&1
exec /usr/bin/python3 main.py "$@" >> avvio.log 2>&1
