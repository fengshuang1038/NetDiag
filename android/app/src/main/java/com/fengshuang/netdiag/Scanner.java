package com.fengshuang.netdiag;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.net.InetAddress;
import java.net.InetSocketAddress;
import java.net.Socket;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.Comparator;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.Callable;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.TimeUnit;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** NetDiag 扫描核心（Android 原生实现，返回与桌面版一致的数据结构）。 */
final class Scanner {
    private Scanner() {}

    private static final Pattern RE_TIME = Pattern.compile("time[<=]\\s*([\\d.]+)\\s*ms", Pattern.CASE_INSENSITIVE);
    private static final Pattern RE_TTL = Pattern.compile("\\bttl[=:]\\s*(\\d{1,3})\\b", Pattern.CASE_INSENSITIVE);
    private static final Pattern RE_FROM = Pattern.compile("(?:bytes from|From)\\s+([\\w.:]+)", Pattern.CASE_INSENSITIVE);

    private static final int[] COMMON_PORTS = {
            1, 7, 9, 13, 21, 22, 23, 25, 37, 53, 67, 68, 69, 80, 88, 110, 111, 123, 135, 137,
            138, 139, 143, 161, 389, 427, 443, 445, 465, 514, 515, 523, 548, 587, 631, 636,
            873, 993, 995, 1025, 1026, 1027, 1028, 1029, 1080, 1194, 1433, 1521, 1720, 1723,
            1883, 1900, 2049, 2082, 2083, 2086, 2087, 2095, 2096, 2181, 2375, 2376, 2483, 2484,
            3128, 3268, 3306, 3389, 3690, 4369, 4443, 4444, 4567, 5000, 5001, 5060, 5061, 5432,
            5601, 5631, 5632, 5672, 5900, 5901, 5984, 6000, 6001, 6379, 6443, 6666, 6667, 7001,
            7002, 7070, 8000, 8008, 8009, 8069, 8080, 8081, 8082, 8088, 8090, 8098, 8100, 8118,
            8161, 8181, 8200, 8443, 8530, 8531, 8545, 8554, 8649, 8880, 8888, 9000, 9001, 9042,
            9090, 9092, 9200, 9300, 9418, 9443, 10000, 11211, 15672, 16379, 27017, 27018, 50000
    };

    private static final Map<Integer, String> SERVICES = new HashMap<>();
    static {
        SERVICES.put(21, "FTP");
        SERVICES.put(22, "SSH");
        SERVICES.put(23, "Telnet");
        SERVICES.put(25, "SMTP");
        SERVICES.put(53, "DNS");
        SERVICES.put(80, "HTTP");
        SERVICES.put(110, "POP3");
        SERVICES.put(123, "NTP");
        SERVICES.put(135, "MSRPC");
        SERVICES.put(139, "NetBIOS");
        SERVICES.put(143, "IMAP");
        SERVICES.put(161, "SNMP");
        SERVICES.put(389, "LDAP");
        SERVICES.put(443, "HTTPS");
        SERVICES.put(445, "SMB");
        SERVICES.put(465, "SMTPS");
        SERVICES.put(587, "Submission");
        SERVICES.put(631, "IPP");
        SERVICES.put(636, "LDAPS");
        SERVICES.put(873, "rsync");
        SERVICES.put(993, "IMAPS");
        SERVICES.put(995, "POP3S");
        SERVICES.put(1080, "SOCKS");
        SERVICES.put(1194, "OpenVPN");
        SERVICES.put(1433, "MSSQL");
        SERVICES.put(1521, "Oracle");
        SERVICES.put(1723, "PPTP");
        SERVICES.put(1883, "MQTT");
        SERVICES.put(1900, "UPnP");
        SERVICES.put(2049, "NFS");
        SERVICES.put(2375, "Docker");
        SERVICES.put(3128, "Proxy");
        SERVICES.put(3306, "MySQL");
        SERVICES.put(3389, "RDP");
        SERVICES.put(3690, "Git");
        SERVICES.put(5060, "SIP");
        SERVICES.put(5432, "PostgreSQL");
        SERVICES.put(5601, "Kibana");
        SERVICES.put(5900, "VNC");
        SERVICES.put(5984, "CouchDB");
        SERVICES.put(6379, "Redis");
        SERVICES.put(6443, "Kubernetes");
        SERVICES.put(6667, "IRC");
        SERVICES.put(7001, "WebLogic");
        SERVICES.put(8000, "HTTP-Alt");
        SERVICES.put(8080, "HTTP");
        SERVICES.put(8081, "HTTP-Alt");
        SERVICES.put(8088, "Tomcat");
        SERVICES.put(8443, "HTTPS");
        SERVICES.put(8888, "HTTP");
        SERVICES.put(9000, "HTTP-Alt");
        SERVICES.put(9090, "HTTP-Alt");
        SERVICES.put(9092, "Kafka");
        SERVICES.put(9200, "Elasticsearch");
        SERVICES.put(9418, "Git");
        SERVICES.put(11211, "Memcached");
        SERVICES.put(27017, "MongoDB");
    }

