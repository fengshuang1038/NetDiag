# NetDiag 排坑说明（Troubleshooting）

本文记录 NetDiag 在图标生成、四平台打包、运行与发布过程中实际踩过的坑及解决办法。遇到新问题请按「现象 → 原因 → 处理」归档到这里。

## 一、图标与资源

### 1. 改了图标但某个平台没变

图标不是单张图片，而是多套资源，必须一次性全部刷新：

| 位置 | 用途 |
|---|---|
| `app.ico` | Windows exe 内嵌图标（PyInstaller `--icon`） |
| `linux_icons/netdiag-{48,64,128,256}.png` | Linux 桌面菜单与 hicolor 主题 |
| `android/app/src/main/res/mipmap-*dpi/ic_launcher.png` | Android 旧版图标（API < 26） |
| `android/app/src/main/res/drawable/ic_launcher_foreground.png` | Android 自适应图标前景（API 26+） |
| `android/app/src/main/res/drawable/ic_launcher_background.xml` | Android 自适应图标渐变背景 |

直接运行 `python make_icon.py` 会一次生成以上全部文件及 `icon_preview.png`，不要手动替换单张图。生成后重新打包对应平台才会生效。

### 2. Android 自适应图标报 `resource mipmap/ic_launcher_foreground not found`

`mipmap-anydpi-v26/ic_launcher.xml` 里的 `<foreground>` 必须引用 `@drawable/ic_launcher_foreground`（文件实际在 `res/drawable/`），写成 `@mipmap/ic_launcher_foreground` 会被 AAPT 报找不到资源。`ic_launcher_round.xml` 同理。

### 3. Android 新图标出现「双层方块」或主体被裁切

- 自适应图标的前景必须是**透明背景**、只画主体，背景交给 `ic_launcher_background`（渐变 drawable）。若前景仍带圆角方形底板，会和背景叠加成双层方块。
- 前景主体要留在安全区内：`render_adaptive_foreground()` 把主体缩到画布 72% 居中，避免被圆形/圆角遮罩裁掉。

### 4. `make_icon.py` 生成出纯背景、没有主体

`draw_foreground(canvas, size, simple)` 的 `size` 是**逻辑尺寸**，而传入的 `canvas` 必须是 `size * SS`（4 倍超采样）的画布。若把逻辑尺寸当成画布实际宽度去算坐标，主体会画到画布之外。生成后看一眼 `icon_preview.png` 或运行脚本里的像素统计即可发现。

依赖：`Pillow`、`numpy`（`pip install pillow numpy`）。脚本用 4x 超采样 + 超椭圆（squircle，n=4.3）遮罩，小尺寸（≤32px）自动省略阴影、高亮弧与细连线。

### 5. 小尺寸图标模糊 / 元素糊成一团

16/24/32px 不要直接缩小 256px 版本。`make_icon.py` 的 `simple=True` 分支会加粗雷达环、去掉浅色连线与扫描光点，专供 ≤32px 使用。

## 二、Windows 打包

### 1. `build_windows.bat` 报找不到文件或旧产物残留

脚本会先删除 `build/`、`dist/`、`NetDiag.spec` 再重新生成，属于正常行为。核心命令：

```bat
python -m PyInstaller --noconfirm --clean --onefile --noconsole ^
  --name NetDiag --icon app.ico --version-file version.txt ^
  --add-data "app.ico;." --add-data "check.png;." --add-data "VERSION;." ^
  --hidden-import selectors native_app.py
```

### 2. 版本号不显示或写死

`native_app.py` 通过 `sys._MEIPASS` 读取打包进去的 `VERSION` 文件（`_load_version()`），缺失时回退到代码内默认值。打包时必须带上 `--add-data "VERSION;."`，否则 exe 里读不到。文件属性里的版本来自 `version.txt`，两处要随 `VERSION` 一起更新。

### 3. 双击启动慢 / 被杀毒软件拦截

onefile 模式首次启动要解压到临时目录，启动慢属正常；如被杀软误报，将 `dist\NetDiag.exe` 加入信任即可，或改用 onedir 打包。

## 三、Linux 运行与打包

### 1. 安装依赖时 `python3-venv` 不存在

```bash
sudo apt update && sudo apt install -y python3-venv
```

### 2. `pip install PyQt5` 在 ARM64 / Python 3.14 上失败

PyQt5 没有对应 wheel，改用系统包并让 venv 继承：

```bash
sudo apt install -y python3-pyqt5
python3 -m venv --system-site-packages venv
venv/bin/pip install pyinstaller
```

