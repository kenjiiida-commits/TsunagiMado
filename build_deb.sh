#!/bin/sh
# つなぎ窓の DEB パッケージを作る
set -e
cd "$(dirname "$0")"
VER=$(python3 -c "import tsunagimado; print(tsunagimado.__version__)")
B=build/tsunagimado_${VER}_all
rm -rf "$B"
mkdir -p "$B/DEBIAN" "$B/usr/lib/tsunagimado" "$B/usr/bin" \
         "$B/usr/share/applications" "$B/usr/share/icons/hicolor/scalable/apps" \
         "$B/usr/share/doc/tsunagimado"
cp -r tsunagimado "$B/usr/lib/tsunagimado/"
find "$B" -name __pycache__ -prune -exec rm -rf {} +
cat > "$B/usr/bin/tsunagimado" <<'SH'
#!/bin/sh
export PYTHONPATH=/usr/lib/tsunagimado
exec python3 -m tsunagimado "$@"
SH
chmod 755 "$B/usr/bin/tsunagimado"
cp packaging/tsunagimado.desktop "$B/usr/share/applications/"
mkdir -p "$B/usr/share/mime/packages"
cp packaging/tsunagimado-mime.xml "$B/usr/share/mime/packages/tsunagimado.xml"
cp tsunagimado/tsunagimado.svg "$B/usr/share/icons/hicolor/scalable/apps/"
cp LICENSE "$B/usr/share/doc/tsunagimado/copyright"
cat > "$B/DEBIAN/control" <<CTRL
Package: tsunagimado
Version: ${VER}
Section: admin
Priority: optional
Architecture: all
Depends: python3, python3-pyside6.qtcore, python3-pyside6.qtgui, python3-pyside6.qtwidgets, python3-qrcode, pciutils, pkexec | policykit-1
Recommends: network-manager, ubuntu-drivers-common, mokutil, rfkill, iw, iputils-ping, bluez, libnotify-bin, ieee-data
Maintainer: Kenji Iida <kenjiiida-commits@users.noreply.github.com>
Homepage: https://github.com/kenjiiida-commits/TsunagiMado
Description: Fix Wi-Fi, wired LAN and Bluetooth problems on Ubuntu
 TsunagiMado (Tsunagi-mado) checks the Wi-Fi chips in your PC and USB
 Wi-Fi adapters, explains why Wi-Fi is not working (missing driver,
 missing firmware, radio turned off), and installs the right driver
 package with one click. Made for people coming from Windows.
 .
 No internet? It guides you through USB tethering and wired LAN, or
 writes a download list to a USB stick so you can fetch the driver
 files on another computer and install them offline.
 .
 Once the driver works, it checks the connection step by step (signal
 strength, IP address, router, internet, DNS) and explains what is wrong.
 It can connect to a Wi-Fi network, turn off Wi-Fi power saving to stop
 frequent disconnects, and check Bluetooth adapters and wired LAN too.
 .
 It also records response time and speed automatically (hourly, etc.)
 and shows them by time of day, so you can compare internet lines.
 It also measures your internet speed, shows a history of unexpected
 disconnections (so you can see whether a fix worked), and can hand the
 diagnosis to TazuneMado, a local AI helper.
 .
 New in 0.6.0: a lightweight watcher that notifies you when the internet
 goes down (and tells whether the problem is inside your home or on the
 line), with a log of outages; a QR code for your Wi-Fi so phones can
 join without typing the password; and a check list for a newly
 installed fiber line (link speed, download, latency, IPv6, DNS).
 .
 New in 0.7.0: a room-by-room Wi-Fi signal survey (to find the best
 place for your router), a chart of Wi-Fi channel congestion in your
 neighborhood with a recommended channel, and a button that opens your
 router's settings page with a guide to the most common settings.
 .
 New in 0.8.0: a monthly summary of your connection (slow nights,
 outages) that you can print or show to your provider; diagnosis files
 (.tsunagi) to help family members from a distance; and a portable
 check tool that runs from an Ubuntu live USB, without installing, to
 see whether Wi-Fi will work before you install Ubuntu.
 .
 Includes a demo mode that replays the whole flow without changing
 anything on your PC.
CTRL
cat > "$B/DEBIAN/postinst" <<'PI'
#!/bin/sh
set -e
command -v gtk-update-icon-cache >/dev/null && gtk-update-icon-cache -q /usr/share/icons/hicolor || true
command -v update-desktop-database >/dev/null && update-desktop-database -q || true
PI
chmod 755 "$B/DEBIAN/postinst"
dpkg-deb --root-owner-group --build "$B" "build/tsunagimado_${VER}_all.deb"
echo "できあがり: build/tsunagimado_${VER}_all.deb"
