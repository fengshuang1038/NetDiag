#!/usr/bin/env python3
"""本地网络诊断工具：IP 存活扫描、端口扫描、路由追踪。

仅使用 Python 标准库 + 系统自带的 ping / traceroute，无需安装依赖。
默认只监听 127.0.0.1，仅供本机浏览器访问。
"""

from __future__ import annotations

import errno
import ipaddress
import json
import locale
import os
import re
import select
import selectors
import socket
import ssl
import subprocess
import sys
import threading
import time
import webbrowser
from concurrent.futures import ThreadPoolExecutor, as_completed
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

# PyInstaller 打包后资源被解压到 sys._MEIPASS，源码运行时使用脚本所在目录
if getattr(sys, "frozen", False):
    BASE_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
else:
    BASE_DIR = Path(__file__).resolve().parent
MAX_HOSTS = 4096
MAX_PORTS = 65535
MAX_SCAN_HOSTS = 256
MAX_PORT_TASKS = 200000
IS_WINDOWS = sys.platform.startswith("win")
IS_LINUX = sys.platform.startswith("linux")

# GUI（--noconsole）模式下调用 ping/tracert 等子进程，默认会各自弹出一个黑色
# 控制台窗口。加上 CREATE_NO_WINDOW 让子进程在后台静默运行，避免刷屏弹窗。
SUBPROCESS_FLAGS = subprocess.CREATE_NO_WINDOW if IS_WINDOWS else 0

COMMON_PORTS = {
    7: "echo", 21: "ftp", 22: "ssh", 23: "telnet", 25: "smtp", 53: "dns",
    67: "dhcp-server", 68: "dhcp-client", 69: "tftp", 80: "http", 88: "kerberos",
    110: "pop3", 111: "rpcbind", 123: "ntp", 135: "msrpc", 137: "netbios-ns",
    139: "netbios-ssn", 143: "imap", 161: "snmp", 162: "snmp-trap", 179: "bgp",
    389: "ldap", 427: "svrloc", 443: "https", 445: "smb", 465: "smtps",
    514: "syslog", 515: "printer", 587: "smtp-submission", 631: "ipp",
    636: "ldaps", 993: "imaps", 995: "pop3s", 1025: "mstask", 1080: "socks",
    1433: "mssql", 1521: "oracle", 1723: "pptp", 1883: "mqtt", 2049: "nfs",
    2082: "cpanel", 2083: "cpanel-ssl", 2121: "ftp-alt", 2181: "zookeeper",
    2375: "docker", 2483: "mysql-alt", 3306: "mysql", 3389: "rdp",
    3690: "svn", 4369: "erlang-epmd", 4443: "https-alt", 5000: "upnp",
    5060: "sip", 5432: "postgresql", 5601: "kibana", 5672: "rabbitmq",
    5900: "vnc", 5984: "couchdb", 6001: "x11", 6379: "redis",
    6443: "kubernetes", 7001: "weblogic", 7070: "rtsp-alt", 8000: "http-alt",
    8008: "http-alt", 8069: "odoo", 8080: "http-proxy", 8081: "http-alt",
    8088: "http-alt", 8090: "http-alt", 8443: "https-alt", 8500: "consul",
    8545: "ethereum-jsonrpc", 8880: "http-alt", 8888: "http-alt",
    9000: "php-fpm", 9001: "supervisor", 9042: "cassandra", 9090: "prometheus",
    9092: "kafka", 9200: "elasticsearch", 9300: "elasticsearch-node",
    9418: "git", 10000: "webmin", 11211: "memcached", 15672: "rabbitmq-mgmt",
    16379: "redis-cluster", 27017: "mongodb", 27018: "mongodb-shard",
    50000: "db2",
}

# 指纹识别使用的少量关键端口，兼顾信息量与扫描速度
FINGERPRINT_PORTS = [
    21, 22, 23, 53, 80, 135, 139, 443, 445, 1883,
    3306, 3389, 5432, 6379, 8080, 9100, 9200,
]
HTTP_PORTS = {80, 8080, 8000, 8888}


def parse_targets(text: str) -> list[str]:
    """解析 IP / CIDR / 起止范围 / 逗号分隔列表，返回去重后的 IP 字符串。"""
    if not text or not text.strip():
        raise ValueError("目标地址不能为空")

    found: set[str] = set()
    for part in re.split(r"[,\s;]+", text.strip()):
        if not part:
            continue
        if "-" in part and "/" not in part:
            left, right = part.split("-", 1)
            left, right = left.strip(), right.strip()
            try:
                start = ipaddress.ip_address(left)
                if "." in right or ":" in right:
                    end = ipaddress.ip_address(right)
                else:
                    pieces = str(start).split(".")
                    if len(pieces) != 4 or not right.isdigit():
                        raise ValueError
                    pieces[-1] = right
                    end = ipaddress.ip_address(".".join(pieces))
            except ValueError as exc:
                raise ValueError(f"无法解析地址范围：{part}") from exc
            if int(start) > int(end):
                start, end = end, start
            for network in ipaddress.summarize_address_range(start, end):
                for ip in network:
                    found.add(str(ip))
        else:
            try:
                network = ipaddress.ip_network(part, strict=False)
            except ValueError as exc:
                raise ValueError(f"无法解析目标：{part}") from exc
            for ip in network:
                found.add(str(ip))

    if not found:
        raise ValueError("没有解析出任何有效的 IP 地址")
    if len(found) > MAX_HOSTS:
        raise ValueError(f"目标主机数 {len(found)} 超过上限 {MAX_HOSTS}，请缩小范围")
    return sorted(found, key=lambda value: ipaddress.ip_address(value))