    // ---------------------------------------------------------------- 工具方法

    private static long ipv4ToLong(String ip) {
        String[] p = ip.trim().split("\\.");
        if (p.length != 4) throw new IllegalArgumentException("IPv4 格式错误: " + ip);
        long v = 0;
        for (String s : p) {
            int n = Integer.parseInt(s.trim());
            if (n < 0 || n > 255) throw new IllegalArgumentException("IPv4 格式错误: " + ip);
            v = (v << 8) | n;
        }
        return v;
    }

    private static String longToIpv4(long v) {
        return ((v >> 24) & 255) + "." + ((v >> 16) & 255) + "." + ((v >> 8) & 255) + "." + (v & 255);
    }

    /** 解析目标：支持单 IP/域名、CIDR、起止范围、逗号分隔，最多 4096 个。 */
    static List<String> parseTargets(String text) {
        if (text == null || text.trim().isEmpty()) throw new IllegalArgumentException("目标不能为空");
        List<String> out = new ArrayList<>();
        Set<String> seen = new HashSet<>();
        for (String part : text.trim().split("[,\\s;]+")) {
            if (part.isEmpty()) continue;
            if (part.contains("/")) {
                String[] a = part.split("/", 2);
                int prefix;
                try { prefix = Integer.parseInt(a[1].trim()); }
                catch (Exception e) { throw new IllegalArgumentException("CIDR 格式错误: " + part); }
                long ip = ipv4ToLong(a[0]);
                long mask = prefix == 0 ? 0L : (0xFFFFFFFFL << (32 - prefix)) & 0xFFFFFFFFL;
                long start = ip & mask;
                long size = 1L << (32 - prefix);
                if (size > 4096) throw new IllegalArgumentException("地址段过大（最多 4096 个地址）: " + part);
                for (long i = 0; i < size; i++) addTarget(out, seen, longToIpv4(start + i));
            } else if (part.matches("\\d+\\.\\d+\\.\\d+\\.\\d+-\\d+")) {
                String[] a = part.split("-", 2);
                long start = ipv4ToLong(a[0]);
                int end = Integer.parseInt(a[1].trim());
                int first = (int) (start & 0xFF);
                if (end < first || end > 255) throw new IllegalArgumentException("范围错误: " + part);
                long base = start & 0xFFFFFF00L;
                for (int i = first; i <= end; i++) addTarget(out, seen, longToIpv4(base + i));
            } else if (part.matches("\\d+\\.\\d+\\.\\d+\\.\\d+-\\d+\\.\\d+\\.\\d+\\.\\d+")) {
                String[] a = part.split("-", 2);
                long s = ipv4ToLong(a[0]), e = ipv4ToLong(a[1]);
                if (e < s || e - s > 4095) throw new IllegalArgumentException("范围过大或错误: " + part);
                for (long i = s; i <= e; i++) addTarget(out, seen, longToIpv4(i));
            } else {
                addTarget(out, seen, part);
            }
        }
        if (out.isEmpty()) throw new IllegalArgumentException("未解析出有效目标");
        if (out.size() > 4096) throw new IllegalArgumentException("目标数量超过 4096 个");
        return out;
    }