### 3. 启动报 Qt xcb / `could not connect to display` / 段错误

远程 SSH 或服务环境跑 GUI 时，`DISPLAY`、`XAUTHORITY`、`XDG_RUNTIME_DIR` 往往不对。用真实桌面会话的环境变量：

```bash
export XDG_RUNTIME_DIR=/run/user/1000
export XAUTHORITY=$(ls /run/user/1000/.mutter-Xwaylandauth.* | head -1)
export DISPLAY=:0
```

### 4. GNOME Wayland（Xwayland）下窗口四周有黑框

原因：无边框 + 透明背景 + 投影在 Xwayland 下无法正确合成。`native_app.py` 的 `IS_LINUX` 分支已处理：

- 窗口设为不透明（`WA_TranslucentBackground = False`）
- 根布局透明边距设为 0（Windows 保留 14px 用于投影）
- 不启用 `QGraphicsDropShadowEffect`

修改界面时不要再让 Linux 走透明阴影分支。

### 5. 提示缺少 `libxcb-cursor.so.0` 等运行库

依赖已写入 deb 的 `Depends`（`libgl1, libxcb-cursor0, libegl1, libxkbcommon0`）。若 dpkg 报依赖未满足：

```bash
sudo apt -f install
```

### 6. 构建 deb 时 `chmod` 报「没有那个文件」

`/usr/bin/netdiag` 是指向 `/opt/netdiag/NetDiag` 的符号链接，在打包目录里是悬空链接，不要对它 `chmod`。用 `dpkg-deb --root-owner-group --build` 构建；`DEBIAN/postinst` 里的 `update-desktop-database`、`gtk-update-icon-cache` 必须加 `|| true`，避免无桌面环境时安装失败。

### 7. 应用菜单没有图标或找不到程序

确认：`usr/share/icons/hicolor/{48x48,64x64,128x128,256x256}/apps/netdiag.png` 均存在；`usr/share/applications/netdiag.desktop` 中 `Icon=netdiag`、`Exec=/opt/netdiag/NetDiag`、`StartupWMClass=NetDiag`。安装后手动刷新缓存：

```bash
gtk-update-icon-cache -f -t /usr/share/icons/hicolor
update-desktop-database /usr/share/applications
```

### 8. 升级后还是旧版本

`sudo apt remove netdiag` 再安装新 deb（或 `sudo dpkg -i` 覆盖），用 `dpkg -l netdiag` 和 `cat /opt/netdiag/VERSION` 确认。

## 四、Android

### 1. 启动即崩溃：`java.lang.ExceptionInInitializerError`

原因：`Scanner` 静态初始化块里端口列表 `ports`（57 项）与服务名数组 `names`（55 项）长度不一致，循环写 `SERVICES.put(ports[i], names[i])` 时 `names[55]` 越界，异常包在 `ExceptionInInitializerError` 里抛出。

现已改为逐条 `SERVICES.put(port, name)`，不再依赖两个数组下标对齐。后续新增端口必须沿用 `SERVICES.put(53, "DNS")` 写法，禁止再写平行数组。

### 2. `possible lossy conversion from double to int`

项目 Java 源码级别为 1.8，`Math.sqrt/pow/round` 等返回 `double`，赋给 `int` 前需显式强转 `(int) Math.round(...)`。

### 3. WebView 白屏或 `window.pywebview is not defined`

`MainActivity` 加载 `android/app/src/main/assets/index.html`，并通过注入的 `window.pywebview` 兼容桥把界面调用转给 Java 的 `Scanner`。排查顺序：

1. 确认 `assets/index.html` 存在且与根目录 `index.html` 同步；
2. 确认页面里调用的 `pywebview.api.*` 方法在 `MainActivity` 的桥接对象里都有对应实现；
3. `adb logcat | grep -i NetDiag` 查看 WebView 控制台错误。

### 4. 安装时提示「应用未安装」/ 覆盖安装失败

APK 使用 debug 签名（`signingConfigs.debug`）为了方便直接安装。如果手机上已装过用别的签名构建的版本，先卸载旧版再装；后续若换签名，也必须先卸载。

### 5. 版本号不一致

`android/app/build.gradle` 的 `versionName "1.0.1"` / `versionCode 2` 要随 `VERSION` 一起改；`assets/index.html` 的标题与页脚也写有版本号，改版本时一并更新。

## 五、GitHub Actions 与发布

### 1. publish job 报 `not a git repository`