def parse_ports(text: str) -> list[int]:
    """解析端口列表，支持 common / 80,443 / 1-1024 等写法。"""
    if not text or not text.strip():
        raise ValueError("端口不能为空")
    value = text.strip().lower()
    if value in ("common", "常用", "all", "全部"):
        ports = list(range(0, MAX_PORTS + 1)) if value in ("all", "全部") else list(COMMON_PORTS)
    else:
        ports = []
        for chunk in re.split(r"[,\s;]+", value):
            if not chunk:
                continue
            if "-" in chunk:
                start, end = chunk.split("-", 1)
                try:
                    low, high = int(start), int(end)
                except ValueError as exc:
                    raise ValueError(f"无法解析端口范围：{chunk}") from exc
                if low > high:
                    low, high = high, low
                ports.extend(range(low, high + 1))
            else:
                try:
                    ports.append(int(chunk))
                except ValueError as exc:
                    raise ValueError(f"无法解析端口：{chunk}") from exc
    ports = sorted({p for p in ports if 0 <= p <= MAX_PORTS})
    if not ports:
        raise ValueError("没有有效的端口")
    if len(ports) > MAX_PORTS + 1:
        raise ValueError(f"端口数量超过上限 {MAX_PORTS + 1}")
    return ports


def service_name(port: int) -> str:
    if port in COMMON_PORTS:
        return COMMON_PORTS[port]
    try:
        return socket.getservbyport(port, "tcp")
    except OSError:
        return "unknown"


def decode_system_output(data: bytes) -> str:
    """解码系统命令输出。

    中文 Windows 的 ping/tracert 使用系统 ANSI 代码页（GBK/CP936），
    而嵌入的 Python 可能是 UTF-8 模式，此时 locale 编码并不可靠。
    优先按候选编码逐个尝试，取第一个无乱码的结果。
    """
    candidates = ["utf-8"]
    if IS_WINDOWS:
        candidates += ["mbcs", "cp936", "gbk"]
    else:
        candidates.append(locale.getpreferredencoding(False))
    for encoding in candidates:
        try:
            return data.decode(encoding)
        except (UnicodeDecodeError, LookupError):
            continue
    return data.decode("utf-8", errors="replace")


def run_system_command(cmd: list[str], timeout: float) -> str:
    """运行系统命令并返回已正确解码的输出文本。"""
    result = subprocess.run(
        cmd, capture_output=True, timeout=timeout, creationflags=SUBPROCESS_FLAGS,
    )
    return decode_system_output(result.stdout) + decode_system_output(result.stderr)


def ping_host(ip: str, timeout: float, packet_size: int = 0) -> dict:
    """对单个 IP 执行一次 ICMP 探测，并提取 TTL 用于系统指纹推断。

    packet_size > 0 时发送指定字节数的载荷（大包 ping，用于检测 MTU / 大包连通性）。
    """
    is_ipv6 = ":" in ip
    if IS_WINDOWS:
        # -l 指定发送缓冲区字节数（ICMP 载荷大小）
        cmd = ["ping", "-n", "1", "-w", str(max(1, int(timeout * 1000)))]
        if packet_size > 0:
            cmd += ["-l", str(packet_size)]
        cmd.append(ip)
    else:
        # -s 指定 ICMP 载荷字节数
        cmd = ["ping"]
        if is_ipv6:
            cmd.append("-6")
        cmd += ["-c", "1", "-W", str(max(1, int(timeout))), "-n"]
        if packet_size > 0:
            cmd += ["-s", str(packet_size)]
        cmd.append(ip)
    base = {"ip": ip, "alive": False, "latency_ms": None, "ttl": None}
    try:
        result = subprocess.run(
            cmd, capture_output=True, timeout=max(2.0, timeout + 2),
            creationflags=SUBPROCESS_FLAGS,
        )
        output = decode_system_output(result.stdout) + decode_system_output(result.stderr)
        latency = re.search(r"(?:time|时间)\s*[<=]\s*([\d.]+)\s*ms", output, re.I)
        ttl = re.search(r"\bttl[=:]\s*(\d{1,3})\b", output, re.I)
        # 大包 ping 可能被中间设备分片或直接丢弃，返回码 0 即有响应
        base.update({
            "alive": result.returncode == 0,
            "latency_ms": float(latency.group(1)) if latency else None,
            "ttl": int(ttl.group(1)) if ttl else None,
        })
        return base
    except subprocess.TimeoutExpired:
        return base