    private static void addTarget(List<String> out, Set<String> seen, String s) {
        String v = s.trim();
        if (!v.isEmpty() && seen.add(v)) out.add(v);
    }

    /** 执行一次系统 ping，返回 ip/alive/latency_ms/ttl。 */
    static JSONObject pingOnce(String host, double timeoutSec, int packetSize) {
        JSONObject r = new JSONObject();
        try { r.put("ip", host); } catch (Exception ignored) {}
        boolean alive = false;
        Double latency = null;
        Integer ttl = null;
        List<String> cmd = new ArrayList<>();
        cmd.add("/system/bin/ping");
        cmd.add("-c"); cmd.add("1");
        cmd.add("-W"); cmd.add(String.valueOf(Math.max(1, (int) Math.ceil(timeoutSec))));
        cmd.add("-n");
        if (packetSize > 0) { cmd.add("-s"); cmd.add(String.valueOf(Math.min(Math.max(packetSize, 1), 65500))); }
        cmd.add(host);
        try {
            ProcessBuilder pb = new ProcessBuilder(cmd);
            pb.redirectErrorStream(true);
            Process p = pb.start();
            StringBuilder sb = new StringBuilder();
            BufferedReader br = new BufferedReader(new InputStreamReader(p.getInputStream()));
            String line;
            while ((line = br.readLine()) != null) {
                sb.append(line).append('\n');
                if (sb.length() > 65536) break;
            }
            br.close();
            boolean done = p.waitFor((long) (timeoutSec + 3), TimeUnit.SECONDS);
            if (!done) p.destroyForcibly();
            String output = sb.toString();
            alive = p.exitValue() == 0;
            Matcher m = RE_TIME.matcher(output);
            if (m.find()) latency = Double.parseDouble(m.group(1));
            m = RE_TTL.matcher(output);
            if (m.find()) ttl = Integer.parseInt(m.group(1));
        } catch (Exception ignored) {}
        try {
            r.put("alive", alive);
            r.put("latency_ms", latency == null ? JSONObject.NULL : latency);
            r.put("ttl", ttl == null ? JSONObject.NULL : ttl);
        } catch (Exception ignored) {}
        return r;
    }

    private static String resolve(String host) throws Exception {
        if (host == null || host.trim().isEmpty()) throw new IllegalArgumentException("主机不能为空");
        String h = host.trim();
        try {
            // IPv4/IPv6 字面量直接返回
            if (h.matches("[\\d.]+") || h.contains(":")) {
                InetAddress.getByName(h);
                return h;
            }
        } catch (Exception ignored) {}
        InetAddress addr = InetAddress.getByName(h);
        return addr.getHostAddress();
    }

    // ---------------------------------------------------------------- IP 存活扫描

