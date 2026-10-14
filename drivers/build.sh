#!/bin/bash
set -euo pipefail
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
build="$root/build"
mkdir -p "$build/modules"
kernel_commit=d8402159c04b1044106b4f27b7ed7c22ed09228f
exfat_commit=68072a2dc3bf9d73e8bda9b82fa3f93a7e9ff0a5
lan_commit=9ff8b9d961f3927a211a25b187c749daf0769318
download() {
  local repo=$1 commit=$2 target=$3
  if [ ! -f "$target/.source-$commit" ]; then
    mkdir -p "$target"
    curl --fail --location "https://codeload.github.com/$repo/tar.gz/$commit" -o "$build/source-$commit.tar.gz"
    tar -xzf "$build/source-$commit.tar.gz" --strip-components=1 -C "$target"
    touch "$target/.source-$commit"
  fi
}
download christianhaitian/linux "$kernel_commit" "$build/linux"
download christianhaitian/exfat-linux "$exfat_commit" "$build/linux/fs/exfat"
download wget/realtek-r8152-linux "$lan_commit" "$build/lan"
if [ ! -f "$build/linux/.dib0700-rc-api-patched" ]; then
  patch -d "$build/linux" -p1 < "$root/drivers/dib0700-rc-api.patch"
  touch "$build/linux/.dib0700-rc-api-patched"
fi
cp "$root/drivers/build.config" "$build/linux/.config"
args=(ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu- CC=aarch64-linux-gnu-gcc)
make -C "$build/linux" "${args[@]}" olddefconfig
make -C "$build/linux" "${args[@]}" -j4 modules_prepare
make -C "$build/linux" "${args[@]}" -j4 M=drivers/media modules
make -C "$build/linux" "${args[@]}" -j4 M="$build/lan" modules
for module in dvb-core af9033 it913x dvb_usb_v2 dvb-usb-af9035 rc-hauppauge rc-core dvb-usb-dib0700 dib3000mc dibx000_common dib0070 dib0090 dvb-usb dib9000 dib7000m dib7000p; do
  find "$build/linux/drivers/media" -name "$module.ko" -exec cp {} "$build/modules/" \;
done
cp "$build/lan/r8152.ko" "$build/modules/"
echo "Moduli disponibili in $build/modules. Nessuna installazione eseguita."