def large_ping(target: str, packet_size: int, timeout: float, count: int = 1,
               progress=None, stop_event=None) -> dict:
    """自定义大包 ping 检测。

    对目标逐次发送指定大小的 ICMP 包（Windows `-l` / Linux `-s`），检测大包能否
    正常往返（常用于 MTU / 链路质量排查）。用循环单次 ping，避免依赖系统输出格式，
    并支持 progress 回调逐个显示结果、stop_event 中途停止。
    """
    host = resolve_host(target)
    packet_size = int(min(max(packet_size, 1), 65500))     # ping 载荷上限约 65500
    count = int(min(max(count, 1), 100000))
    timeout = min(max(timeout, 0.2), 10.0)

    latencies = []
    ttl = None
    raw_lines = []
    stopped = False
    for i in range(count):
        if stop_event is not None and stop_event.is_set():
            stopped = True
            break
        item = ping_host(host, timeout, packet_size)
        if item["alive"]:
            latencies.append(item["latency_ms"] or 0.0)
            if item.get("ttl"):
                ttl = item["ttl"]
            raw_lines.append(f"第 {i + 1} 次：回复 时间={item['latency_ms']}ms "
                             f"TTL={item.get('ttl')} 字节={packet_size}")
        else:
            raw_lines.append(f"第 {i + 1} 次：请求超时 / 无响应（包大小 {packet_size}）")
        if progress:
            try:
                progress({"seq": i + 1, "latency_ms": item["latency_ms"],
                          "alive": item["alive"], "ttl": item.get("ttl"),
                          "time": time.strftime("%H:%M:%S")}, i + 1, count)
            except Exception:  # noqa: BLE001
                pass

    sent = len(raw_lines)
    received = len(latencies)
    loss = round(100.0 * (sent - received) / sent, 1) if sent else 0.0
    if received:
        error = ""
    elif stopped:
        error = "已手动停止"
    else:
        error = "无响应（大包可能被丢弃或目标禁 ping）"
    return {
        "target": target, "resolved_ip": host, "packet_size": packet_size,
        "count": count, "alive": received > 0, "sent": sent, "received": received,
        "loss": loss, "latencies": latencies,
        "avg_ms": round(sum(latencies) / len(latencies), 2) if latencies else None,
        "max_ms": max(latencies) if latencies else None,
        "min_ms": min(latencies) if latencies else None,
        "ttl": ttl, "stopped": stopped,
        "error": error,
        "raw": "\n".join(raw_lines),
    }


def long_ping(target: str, count: int, interval: float, timeout: float,
              packet_size: int = 0, progress=None, stop_event=None) -> dict:
    """自定义长 ping 存活检测。

    逐次发送 ICMP 包（每次间隔 interval 秒），统计丢包率、延迟抖动，判断链路稳定性。
    用循环单次 ping 而非一次多条，避免 Windows `-i` 是 TTL 而非间隔的问题，
    同时支持 progress 回调逐个显示每次结果、stop_event 立即停止。
    次数不设实际上限，配合停止按钮可长时间持续探测。
    """
    host = resolve_host(target)
    count = int(min(max(count, 1), 10000000))
    interval = round(min(max(interval, 0.2), 5.0), 1)
    timeout = min(max(timeout, 0.2), 10.0)
    packet_size = int(min(max(packet_size, 0), 65500))

    latencies = []
    ttl = None
    raw_lines = []
    stopped = False
    for i in range(count):
        if stop_event is not None and stop_event.is_set():
            stopped = True
            break
        item = ping_host(host, timeout, packet_size)
        if item["alive"]:
            latencies.append(item["latency_ms"] or 0.0)
            if item.get("ttl"):
                ttl = item["ttl"]
            raw_lines.append(f"第 {i + 1} 次：回复 时间={item['latency_ms']}ms TTL={item.get('ttl')}")
        else:
            raw_lines.append(f"第 {i + 1} 次：请求超时 / 无响应")
        if progress:
            try:
                progress({"seq": i + 1, "latency_ms": item["latency_ms"],
                          "alive": item["alive"], "ttl": item.get("ttl"),
                          "time": time.strftime("%H:%M:%S")}, i + 1, count)
            except Exception:  # noqa: BLE001
                pass
        if i < count - 1:
            # 用 Event.wait 代替 sleep，停止时无需等完整个间隔
            if stop_event is not None:
                if stop_event.wait(interval):
                    stopped = True
                    break
            else:
                time.sleep(interval)

    sent = len(raw_lines)
    received = len(latencies)
    loss = round(100.0 * (sent - received) / sent, 1) if sent else 0.0
    jitter = (max(latencies) - min(latencies)) if len(latencies) >= 2 else None
    if received:
        error = ""
    elif stopped:
        error = "已手动停止"
    else:
        error = "无响应（可能被丢弃或目标禁 ping）"
    return {
        "target": target, "resolved_ip": host, "count": count,
        "interval": interval, "packet_size": packet_size,
        "alive": received > 0, "sent": sent, "received": received, "loss": loss,
        "latencies": latencies,
        "avg_ms": round(sum(latencies) / len(latencies), 2) if latencies else None,
        "max_ms": max(latencies) if latencies else None,
        "min_ms": min(latencies) if latencies else None,
        "jitter": round(jitter, 2) if jitter is not None else None,
        "ttl": ttl, "stopped": stopped,
        "error": error,
        "raw": "\n".join(raw_lines),
    }


