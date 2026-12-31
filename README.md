# NetDiag 网络诊断工具（原生桌面版）

**当前版本：v1.0.1**（Windows / Linux x64 / Linux ARM64 / Android 四平台发行包均内置版本号）

**纯原生 Qt 桌面软件**，包含 IP 存活扫描、端口扫描、路由追踪、大包 Ping 检测、长 Ping 存活检测五大功能。双击即打开应用窗口，不依赖任何浏览器内核，**兼容旧版 Windows 10**。界面采用 **Windows 11 Fluent 风格**：圆角无边框窗口、自绘标题栏、左侧导航栏、卡片式布局、Segoe UI 字体与系统蓝色强调色。

图标采用「雷达核心」设计：超椭圆圆角方形底板 + 亮蓝→深蓝渐变与青色柔光，主体为白色网络三角拓扑（青色发光核心）与带高亮扫描段的雷达环，贴合网络探测主题；小尺寸自动简化，Android 8+ 使用渐变背景 + 透明前景的自适应图标。

> 请仅对你有权测试的网络或主机使用本工具。

## 直接用（推荐）

双击 `dist\NetDiag.exe` 即可打开应用窗口。特点：

- **Win11 风格界面**：圆角窗口、自绘标题栏（最小化/最大化/关闭）、左侧导航栏、卡片布局，标题栏可拖动、双击最大化
- **纯原生界面**：基于 Qt 原生控件，不使用 WebView2 / MSHTML / IE，无需系统安装任何浏览器组件
- **无黑窗口**：程序以 GUI 模式运行，双击后只出现应用窗口
- **无需依赖**：单文件 exe，无需安装 Python，可单独复制到其他 Windows 电脑运行
- 关闭窗口即退出程序

## 为什么旧版 Win10 也能用

上一版基于 pywebview，需要系统自带 Edge WebView2，旧版 Win10 没有该组件时会回退到已废弃的 IE（MSHTML）内核导致界面失效。本版改用 PyQt5 原生控件，界面由 Qt 直接绘制，与浏览器完全无关，因此不受系统 WebView2 版本影响。

## 源码运行

双击 `start.bat`（需本机安装 Python 3.9+ 及 PyQt5），或命令行执行：

```
python native_app.py
```

## 重新打包 exe

双击 `build_windows.bat`（需联网安装依赖），产物在 `dist\NetDiag.exe`。

## 功能说明

| 功能 | 说明 |
|------|------|
| IP 存活扫描 | ICMP 探测在线主机，支持单 IP / CIDR / 起止范围 / 逗号分隔多目标；**每探测完一个 IP 就实时显示一行**，并显示扫描进度；结合 TTL、开放端口、服务横幅推断设备类型与操作系统版本，含置信度。最多 4096 个地址。 |
| 端口扫描 | TCP 连接探测开放端口，支持单主机 / 域名 / CIDR / IP 范围 / 多目标（最多 256 台）；端口写法：`common`（约 70 个常用端口）、`0-65535`（全部）、`80,443`（多个）、`8000-8080`（范围）、`22,80,8000-8080`（混合）；非阻塞异步扫描，速度快。 |
| 路由追踪 | 调用系统 `tracert` / `traceroute`，显示每一跳的 IP 与往返时间，兼容中文系统输出。 |
| 大包 Ping 检测 | 自定义 ICMP 包大小（1-65500 字节）与发送次数，逐次实时显示时间/延迟/TTL，统计丢包率与平均/最小/最大延迟。用于排查 MTU 与链路质量问题（1472 字节是以太网不分片最大值）。 |
| 长 Ping 存活检测 | 自定义 ping 次数（**不设上限**，可填任意大数值做长时间观测）、间隔、超时与包大小，连续探测并**逐次实时显示**，统计丢包率、平均延迟与抖动，判断链路稳定性。 |

五项功能均支持结果表格与复制结果。扫描在后台线程执行，界面不会卡死。

### 停止与结果查看

- 大包 Ping 检测、长 Ping 存活检测都带 **停止按钮**：检测进行中可随时点击结束，已完成的记录全部保留，摘要显示「已停止」。
- 结果区上方是一排指标胶囊（目标、发送/收到、丢包率、平均/最小/最大延迟、抖动等），宽度不足时自动换行，不会挤压下方表格。
- 表格占据结果卡片的主要空间；原始输出 / 逐次记录默认折叠，勾选标题右侧的开关即可展开。
- 关闭窗口时，正在运行的检测会自动中止并干净退出。

## 文件清单

- `dist\NetDiag.exe` — 纯原生单文件程序（旧版 Win10 可用）
- `native_app.py` — 原生 Qt 界面入口（含 Win11 风格导航、指标胶囊、停止控制）
- `server.py` — 扫描与指纹识别逻辑
- `app.ico` / `icon_preview.png` / `linux_icons/` — 各平台软件图标及预览
- `make_icon.py` — 全套图标生成脚本（需 Pillow + NumPy），输出 `app.ico`、`linux_icons/`、Android 各密度与自适应图标
- `VERSION` / `version.txt` — 统一版本号 / Windows exe 版本资源
- `build_windows.bat` / `start.bat` — 打包脚本 / 源码启动脚本
- `linux/build_deb_x64.sh` — Linux x64 deb 构建脚本（GitHub Actions 调用）
- `android/` — Android 工程（WebView 界面 + Java 原生扫描引擎 + 资源）
- `.github/workflows/build-platforms.yml` — 自动构建 Android APK 与 Linux x64 deb 并发布到 Release
- `README.md` / `TROUBLESHOOTING.md` — 使用说明 / 排坑说明
- `desktop.py` / `index.html` — 旧版（WebView 方案）桌面源码，保留备查；Android 工程内使用同源 `assets/index.html`