    static JSONObject scanIp(JSONObject payload) throws Exception {
        String target = payload.optString("target", "").trim();
        double timeout = Math.min(Math.max(payload.optDouble("timeout", 1.0), 0.2), 10.0);
        int workers = (int) Math.min(Math.max(payload.optInt("workers", 64), 1), 256);
        boolean fingerprint = payload.optBoolean("fingerprint", true);
        List<String> hosts = parseTargets(target);
        final int total = hosts.size();

        ExecutorService pool = Executors.newFixedThreadPool(Math.min(workers, 128));
        List<Future<JSONObject>> futures = new ArrayList<>();
        for (final String ip : hosts) {
            futures.add(pool.submit(new Callable<JSONObject>() {
                public JSONObject call() { return pingOnce(ip, timeout, 0); }
            }));
        }
        List<JSONObject> results = new ArrayList<>();
        for (Future<JSONObject> f : futures) {
            try { results.add(f.get()); } catch (Exception e) { /* 忽略单个失败 */ }
        }
        pool.shutdownNow();

        Collections.sort(results, new Comparator<JSONObject>() {
            public int compare(JSONObject a, JSONObject b) {
                String x = a.optString("ip"), y = b.optString("ip");
                try { return ipv4ToLong(x) < ipv4ToLong(y) ? -1 : (ipv4ToLong(x) == ipv4ToLong(y) ? 0 : 1); }
                catch (Exception e) { return x.compareTo(y); }
            }
        });

        List<JSONObject> alive = new ArrayList<>();
        for (JSONObject r : results) {
            fillHostDefaults(r);
            if (r.optBoolean("alive")) alive.add(r);
        }

        if (fingerprint && !alive.isEmpty()) {
            ExecutorService fpPool = Executors.newFixedThreadPool(Math.min(Math.max(workers / 8, 4), 16));
            List<Future<?>> fpFutures = new ArrayList<>();
            for (final JSONObject item : alive) {
                fpFutures.add(fpPool.submit(new Runnable() {
                    public void run() { fingerprint(item, timeout); }
                }));
            }
            for (Future<?> f : fpFutures) {
                try { f.get(30, TimeUnit.SECONDS); } catch (Exception ignored) {}
            }
            fpPool.shutdownNow();
        }

        JSONObject out = new JSONObject();
        out.put("target", target);
        out.put("total", total);
        out.put("alive_count", alive.size());
        out.put("hosts", new JSONArray(alive));
        out.put("all_results", new JSONArray(results));
        out.put("fingerprint_enabled", fingerprint);
        return out;
    }

    private static void fillHostDefaults(JSONObject h) {
        try {
            if (!h.has("os")) h.put("os", "未知");
            if (!h.has("os_version")) h.put("os_version", "未知");
            if (!h.has("device_type")) h.put("device_type", "未知设备");
            if (!h.has("confidence")) h.put("confidence", "低");
            if (!h.has("evidence")) h.put("evidence", "");
            if (!h.has("fingerprint_ports")) h.put("fingerprint_ports", new JSONArray());
        } catch (Exception ignored) {}
    }

    /** 依据 TTL 与少量开放端口推断设备类型（轻量实现）。 */
    private static void fingerprint(JSONObject host, double timeout) {
        String ip = host.optString("ip");
        int ttl = host.optInt("ttl", -1);
        List<Integer> open = new ArrayList<>();
        List<String> banners = new ArrayList<>();
        int[] probes = {22, 80, 443, 3306, 3389, 8080, 53, 445};
        ExecutorService pool = Executors.newFixedThreadPool(4);
        List<Future<String>> fs = new ArrayList<>();
        for (final int port : probes) {
            fs.add(pool.submit(new Callable<String>() {
                public String call() {
                    Socket s = new Socket();
                    try {
                        s.connect(new InetSocketAddress(ip, port), 350);
                        s.setSoTimeout(300);
                        try {
                            BufferedReader br = new BufferedReader(new InputStreamReader(s.getInputStream()));
                            String line = br.readLine();
                            if (line != null && !line.trim().isEmpty()) return port + "=" + line.trim().substring(0, Math.min(80, line.trim().length()));
                        } catch (Exception ignored) {}
                        return port + "=";
                    } catch (Exception e) {
                        return null;
                    } finally {
                        try { s.close(); } catch (Exception ignored) {}
                    }
                }
            }));
        }
        for (Future<String> f : fs) {
            try {
                String v = f.get(4, TimeUnit.SECONDS);
                if (v != null) {
                    int p = Integer.parseInt(v.substring(0, v.indexOf('=')));
                    open.add(p);
                    String b = v.substring(v.indexOf('=') + 1);
                    if (!b.isEmpty()) banners.add(b);
                }
            } catch (Exception ignored) {}
        }
        pool.shutdownNow();

        StringBuilder evidence = new StringBuilder();
        String type = "未知设备", os = "未知", ver = "未知", conf = "低";
        if (ttl > 0) evidence.append("TTL=").append(ttl).append("；");
        if (open.contains(3389) || open.contains(139) || open.contains(445)) {
            type = "Windows 主机"; os = "Windows"; conf = "中";
            evidence.append("开放 3389/139/445，典型 Windows 服务；");
        } else if (open.contains(22)) {
            type = "Linux/Unix 主机"; os = "Linux"; conf = "中";
            evidence.append("开放 22(SSH)；");
        } else if (ttl > 0 && ttl <= 64) {
            type = "Linux/嵌入式设备"; os = "Linux"; conf = "低";
        } else if (ttl > 64 && ttl <= 128) {
            type = "Windows 主机"; os = "Windows"; conf = "低";
        }
        String joined = String.join(" ", banners).toLowerCase();
        if (joined.contains("android")) { type = "Android 设备"; os = "Android"; conf = "高"; }
        else if (joined.contains("ubuntu")) { os = "Ubuntu Linux"; conf = "高"; }
        else if (joined.contains("debian")) { os = "Debian Linux"; conf = "高"; }
        else if (joined.contains("windows")) { os = "Windows"; type = "Windows 主机"; conf = "高"; }
        else if (joined.contains("openssh")) { os = "Linux/Unix"; conf = "高"; }
        else if (joined.contains("nginx")) { ver = "nginx"; conf = "中"; }
        else if (joined.contains("apache")) { ver = "Apache"; conf = "中"; }

        try {
            host.put("device_type", type);
            host.put("os", os);
            host.put("os_version", ver);
            host.put("confidence", conf);
            host.put("evidence", evidence.toString().trim());
            host.put("fingerprint_ports", new JSONArray(open));
        } catch (Exception ignored) {}
    }