def probe_banner(ip: str, port: int, timeout: float):
    """连接端口并尽量读取服务横幅，返回 (port, banner) 或 None。"""
    family = socket.AF_INET6 if ":" in ip else socket.AF_INET
    sock = socket.socket(family, socket.SOCK_STREAM)
    sock.settimeout(timeout)
    try:
        sock.connect((ip, port))
        if port in HTTP_PORTS:
            host = f"[{ip}]" if ":" in ip else ip
            request = (
                f"GET / HTTP/1.0\r\nHost: {host}\r\n"
                "User-Agent: NetDiag/1.0\r\n\r\n"
            ).encode()
            try:
                sock.sendall(request)
            except OSError:
                pass
        elif port == 443:
            try:
                context = ssl.create_default_context()
                context.check_hostname = False
                context.verify_mode = ssl.CERT_NONE
                tls = context.wrap_socket(sock, server_hostname=ip)
                tls.settimeout(timeout)
                tls.sendall(b"GET / HTTP/1.0\r\nHost: localhost\r\n\r\n")
                sock = tls
            except Exception:  # noqa: BLE001 - TLS 失败时仍保留端口开放信息
                pass
        sock.settimeout(min(timeout, 0.4))
        try:
            data = sock.recv(512)
        except (socket.timeout, OSError):
            data = b""
        banner = data.decode("utf-8", errors="replace")
        banner = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", " ", banner)
        banner = re.sub(r"\s+", " ", banner).strip()[:300]
        return port, banner
    except (socket.timeout, ConnectionRefusedError, OSError):
        return None
    finally:
        sock.close()


def infer_os(ttl: int | None, open_ports: list[int], banners: list[str]) -> tuple[str, str, str, str]:
    """根据服务横幅与 TTL 推断操作系统及版本。"""
    text = " ".join(banners)
    lower = text.lower()
    os_name = ""
    version = ""
    evidence = []

    patterns = [
        (r"microsoft-iis/(\d+\.\d+)", "Windows Server", lambda m: "IIS " + m.group(1)),
        (r"windows", "Windows", lambda m: ""),
        (r"ubuntu[/-](\d+\.\d+)", "Ubuntu Linux", lambda m: m.group(1)),
        (r"ubuntu", "Ubuntu Linux", lambda m: ""),
        (r"debian", "Debian Linux", lambda m: ""),
        (r"centos", "CentOS Linux", lambda m: ""),
        (r"fedora", "Fedora Linux", lambda m: ""),
        (r"alpine", "Alpine Linux", lambda m: ""),
        (r"rhel|red hat", "Red Hat Linux", lambda m: ""),
    ]
    for pattern, name, version_fn in patterns:
        match = re.search(pattern, lower)
        if match:
            os_name = name
            version = version_fn(match)
            evidence.append(text[:120])
            break

    extra = []
    for pattern, label in (
        (r"openssh[_-](\d+\.\d+[a-z]?\d*)", "OpenSSH"),
        (r"nginx/([\d.]+)", "nginx"),
        (r"apache/([\d.]+)", "Apache"),
        (r"postfix", "Postfix"),
    ):
        match = re.search(pattern, lower)
        if match:
            extra.append(label + " " + (match.group(1) if match.lastindex else "").strip())

    if os_name:
        version = " · ".join(part for part in (version, ", ".join(extra)) if part)
        confidence = "高"
    elif extra:
        os_name = "Linux/Unix（推测）"
        version = ", ".join(extra)
        confidence = "中"
        evidence.append(text[:120])
    elif ttl is not None:
        if ttl >= 240:
            os_name = "网络设备/Unix（TTL 推测）"
        elif ttl >= 120:
            os_name = "Windows（TTL 推测）"
        elif ttl >= 60:
            os_name = "Linux/Unix（TTL 推测）"
        elif ttl >= 30:
            os_name = "Unix（TTL 推测）"
        else:
            os_name = "未知"
        confidence = "低"
    else:
        os_name, confidence = "未知", "低"

    if ttl is not None:
        evidence.append(f"TTL={ttl}")
    return os_name, version or "未知", confidence, "；".join(evidence)[:240]