## 生成 / 更换图标

```bash
pip install pillow numpy
python make_icon.py
```

一次生成全部平台资源：`app.ico`（Windows 多尺寸）、`icon_preview.png`（512px 预览）、`linux_icons/netdiag-{48,64,128,256}.png`、Android 的 `mipmap-*dpi/ic_launcher.png` 与自适应图标（`drawable/ic_launcher_foreground.png` + `drawable/ic_launcher_background.xml`）。改完图标后按平台重新打包才会生效，更多图标相关排坑见 [TROUBLESHOOTING.md](TROUBLESHOOTING.md)。

## Linux（ARM64）打包与安装

在 Ubuntu 22.04+ / Debian 12+（aarch64）上：

```bash
sudo apt install python3-pyqt5 python3-venv
python3 -m venv --system-site-packages venv
venv/bin/pip install pyinstaller
pyinstaller --noconfirm --noconsole --onefile --name NetDiag \
  --add-data "app.ico:." --add-data "VERSION:." native_app.py
```

或直接使用 deb 安装包（见 Releases）：

```bash
sudo dpkg -i netdiag_1.0.1_arm64.deb
# 应用菜单搜索 NetDiag，或终端运行 netdiag
```

安装内容：`/opt/netdiag/NetDiag` 主程序、`/opt/netdiag/VERSION` 版本文件、`/usr/bin/netdiag` 命令行入口、应用菜单与图标。卸载：`sudo apt remove netdiag`。

## Android 版

Release 中的 `NetDiag-android.apk` 适用于 **Android 7.0+**（API 24），无需 root：

- 复用桌面版界面（WebView），扫描由 Java 原生引擎执行
- 支持 IP 存活扫描、端口扫描、路由追踪、大包 Ping、长 Ping 检测五个功能
- 版本号（versionName 1.0.1 / versionCode 2）同时显示在标题与页脚
- 已签名（APK Signature Scheme v2/v3），下载后直接安装即可

若系统提示「未知来源」，请在设置中允许安装未知应用。

本地构建（需 JDK 17、Android SDK 与 Gradle 8.4，配置 `android/local.properties` 指向 SDK）：

```bash
cd android
echo "sdk.dir=/path/to/android-sdk" > local.properties
gradle assembleRelease
# 产物：android/app/build/outputs/apk/release/app-release.apk
```

## Linux x64（amd64）版

`netdiag_1.0.1_amd64.deb` 适用于 Ubuntu 22.04+ / Debian 12+ 的 x86_64 机器：

```bash
sudo dpkg -i netdiag_1.0.1_amd64.deb
sudo apt -f install   # 如提示缺少依赖
```

安装后终端运行 `netdiag`，或在应用菜单搜索「NetDiag」。卸载：`sudo apt remove netdiag`。

## v1.0.1 更新

- 修复 Linux/Xwayland（GNOME Wayland 会话）桌面下窗口出现**黑框**的问题：Linux 平台改用不透明窗口、零透明边距、禁用依赖透明区的阴影特效，保留自绘标题栏。Windows / Android 版不受影响。
- 所有平台发行包内统一标注版本号 `1.0.1`。
- 重做各平台图标为「雷达核心」设计：超椭圆圆角方形 + 亮蓝→深蓝渐变柔光，白色网络三角拓扑与青色核心置于雷达扫描环内，取代旧版放大镜图标；16-32px 小尺寸自动简化，Android 8+ 使用渐变背景 + 透明前景的自适应图标。
- 修复 Android 版因端口服务映射数组越界导致的 `ExceptionInInitializerError` 崩溃。

## 自动构建

`.github/workflows/build-platforms.yml` 会在推送相关源码时自动构建 Android APK 与 Linux x64 deb，并覆盖上传到 Release v1.0.1 同名资产。源码中的 `android/`、`linux/` 与 `linux_icons/` 目录包含完整构建配置与图标资源。

- 触发路径：`android/**`、`linux/**`、`linux_icons/**`、`server.py`、`native_app.py`、`VERSION`、`version.txt`、`app.ico`、`make_icon.py` 及工作流文件本身；也可在 Actions 页面手动 `Run workflow`。
- 流程：`linux-x64` 与 `android` 两个构建 job 并行，完成后由 `publish` job 检出仓库、用 `gh release upload --clobber` 覆盖 `netdiag_<VERSION>_amd64.deb` 与 `NetDiag-android.apk`。
- GitHub Actions 不含 Windows exe 与 ARM64 deb：Windows exe 用 `build_windows.bat` 本地构建，ARM64 deb 在 ARM64 Linux 上构建后手动上传。

## 排坑说明

从源码生成图标、四平台打包、Linux 运行环境、Android 崩溃修复到 GitHub Actions 发布，所有踩过的坑与解决办法汇总在 [TROUBLESHOOTING.md](TROUBLESHOOTING.md)。遇到构建失败、图标不生效、deb 黑框、APK 装不上、版本号不一致等情况，先查这份文档。

## 版本号说明

统一版本源文件为 `VERSION`（当前 `1.0.1`），各发行包中均可查到版本号：

| 平台 | 版本号位置 |
|---|---|
| Windows `NetDiag.exe` | 文件属性「产品版本/文件版本」、窗口标题栏与「关于」对话框、内置 `VERSION` 文件 |
| Linux deb（amd64 / arm64） | `dpkg -l netdiag` 版本、`/opt/netdiag/VERSION`、窗口标题栏与「关于」对话框 |
| Android APK | 系统应用信息 `versionName=1.0.1 / versionCode=2`、页面标题与页脚 |