    // ---------------------------------------------------------------- 端口扫描

    static JSONObject scanPorts(JSONObject payload) throws Exception {
        String target = payload.optString("target", "").trim();
        String portsText = payload.optString("ports", "common").trim();
        double timeout = Math.min(Math.max(payload.optDouble("timeout", 0.3), 0.05), 10.0);
        int workers = (int) Math.min(Math.max(payload.optInt("workers", 1024), 32), 4096);
        boolean grabBanner = payload.optBoolean("banner", false);
        List<String> targets = parseTargets(target);
        int[] ports = parsePorts(portsText);

        JSONObject out = new JSONObject();
        JSONArray hostArr = new JSONArray();
        int totalOpen = 0;
        for (final String t : targets) {
            String ip;
            try { ip = resolve(t); } catch (Exception e) { ip = t; }
            final String finalIp = ip;
            ExecutorService pool = Executors.newFixedThreadPool(Math.min(workers, 512));
            List<Future<JSONObject>> fs = new ArrayList<>();
            for (final int port : ports) {
                fs.add(pool.submit(new Callable<JSONObject>() {
                    public JSONObject call() { return probePort(finalIp, port, timeout, grabBanner); }
                }));
            }
            List<JSONObject> openPorts = new ArrayList<>();
            for (Future<JSONObject> f : fs) {
                try {
                    JSONObject r = f.get();
                    if (r != null) openPorts.add(r);
                } catch (Exception ignored) {}
            }
            pool.shutdownNow();
            Collections.sort(openPorts, new Comparator<JSONObject>() {
                public int compare(JSONObject a, JSONObject b) { return a.optInt("port") - b.optInt("port"); }
            });
            totalOpen += openPorts.size();
            JSONObject h = new JSONObject();
            h.put("target", t);
            h.put("resolved_ip", ip);
            h.put("scanned", ports.length);
            h.put("ports", new JSONArray(openPorts));
            hostArr.put(h);
        }
        out.put("total_hosts", targets.size());
        out.put("scanned_ports", ports.length);
        out.put("total_open", totalOpen);
        out.put("hosts", hostArr);
        return out;
    }