def infer_device(open_ports: list[int], banners: list[str], ttl: int | None) -> str:
    """根据开放端口组合与服务横幅推断设备类型。"""
    text = " ".join(banners).lower()
    ports = set(open_ports)
    if ports & {9100, 9101, 9102} or "jetdirect" in text or "printer" in text:
        return "打印机"
    if any(word in text for word in ("hikvision", "dahua", "camera", "rtsp")):
        return "网络摄像头"
    windows_hint = any(word in text for word in ("windows", "microsoft-iis", "microsoft"))
    linux_hint = any(word in text for word in (
        "ubuntu", "debian", "centos", "fedora", "rhel", "linux", "openssh", "apache", "nginx"
    ))
    if 3389 in ports or ports & {445, 139, 135}:
        if linux_hint and not windows_hint:
            return "Linux 服务器" if ports & {22, 80, 443, 8080, 3306} else "Linux 主机"
        if windows_hint:
            return "Windows 服务器" if ports & {80, 443} else "Windows 主机"
        return "Windows 主机"
    if 53 in ports:
        return "DNS 服务器"
    if ports & {3306, 5432, 27017, 6379, 9200, 9042}:
        return "数据库/缓存服务器"
    if 1883 in ports:
        return "IoT/消息设备"
    if 22 in ports:
        return "Linux 服务器" if ports & {80, 443, 8080} else "Linux 主机"
    if ports & {80, 443, 8080}:
        return "Web 服务器"
    if 21 in ports:
        return "文件服务器"
    if ttl is not None and ttl >= 240:
        return "网络设备"
    return "未知设备"


def fingerprint_host(ip: str, ttl: int | None, timeout: float) -> dict:
    """对单个存活主机做轻量端口与横幅探测，生成设备/系统指纹。"""
    timeout = min(max(timeout, 0.2), 1.0)
    open_ports: list[int] = []
    banners: list[str] = []
    with ThreadPoolExecutor(max_workers=8) as pool:
        futures = [pool.submit(probe_banner, ip, port, timeout) for port in FINGERPRINT_PORTS]
        for future in as_completed(futures):
            item = future.result()
            if item:
                port, banner = item
                open_ports.append(port)
                if banner:
                    banners.append(banner)
    open_ports.sort()
    os_name, version, confidence, evidence = infer_os(ttl, open_ports, banners)
    return {
        "os": os_name,
        "os_version": version,
        "device_type": infer_device(open_ports, banners, ttl),
        "confidence": confidence,
        "evidence": evidence,
        "fingerprint_ports": open_ports,
    }


def scan_ip(target: str, timeout: float, workers: int, fingerprint: bool = True,
            progress=None) -> dict:
    """扫描 IP 存活状态。

    progress: 可选的回调 progress(item, done, total)，每完成一个主机的探测就调用一次，
    用于界面实时逐个显示结果。回调在后台线程中触发，界面端需自行切回主线程。
    """
    hosts = parse_targets(target)
    timeout = min(max(timeout, 0.2), 10.0)
    workers = min(max(workers, 1), 256)
    total = len(hosts)
    results = []
    done_count = 0
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(ping_host, ip, timeout): ip for ip in hosts}
        for future in as_completed(futures):
            item = future.result()
            results.append(item)
            done_count += 1
            if progress:
                try:
                    progress(item, done_count, total)
                except Exception:  # noqa: BLE001 - 回调异常不应中断扫描
                    pass
    results.sort(key=lambda item: ipaddress.ip_address(item["ip"]))
    for item in results:
        item.setdefault("os", "未知")
        item.setdefault("os_version", "未知")
        item.setdefault("device_type", "未知设备")
        item.setdefault("confidence", "低")
        item.setdefault("evidence", "")
        item.setdefault("fingerprint_ports", [])

    alive = [item for item in results if item["alive"]]
    if fingerprint and alive:
        fp_timeout = min(max(timeout, 0.3), 1.0)
        with ThreadPoolExecutor(max_workers=min(max(workers, 4), 16)) as pool:
            futures = {
                pool.submit(fingerprint_host, item["ip"], item.get("ttl"), fp_timeout): item
                for item in alive
            }
            for future in as_completed(futures):
                futures[future].update(future.result())

    return {
        "target": target,
        "total": len(hosts),
        "alive_count": len(alive),
        "hosts": alive,
        "all_results": results,
        "fingerprint_enabled": fingerprint,
    }


def resolve_host(host: str) -> str:
    host = host.strip()
    if not host:
        raise ValueError("主机不能为空")
    try:
        ipaddress.ip_address(host)
        return host
    except ValueError:
        pass
    try:
        infos = socket.getaddrinfo(host, None)
        return infos[0][4][0]
    except socket.gaierror as exc:
        raise ValueError(f"无法解析主机：{host}") from exc