`gh release` 需要在 git 仓库上下文中执行。`publish` job 必须包含 `- uses: actions/checkout@v4`，否则没有 `.git` 会直接失败。

### 2. 同名资产上传失败 / 覆盖失败

`gh release upload <tag> <file>` 默认拒绝同名资产，需要加 `--clobber`。若 Release 不存在，先 `gh release create <tag> --title ... --target main`。工作流里 `permissions: contents: write` 不能少。

### 3. 推送后工作流没有触发

`build-platforms.yml` 只在 `paths` 命中时触发：`android/**`、`linux/**`、`linux_icons/**`、`server.py`、`native_app.py`、`VERSION`、`version.txt`、`app.ico`、`make_icon.py` 以及工作流自身。只改 `README.md` 或 `TROUBLESHOOTING.md` 不会触发；需要时用 Actions 页面的 `Run workflow`（`workflow_dispatch`）。

### 4. 版本号硬编码位置清单

发布新版本时，以下位置必须同步改，否则会出现「包内版本不一致」：

- `VERSION`（唯一版本源）
- `version.txt`（Windows 文件版本资源）
- `android/app/build.gradle`（`versionName` / `versionCode`）
- `android/app/src/main/assets/index.html`（标题、页脚版本）
- `native_app.py` 的 `_load_version()` 兜底默认值
- `.github/workflows/build-platforms.yml` 中 `netdiag_<VER>_amd64.deb`、`v1.0.1` 标签、`gh release` 命令
- `linux/build_deb_x64.sh`（从 `VERSION` 读取，一般无需改，但 `Description` 里的更新说明要改）
- ARM64 服务器上的 `build_deb_arm64.sh`（从 `VERSION` 读取）

### 5. Linux ARM64 deb 需要单独构建

GitHub Actions 只构建 x64 deb 与 APK。ARM64 deb 在 ARM64 服务器上构建：

```bash
# 上传 app.ico、VERSION、native_app.py、linux_icons/*.png 到 ~/netdiag
cd ~/netdiag && bash build_deb_arm64.sh
# 产物 ~/netdiag_1.0.1_arm64.deb，再覆盖上传到 Release
```

## 六、Git 推送与网络

### 1. `git push` 报 `schannel: ... CRYPT_E_NO_REVOCATION_CHECK`

Windows Schannel 无法完成证书吊销检查。只对当次命令临时跳过，不要全局关闭校验：

```bash
GIT_SSL_NO_VERIFY=true git push origin main
```

curl 下载则用 `--ssl-no-revoke`。

### 2. GitHub 登录与凭据

设备码授权页有反自动化校验，脚本化操作时用 classic PAT（勾选 `repo`）走 HTTPS/API。凭据不要写进 remote URL、脚本或仓库；临时 token 文件用完即删。凭据被 Git Credential Manager 保存后，`git credential fill` 可取出用于 API（`Authorization: Bearer <token>`）。

### 3. Release 大文件下载断流 / 极慢

用 curl 断点续传并加大重试：

```bash
curl -L --ssl-no-revoke -C - --connect-timeout 20 --retry 2 \
  -o netdiag_1.0.1_amd64.deb \
  https://github.com/fengshuang1038/NetDiag/releases/download/v1.0.1/netdiag_1.0.1_amd64.deb
```

下载完成后必须核对大小与 Release API 返回的 `assets[].size` 一致；deb 可进一步用 `dpkg-deb --fsys-tarfile | tar -xO ... | md5sum` 校验图标与本地 `linux_icons/` 一致。

### 4. 服务器地址或代理变化

SSH 目标曾从 `171.12.200.26` 改为 `171.12.200.246`，连接前先 `ping` / 探测 22 端口。系统代理只在需要时临时开启，操作完成后恢复关闭，不要长期全局代理。

## 七、发布前检查清单

- [ ] `VERSION` 及所有硬编码版本位置已同步
- [ ] `python make_icon.py` 重新生成图标，`icon_preview.png` 正常
- [ ] Windows exe 重新打包，文件属性版本正确
- [ ] `git push` 触发 Actions，x64 deb 与 APK 构建、发布均成功
- [ ] ARM64 服务器重建 deb 并覆盖上传 Release
- [ ] 四个发行包与 Release 资产大小逐一一致，并同步到本机 Downloads
- [ ] deb 内 `VERSION` 与图标 MD5 校验通过；APK 内新图标资源齐全
- [ ] 临时脚本、token、预览图等未污染仓库（`git status` 干净）