    private static int[] parsePorts(String text) {
        if (text == null || text.trim().isEmpty() || text.equalsIgnoreCase("common")) return COMMON_PORTS;
        Set<Integer> set = new java.util.LinkedHashSet<Integer>();
        for (String part : text.split(",")) {
            part = part.trim();
            if (part.isEmpty()) continue;
            if (part.contains("-")) {
                String[] a = part.split("-", 2);
                int s = Integer.parseInt(a[0].trim()), e = Integer.parseInt(a[1].trim());
                if (s < 1 || e > 65535 || e < s) throw new IllegalArgumentException("端口范围错误: " + part);
                for (int i = s; i <= e; i++) set.add(i);
            } else {
                int p = Integer.parseInt(part);
                if (p < 1 || p > 65535) throw new IllegalArgumentException("端口错误: " + part);
                set.add(p);
            }
        }
        if (set.isEmpty()) throw new IllegalArgumentException("未解析出有效端口");
        int[] arr = new int[set.size()];
        int i = 0;
        for (int p : set) arr[i++] = p;
        return arr;
    }

    private static JSONObject probePort(String ip, int port, double timeout, boolean banner) {
        Socket s = new Socket();
        try {
            s.connect(new InetSocketAddress(ip, port), (int) Math.max(50, timeout * 1000));
            JSONObject r = new JSONObject();
            r.put("port", port);
            r.put("service", SERVICES.containsKey(port) ? SERVICES.get(port) : "未知");
            if (banner) {
                try {
                    s.setSoTimeout((int) Math.max(100, timeout * 1000));
                    BufferedReader br = new BufferedReader(new InputStreamReader(s.getInputStream()));
                    String line = br.readLine();
                    if (line != null) r.put("banner", line.trim().substring(0, Math.min(120, line.trim().length())));
                } catch (Exception ignored) {}
            }
            return r;
        } catch (Exception e) {
            return null;
        } finally {
            try { s.close(); } catch (Exception ignored) {}
        }
    }

    // ---------------------------------------------------------------- 路由追踪

    static JSONObject trace(JSONObject payload) throws Exception {
        String host = payload.optString("target", "").trim();
        int maxHops = (int) Math.min(Math.max(payload.optInt("hops", 30), 1), 64);
        double timeout = Math.min(Math.max(payload.optDouble("timeout", 1.0), 0.2), 10.0);
        if (host.isEmpty()) throw new IllegalArgumentException("目标不能为空");
        String resolved;
        try { resolved = resolve(host); } catch (Exception e) { resolved = host; }

        JSONArray hops = new JSONArray();
        StringBuilder raw = new StringBuilder();
        raw.append("Android ping TTL 递增追踪 -> ").append(host).append(" (").append(resolved).append(")\n\n");
        Set<String> seenIps = new HashSet<>();
        boolean reached = false;

        for (int ttl = 1; ttl <= maxHops; ttl++) {
            List<String> cmd = Arrays.asList("/system/bin/ping", "-c", "1", "-t", String.valueOf(ttl),
                    "-W", String.valueOf(Math.max(1, (int) Math.ceil(timeout))), "-n", resolved);
            String output = runCommand(cmd, (int) Math.ceil(timeout + 3));
            raw.append("[").append(ttl).append("] ").append(output.replace('\n', ' ').trim()).append('\n');
            Matcher m = RE_FROM.matcher(output);
            List<String> ips = new ArrayList<>();
            List<Double> rtts = new ArrayList<>();
            while (m.find()) {
                String ip = m.group(1);
                if (ip.matches("\\d+\\.\\d+\\.\\d+\\.\\d+") && !ips.contains(ip)) ips.add(ip);
            }
            Matcher tm = RE_TIME.matcher(output);
            if (tm.find()) rtts.add(Double.parseDouble(tm.group(1)));
            if (!ips.isEmpty()) {
                String ip = ips.get(0);
                JSONObject hop = new JSONObject();
                hop.put("hop", ttl);
                hop.put("ips", new JSONArray(ips));
                JSONArray rttArr = new JSONArray();
                for (double d : rtts) rttArr.put(d);
                hop.put("rtt_ms", rttArr);
                hop.put("timeout", false);
                hops.put(hop);
                if (ip.equals(resolved)) { reached = true; break; }
                if (!seenIps.add(ip) && hops.length() > 3) { /* 继续，ICMP 环可能重复 */ }
            } else {
                JSONObject hop = new JSONObject();
                hop.put("hop", ttl);
                hop.put("ips", new JSONArray());
                hop.put("rtt_ms", new JSONArray());
                hop.put("timeout", true);
                hops.put(hop);
            }
        }

        JSONObject out = new JSONObject();
        out.put("target", host);
        out.put("resolved_ip", resolved);
        out.put("tool", "ping -t (TTL 递增)");
        out.put("reached", reached);
        out.put("hops", hops);
        out.put("raw", raw.toString().trim());
        return out;
    }