def parse_host_targets(text: str) -> list[str]:
    """解析端口扫描目标：IP/域名、CIDR、IP 范围、逗号分隔的多目标。"""
    if not text or not text.strip():
        raise ValueError("目标主机不能为空")

    def is_ip_literal(value: str) -> bool:
        try:
            ipaddress.ip_address(value)
            return True
        except ValueError:
            return False

    hosts: list[str] = []
    seen: set[str] = set()
    for part in re.split(r"[,\s;]+", text.strip()):
        if not part:
            continue
        range_like = re.match(r"^\d{1,3}(?:\.\d{1,3}){3}\s*-\s*\d", part)
        if is_ip_literal(part) or "/" in part or range_like:
            candidates = parse_targets(part)
        else:
            candidates = [resolve_host(part)]
        for candidate in candidates:
            if candidate not in seen:
                seen.add(candidate)
                hosts.append(candidate)
    if not hosts:
        raise ValueError("没有解析出任何有效的目标主机")
    if len(hosts) > MAX_SCAN_HOSTS:
        raise ValueError(f"目标主机数 {len(hosts)} 超过端口扫描上限 {MAX_SCAN_HOSTS}，请缩小范围")
    return hosts


def scan_port(host: str, port: int, timeout: float, grab_banner: bool) -> dict | None:
    family = socket.AF_INET6 if ":" in host else socket.AF_INET
    sock = socket.socket(family, socket.SOCK_STREAM)
    sock.settimeout(timeout)
    try:
        sock.connect((host, port))
        banner = ""
        if grab_banner:
            sock.settimeout(0.4)
            try:
                data = sock.recv(256)
                banner = data.decode("utf-8", errors="replace").strip()
                banner = re.sub(r"[\r\n\t]+", " ", banner)[:160]
            except (socket.timeout, OSError):
                pass
        return {
            "port": port,
            "service": service_name(port),
            "banner": banner,
        }
    except (socket.timeout, ConnectionRefusedError, OSError):
        return None
    finally:
        sock.close()


def listening_ports_from_proc() -> set[int]:
    """从 Linux /proc/net/tcp{,6} 读取处于 LISTEN 状态的本地端口。"""
    ports: set[int] = set()
    for path in ("/proc/net/tcp", "/proc/net/tcp6"):
        try:
            with open(path, encoding="utf-8") as handle:
                next(handle, None)
                for line in handle:
                    parts = line.split()
                    if len(parts) < 4 or parts[3] != "0A":  # 0A = TCP_LISTEN
                        continue
                    try:
                        ports.add(int(parts[1].rsplit(":", 1)[-1], 16))
                    except ValueError:
                        continue
        except OSError:
            continue
    return ports


def scan_ports_async(
    hosts: list[str], ports: list[int], timeout: float,
    grab_banner: bool, max_inflight: int,
) -> dict[str, list[dict]]:
    """基于 selectors 的非阻塞 TCP connect 扫描，单线程维持大量并发连接。

    相比每端口一个线程的写法，省去线程创建/切换和大量 Future 对象的开销，
    同时通过 max_inflight 控制同时打开的文件描述符数量。
    """
    open_by_host: dict[str, list[dict]] = {host: [] for host in hosts}
    selector = selectors.DefaultSelector()
    inflight: dict[socket.socket, tuple[str, int, float]] = {}
    in_progress_errors = {
        errno.EINPROGRESS, errno.EALREADY, errno.EINTR,
        getattr(errno, "EWOULDBLOCK", errno.EAGAIN),
    }

    def task_stream():
        for host in hosts:
            family = socket.AF_INET6 if ":" in host else socket.AF_INET
            for port in ports:
                yield host, family, port

    tasks = task_stream()
    exhausted = False

    def record_open(host: str, port: int, sock: socket.socket) -> None:
        banner = ""
        if grab_banner:
            try:
                if select.select([sock], [], [], 0.2)[0]:
                    data = sock.recv(256)
                    banner = re.sub(r"[\r\n\t]+", " ", data.decode("utf-8", "replace").strip())[:160]
            except (OSError, ValueError):
                pass
        open_by_host[host].append({
            "port": port,
            "service": service_name(port),
            "banner": banner,
        })

    def fill(now: float) -> None:
        nonlocal exhausted
        while not exhausted and len(inflight) < max_inflight:
            try:
                host, family, port = next(tasks)
            except StopIteration:
                exhausted = True
                break
            sock = socket.socket(family, socket.SOCK_STREAM)
            sock.setblocking(False)
            try:
                error = sock.connect_ex((host, port))
            except OSError:
                sock.close()
                continue
            if error == 0:
                record_open(host, port, sock)
                sock.close()
                continue
            if error in in_progress_errors:
                try:
                    selector.register(sock, selectors.EVENT_WRITE, data=(host, port, now))
                    inflight[sock] = (host, port, now)
                except (KeyError, ValueError, OSError):
                    sock.close()
            else:
                sock.close()

    fill(time.monotonic())
    while inflight:
        events = selector.select(timeout=0.05)
        now = time.monotonic()
        for key, _ in events:
            sock = key.fileobj
            host, port, _ = key.data
            try:
                selector.unregister(sock)
            except KeyError:
                pass
            inflight.pop(sock, None)
            try:
                if sock.getsockopt(socket.SOL_SOCKET, socket.SO_ERROR) == 0:
                    record_open(host, port, sock)
            except OSError:
                pass
            finally:
                sock.close()
        for sock, (_, _, start) in list(inflight.items()):
            if now - start >= timeout:
                try:
                    selector.unregister(sock)
                except KeyError:
                    pass
                inflight.pop(sock, None)
                sock.close()
        fill(now)
    selector.close()
    return open_by_host


