#!/usr/bin/env bash
# Interactive bench tool: burn a role-identifying serial into the ONE RTL-SDR
# currently plugged in, so readsb/dump978 can select devices by serial and
# never depend on USB enumeration order.
#
#   serialize-sdrs.sh 1090   -> serial 00001090 (the 1090 MHz stick)
#   serialize-sdrs.sh 978    -> serial 00000978 (the 978 MHz stick)
#
# Plug in ONLY the stick being serialized. Repeat for the other stick.
set -euo pipefail

usage() {
    echo "usage: $(basename "$0") 1090|978" >&2
    exit 64
}
[ "$#" -eq 1 ] || usage
case "$1" in
    1090) SERIAL=00001090 ;;
    978) SERIAL=00000978 ;;
    *) usage ;;
esac

command -v rtl_eeprom >/dev/null || { echo "rtl_eeprom not found (apt install rtl-sdr)" >&2; exit 1; }

count="$(lsusb | grep -cE 'ID 0bda:283[28]' || true)"
if [ "$count" -ne 1 ]; then
    echo "expected exactly 1 RTL-SDR plugged in, found $count — unplug the other stick(s)" >&2
    exit 1
fi

# Anything holding the device open makes rtl_eeprom fail; stop the usual suspects.
systemctl stop readsb dump978-fa 2>/dev/null || true

echo "Current EEPROM:"
rtl_eeprom 2>&1 | grep -E 'Serial|Product|Vendor' || true
echo
read -r -p "Burn serial $SERIAL into this stick? [y/N] " answer
case "$answer" in
    y | Y) ;;
    *) echo "aborted"; exit 1 ;;
esac

# rtl_eeprom asks its own confirmation on write; feed it a yes.
echo y | rtl_eeprom -s "$SERIAL"

echo
echo "Re-plug the stick (the new serial reads back only after re-enumeration),"
echo "then verify with:  rtl_eeprom 2>&1 | grep Serial   (expect $SERIAL)"