    private static String runCommand(List<String> cmd, int timeoutSec) {
        StringBuilder sb = new StringBuilder();
        try {
            ProcessBuilder pb = new ProcessBuilder(cmd);
            pb.redirectErrorStream(true);
            Process p = pb.start();
            BufferedReader br = new BufferedReader(new InputStreamReader(p.getInputStream()));
            String line;
            while ((line = br.readLine()) != null) {
                sb.append(line).append('\n');
                if (sb.length() > 32768) break;
            }
            br.close();
            if (!p.waitFor(timeoutSec, TimeUnit.SECONDS)) p.destroyForcibly();
        } catch (Exception e) {
            sb.append("命令执行失败: ").append(e.getMessage()).append('\n');
        }
        return sb.toString();
    }

    // ---------------------------------------------------------------- 大包 / 长 Ping

    static JSONObject largePing(JSONObject payload) throws Exception {
        String target = payload.optString("target", "").trim();
        int size = (int) Math.min(Math.max(payload.optInt("size", 1472), 1), 65500);
        int count = (int) Math.min(Math.max(payload.optInt("count", 4), 1), 100);
        double timeout = Math.min(Math.max(payload.optDouble("timeout", 2.0), 0.2), 10.0);
        String ip = resolve(target);
        JSONArray results = new JSONArray();
        int ok = 0;
        double sum = 0;
        for (int i = 0; i < count; i++) {
            JSONObject r = pingOnce(ip, timeout, size);
            results.put(r);
            if (r.optBoolean("alive")) { ok++; sum += r.optDouble("latency_ms", 0); }
        }
        JSONObject out = new JSONObject();
        out.put("target", target);
        out.put("resolved_ip", ip);
        out.put("size", size);
        out.put("count", count);
        out.put("success", ok);
        out.put("loss", String.format("%.1f%%", (count - ok) * 100.0 / count));
        out.put("avg_ms", ok > 0 ? String.format("%.2f", sum / ok) : "—");
        out.put("results", results);
        return out;
    }

    static JSONObject longPing(JSONObject payload) throws Exception {
        String target = payload.optString("target", "").trim();
        int count = (int) Math.min(Math.max(payload.optInt("count", 20), 1), 500);
        double timeout = Math.min(Math.max(payload.optDouble("timeout", 1.0), 0.2), 10.0);
        String ip = resolve(target);
        JSONArray results = new JSONArray();
        int ok = 0;
        double min = Double.MAX_VALUE, max = 0, sum = 0;
        for (int i = 0; i < count; i++) {
            JSONObject r = pingOnce(ip, timeout, 0);
            results.put(r);
            if (r.optBoolean("alive")) {
                ok++;
                double t = r.optDouble("latency_ms", 0);
                sum += t; min = Math.min(min, t); max = Math.max(max, t);
            }
        }
        JSONObject out = new JSONObject();
        out.put("target", target);
        out.put("resolved_ip", ip);
        out.put("count", count);
        out.put("success", ok);
        out.put("loss", String.format("%.1f%%", (count - ok) * 100.0 / count));
        out.put("min_ms", ok > 0 ? String.format("%.2f", min) : "—");
        out.put("max_ms", ok > 0 ? String.format("%.2f", max) : "—");
        out.put("avg_ms", ok > 0 ? String.format("%.2f", sum / ok) : "—");
        out.put("results", results);
        return out;
    }
}