def scan_ports(target: str, ports_text: str, timeout: float, workers: int, grab_banner: bool) -> dict:
    hosts = parse_host_targets(target)
    ports = parse_ports(ports_text)
    timeout = min(max(timeout, 0.05), 10.0)
    max_inflight = min(max(workers, 32), 4096)
    task_count = len(hosts) * len(ports)
    if task_count > MAX_PORT_TASKS:
        raise ValueError(
            f"扫描任务数 {task_count} 超过上限 {MAX_PORT_TASKS}，请减少主机数量或缩小端口范围"
        )

    # 本机回环地址：直接读取系统监听 socket 表，几乎瞬时完成
    loopback_only = (
        IS_LINUX and len(hosts) == 1 and Path("/proc/net/tcp").exists()
        and hosts[0] in ("127.0.0.1", "::1")
    )
    if loopback_only:
        listening = listening_ports_from_proc()
        open_ports = []
        for port in ports:
            if port not in listening:
                continue
            banner = ""
            if grab_banner:
                result = scan_port(hosts[0], port, timeout, True)
                banner = result["banner"] if result else ""
            open_ports.append({
                "port": port,
                "service": service_name(port),
                "banner": banner,
            })
        open_by_host = {hosts[0]: open_ports}
    else:
        open_by_host = scan_ports_async(hosts, ports, timeout, grab_banner, max_inflight)

    host_results = []
    for host in hosts:
        open_ports = sorted(open_by_host[host], key=lambda item: item["port"])
        host_results.append({
            "target": host,
            "resolved_ip": resolve_host(host),
            "scanned": len(ports),
            "open_count": len(open_ports),
            "ports": open_ports,
        })

    result = {
        "target": target,
        "total_hosts": len(hosts),
        "scanned_ports": len(ports),
        "total_open": sum(item["open_count"] for item in host_results),
        "hosts": host_results,
    }
    # 单目标时保留旧字段，兼容原有调用方式
    if len(host_results) == 1:
        result.update({
            "resolved_ip": host_results[0]["resolved_ip"],
            "scanned": host_results[0]["scanned"],
            "open_count": host_results[0]["open_count"],
            "ports": host_results[0]["ports"],
        })
    return result


IPV4_RE = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")
IPV6_RE = re.compile(r"(?<![:\w])(?:[0-9a-fA-F]{0,4}:){2,7}[0-9a-fA-F]{0,4}(?![:\w])")
MS_RE = re.compile(r"([\d.]+)\s*(?:ms|毫秒)")
HOP_RE = re.compile(r"^\s*(\d+)\??(?::|\s)\s*(.*)$")


def parse_trace_line(line: str) -> dict | None:
    match = HOP_RE.match(line)
    if not match:
        return None
    hop = int(match.group(1))
    rest = match.group(2)
    ips = IPV4_RE.findall(rest) + IPV6_RE.findall(rest)
    times = MS_RE.findall(rest)
    if not ips:
        ips = ["*"] * max(1, min(len(times), 3))
    elif len(ips) < 3:
        ips = ips + ["*"] * (3 - len(ips))
    return {
        "hop": hop,
        "ips": ips[:3],
        "rtt_ms": times[:3],
        "timeout": not times,
    }


