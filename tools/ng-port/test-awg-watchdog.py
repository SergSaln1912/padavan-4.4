#!/usr/bin/env python3
"""
Самопроверка port-awg-watchdog.py на копиях функций из настоящего wgc.sh.

  python3 test-awg-watchdog.py
"""
import os, shutil, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
PATCH = os.path.join(HERE, "port-awg-watchdog.py")

WGC = (
    "#!/bin/sh\n"
    "\n"
    "TIMEOUT_OFFLINE=300\n"
    "IF_NAME=\"wg0\"\n"
    "\n"
    "send_ping()\n"
    "{\n"
    "    timeout 1 ping -I $IF_NAME 255.255.255.255 >/dev/null 2>&1\n"
    "}\n"
    "\n"
    "check_connected()\n"
    "{\n"
    "    is_started || die\n"
    "\n"
    "    local lh now\n"
    "\n"
    "    lh=$(get_latest_handshakes)\n"
    "    now=$(date +%s)\n"
    "\n"
    "    if [ -z \"$lh\" ] || [ \"$lh\" -eq 0 ]; then\n"
    "        return 1\n"
    "    fi\n"
    "\n"
    "    [ \"$((now - lh))\" -gt 15 ] && send_ping\n"
    "    [ \"$((now - lh))\" -gt \"$TIMEOUT_OFFLINE\" ] && return 1\n"
    "\n"
    "    nvram settmp wg_latest_handshakes_t=$lh\n"
    "\n"
    "    return 0\n"
    "}\n"
    "\n"
    "start_wg()\n"
    "{\n"
    "    (\n"
    "        set_state 0\n"
    "        nvram settmp wg_latest_handshakes_t=$(date +%s)\n"
    "        nvram unset wg_need_restart_t\n"
    "        nvram unset wg_log_reduce_t\n"
    "        wg_if_init\n"
    "    ) 200>$LOCK_WATCHDOG\n"
    "}\n"
)


def make_tree(root):
    d = os.path.join(root, "trunk", "user", "wireguard")
    os.makedirs(d)
    p = os.path.join(d, "wgc.sh")
    open(p, "w", encoding="utf-8", newline="").write(WGC)
    return p


def run(root):
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    return subprocess.run([sys.executable, PATCH, root], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", env=env)


def main():
    tmp = os.path.join(HERE, "_selftest_awg")
    shutil.rmtree(tmp, ignore_errors=True)
    fails = []

    try:
        p = make_tree(tmp)

        r = run(tmp)
        if r.returncode != 0 or "НЕ НАЙДЕНО" in r.stdout or "НЕТ ФАЙЛА" in r.stdout:
            fails.append("первый запуск: %s" % ((r.stdout or "") + (r.stderr or "")).strip())

        text = open(p, encoding="utf-8").read()

        if "probe_tunnel()" not in text:
            fails.append("нет функции probe_tunnel")
        if "--interface $IF_NAME" not in text:
            fails.append("curl не привязан к интерфейсу туннеля")
        if "--max-time 6" not in text:
            fails.append("нет таймаута у curl")
        if 'nvram settmp wg_need_restart_t=1' not in text:
            fails.append("не выставляется wg_need_restart_t")
        if 'pgrep' in text:
            fails.append("появился pgrep (его нет в BusyBox 1.38)")
        if 'command -v' in text:
            fails.append("появился command -v (его нет в BusyBox 1.38)")

        # проба стоит внутри check_connected, а не где-то ещё
        cc = text.split("check_connected()", 1)[1].split("\n}\n", 1)[0]
        if "probe_tunnel" not in cc:
            fails.append("проба не попала в check_connected()")
        if '[ "$(get_state)" = "1" ]' not in cc:
            fails.append("проба выполняется и во время установки соединения")
        if "PROBE_TRIES" not in cc:
            fails.append("не используется счётчик попыток")

        # DNS fallback / restore
        for fn in ("dns_fallback()", "dns_restore()", "wan_dns_servers()"):
            if fn not in text:
                fails.append("нет функции %s" % fn)
        if "dns_fallback" not in cc:
            fails.append("при неудачной пробе DNS не переключается на WAN")
        if "dns_restore" not in cc:
            fails.append("при успешной пробе DNS не возвращается в туннель")
        fb = text.split("dns_fallback()\n{", 1)[1].split("\n}\n", 1)[0] if "dns_fallback()\n{" in text else ""
        for needle, why in (
            ("ip route del", "не снимается маршрут DNS в туннель"),
            ("update_resolvconf", "не обновляется resolv.conf"),
            ("killall -HUP dnsmasq", "dnsmasq не перечитывает настройки"),
            ("nvram set vpnc_dns_t=", "не подменяются DNS в nvram"),
            ("nvram settmp wg_dns_fallback_t=1", "не выставляется признак fallback"),
        ):
            if needle not in fb:
                fails.append("dns_fallback: %s" % why)
        rs = text.split("dns_restore()\n{", 1)[1].split("\n}\n", 1)[0] if "dns_restore()\n{" in text else ""
        if "ng_dns_routes" not in rs:
            fails.append("dns_restore: маршруты DNS в туннель не возвращаются")
        if "vpnc_wg_if_dns" not in text and "IF_DNS" not in rs:
            fails.append("dns_restore: не восстанавливаются DNS туннеля")

        # существующая логика рукопожатия не тронута
        if '[ "$((now - lh))" -gt "$TIMEOUT_OFFLINE" ] && return 1' not in text:
            fails.append("потеряна проверка возраста рукопожатия")
        if "nvram settmp wg_latest_handshakes_t=$lh" not in text:
            fails.append("потеряно сохранение времени рукопожатия")

        # сброс счётчиков в start_wg
        if text.count("nvram settmp wg_probe_fails_t=0") < 1:
            fails.append("счётчик не сбрасывается при старте")
        sw = text.split("start_wg()", 1)[1]
        body_sw = sw.split("\n}\n", 1)[0]
        if "wg_probe_fails_t=0" not in body_sw:
            fails.append("сброс счётчика не в start_wg")
        if "wg_dns_fallback_t=" not in body_sw:
            fails.append("признак DNS-fallback не сбрасывается в start_wg")

        # идемпотентность
        before = open(p, encoding="utf-8").read()
        r2 = run(tmp)
        if "сделано" in r2.stdout:
            fails.append("повторный запуск что-то изменил:\n%s" % r2.stdout.strip())
        if open(p, encoding="utf-8").read() != before:
            fails.append("файл изменился при повторном запуске")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    if fails:
        print("FAIL")
        for f in fails:
            print("  -", f)
        return 1

    print("PASS: проба через туннель добавлена в check_connected, счётчик сбрасывается, "
          "старая логика рукопожатия цела, повторный запуск без изменений")
    return 0


if __name__ == "__main__":
    sys.exit(main())
