#!/usr/bin/env bash
# 在 x64 Linux（GitHub Actions ubuntu-latest）上构建 NetDiag amd64 deb 包
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BUILD="$ROOT/linux/debbuild"
OUT="$ROOT/netdiag_1.0.1_amd64.deb"
cd "$ROOT"

rm -rf "$BUILD"
mkdir -p "$BUILD/DEBIAN" \
         "$BUILD/opt/netdiag" \
         "$BUILD/usr/bin" \
         "$BUILD/usr/share/applications" \
         "$BUILD/usr/share/icons/hicolor/256x256/apps"

# 主程序（由 PyInstaller 在 x64 环境构建）
cp "$ROOT/dist/NetDiag" "$BUILD/opt/netdiag/NetDiag"
chmod 755 "$BUILD/opt/netdiag/NetDiag"

# 图标（从已有 PNG 缩放到 256）
QT_QPA_PLATFORM=offscreen python3 - <<'PY'
from PyQt5 import QtGui
app = QtGui.QGuiApplication([])
dst = "linux/debbuild/usr/share/icons/hicolor/256x256/apps/netdiag.png"
pm = QtGui.QIcon("app.ico").pixmap(256, 256)
pm.save(dst, "PNG")
print("icon ->", dst, pm.width(), pm.height())
PY

# 命令入口（构建期目标悬空，不能 chmod）
ln -s /opt/netdiag/NetDiag "$BUILD/usr/bin/netdiag"

cat > "$BUILD/usr/share/applications/netdiag.desktop" <<'EOF'
[Desktop Entry]
Type=Application
Name=NetDiag 网络诊断工具
Comment=IP 存活扫描 / 端口扫描 / 路由追踪 / 大包 Ping / 长 Ping 检测
Exec=/opt/netdiag/NetDiag
Icon=netdiag
Terminal=false
Categories=Network;Utility;
StartupWMClass=NetDiag
EOF

cat > "$BUILD/DEBIAN/control" <<'EOF'
Package: netdiag
Version: 1.0.1
Section: net
Priority: optional
Architecture: amd64
Depends: libgl1, libxcb-cursor0, libegl1, libxkbcommon0
Maintainer: NetDiag <960637311@qq.com>
Description: Graphical network diagnostic tool (x86_64)
 IP alive scan, TCP port scan, traceroute, large-packet ping and long-ping
 monitor with a Win11-style PyQt5 interface. Runs standalone without Python.
 v1.0.1: fix black frame on Xwayland/Linux desktop.
EOF

cat > "$BUILD/DEBIAN/postinst" <<'EOF'
#!/bin/sh
set -e
update-desktop-database /usr/share/applications 2>/dev/null || true
gtk-update-icon-cache -f -t /usr/share/icons/hicolor 2>/dev/null || true
EOF

cat > "$BUILD/DEBIAN/prerm" <<'EOF'
#!/bin/sh
pkill -f '/opt/netdiag/NetDiag' 2>/dev/null || true
EOF

chmod 755 "$BUILD/DEBIAN/postinst" "$BUILD/DEBIAN/prerm"
dpkg-deb --root-owner-group --build "$BUILD" "$OUT"
dpkg-deb --info "$OUT" | head -12
ls -lh "$OUT"