def trace_route(target: str, max_hops: int, timeout: float) -> dict:
    host = target.strip()
    if not host:
        raise ValueError("目标主机不能为空")
    max_hops = min(max(max_hops, 1), 64)
    timeout = min(max(timeout, 0.2), 10.0)
    try:
        resolved = resolve_host(host)
    except ValueError:
        resolved = host

    if IS_WINDOWS:
        commands = [
            ["tracert", "-d", "-h", str(max_hops), "-w", str(int(timeout * 1000)), host]
        ]
    else:
        commands = [
            ["traceroute", "-n", "-q", "1", "-m", str(max_hops), "-w", str(timeout), host],
            ["tracepath", "-n", "-m", str(max_hops), host],
        ]

    def run_command(cmd):
        try:
            return run_system_command(cmd, max_hops * (timeout + 0.5) + 15)
        except (FileNotFoundError, subprocess.TimeoutExpired):
            return ""

    def hops_from(text):
        parsed = {}
        for line in text.splitlines():
            hop = parse_trace_line(line)
            if not hop:
                continue
            number = hop["hop"]
            # 同一跳可能出现多行（如 tracepath 的 pmtu 行），优先保留有响应的那行
            if number not in parsed or (parsed[number]["timeout"] and not hop["timeout"]):
                parsed[number] = hop
        return [parsed[key] for key in sorted(parsed)]

    def all_timeouts(parsed):
        return bool(parsed) and all(h["timeout"] for h in parsed)

    output = ""
    used = ""
    for cmd in commands:
        candidate = run_command(cmd)
        if not candidate.strip():
            continue
        output, used = candidate, cmd[0]
        if not all_timeouts(hops_from(candidate)):
            break

    if not output.strip():
        raise RuntimeError("路由追踪失败：未找到可用命令或命令执行超时")

    hops = hops_from(output)
    # ICMP/UDP 被防火墙拦截时，尝试 TCP 模式追踪（需要 root 权限）
    if all_timeouts(hops) and not IS_WINDOWS:
        for port in (80, 443, 53):
            tcp_cmd = [
                "traceroute", "-T", "-n", "-q", "1", "-m", str(max_hops),
                "-w", str(timeout), "-p", str(port), host,
            ]
            candidate = run_command(tcp_cmd)
            parsed = hops_from(candidate)
            if parsed and not all_timeouts(parsed):
                output, used, hops = candidate, f"traceroute (TCP/{port})", parsed
                break

    reached = any(resolved in hop["ips"] for hop in hops) if hops else False
    return {
        "target": host,
        "resolved_ip": resolved,
        "tool": used,
        "reached": reached,
        "hops": hops,
        "raw": output.strip(),
    }


class Handler(BaseHTTPRequestHandler):
    server_version = "NetDiag/1.0"

    def log_message(self, fmt, *args):
        print("[%s] %s" % (self.log_date_time_string(), fmt % args))

    def send_json(self, status: int, payload: dict):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def send_file(self, filename: str, content_type: str):
        path = BASE_DIR / filename
        if not path.exists():
            self.send_error(404)
            return
        body = path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if path in ("/", "/index.html"):
            self.send_file("index.html", "text/html; charset=utf-8")
        elif path == "/favicon.ico":
            self.send_response(204)
            self.end_headers()
        else:
            self.send_error(404)

    def do_POST(self):
        path = self.path.split("?", 1)[0]
        try:
            length = int(self.headers.get("Content-Length", "0"))
            data = json.loads(self.rfile.read(length) or b"{}")
        except (ValueError, json.JSONDecodeError) as exc:
            self.send_json(400, {"error": f"请求格式错误：{exc}"})
            return

        try:
            if path == "/api/scan-ip":
                result = scan_ip(
                    str(data.get("target", "")),
                    float(data.get("timeout", 1.0)),
                    int(data.get("workers", 64)),
                    bool(data.get("fingerprint", True)),
                )
            elif path == "/api/scan-ports":
                result = scan_ports(
                    str(data.get("target", "")),
                    str(data.get("ports", "common")),
                    float(data.get("timeout", 0.5)),
                    int(data.get("workers", 128)),
                    bool(data.get("banner", False)),
                )
            elif path == "/api/trace":
                result = trace_route(
                    str(data.get("target", "")),
                    int(data.get("max_hops", 30)),
                    float(data.get("timeout", 1.0)),
                )
            else:
                self.send_json(404, {"error": "未知接口"})
                return
            self.send_json(200, result)
        except (ValueError, TypeError) as exc:
            self.send_json(400, {"error": str(exc)})
        except Exception as exc:  # noqa: BLE001 - 保证接口始终返回 JSON
            self.send_json(500, {"error": f"扫描失败：{exc}"})


def create_server(preferred_port: int) -> ThreadingHTTPServer:
    """优先使用指定端口，被占用时自动顺延，方便 exe 直接启动。"""
    for port in range(preferred_port, preferred_port + 21):
        try:
            return ThreadingHTTPServer(("127.0.0.1", port), Handler)
        except OSError:
            continue
    raise SystemExit(f"端口 {preferred_port}-{preferred_port + 20} 均被占用，请关闭占用程序后重试")


def main():
    preferred_port = int(sys.argv[1]) if len(sys.argv) > 1 else int(os.environ.get("PORT", "8765"))
    server = create_server(preferred_port)
    server.daemon_threads = True
    port = server.server_address[1]
    url = f"http://127.0.0.1:{port}"
    print(f"网络诊断工具已启动：{url}")
    print("按 Ctrl+C 停止。请仅扫描你有权测试的网络。")
    # 打包成 exe 后自动打开浏览器，源码运行时保持原有行为
    if getattr(sys, "frozen", False):
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止。")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
