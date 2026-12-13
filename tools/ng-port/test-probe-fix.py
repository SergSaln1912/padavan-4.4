#!/usr/bin/env python3
"""Самопроверка port-probe-fix.py на копии блока правила 40."""
import os, shutil, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
PATCH = os.path.join(HERE, "port-probe-fix.py")

WGC = '''#!/bin/sh

LOCK_WATCHDOG="/var/lock/wgc_watchdog.lock"
IF_NAME="wg0"

log()
{
    echo "$@"
}

send_ping()
{
    timeout 1 ping -I $IF_NAME 255.255.255.255 >/dev/null 2>&1
}

PROBE_URL="https://1.1.1.1/cdn-cgi/trace"
PROBE_TRIES=3

# ng-port: awg probe
probe_tunnel()
{
    [ -x /usr/bin/curl ] || return 0
    timeout 8 /usr/bin/curl -sf --interface $IF_NAME --max-time 6 "$PROBE_URL" >/dev/null 2>&1
}

wan_dns_servers()
{
    local d
    d=$(nvram get wan_dns)
    echo $d
}

dns_fallback()
{
    [ -n "$(nvram get wg_dns_fallback_t)" ] && return
    [ "$IF_DNS" ] || return

    local d s
    d=$(wan_dns_servers)
    nvram set vpnc_dns_t="$d"
    update_resolvconf
    nvram settmp wg_dns_fallback_t=1
    killall -HUP dnsmasq 2>/dev/null
    log "tunnel probe failed, DNS switched to WAN: $d"
}

dns_restore()
{
    [ -n "$(nvram get wg_dns_fallback_t)" ] || return

    nvram settmp wg_dns_fallback_t=
    nvram set vpnc_dns_t="$IF_DNS"
    update_resolvconf
    ng_dns_routes
    killall -HUP dnsmasq 2>/dev/null
    log "tunnel is back, DNS restored via tunnel: $IF_DNS"
}

check_connected()
{
    is_started || die

    local lh now

    lh=$(get_latest_handshakes)
    now=$(date +%s)

    if [ -z "$lh" ] || [ "$lh" -eq 0 ]; then
        return 1
    fi

    [ "$((now - lh))" -gt 15 ] && send_ping
    [ "$((now - lh))" -gt "$TIMEOUT_OFFLINE" ] && return 1

    nvram settmp wg_latest_handshakes_t=$lh

    # ng-port: awg probe - в рабочем состоянии проверяем ещё и трафик
    if [ "$(get_state)" = "1" ]; then
        if ! probe_tunnel; then
            local pf
            pf=$(nvram get wg_probe_fails_t)
            [ "$pf" ] || pf=0
            pf=$((pf + 1))
            nvram settmp wg_probe_fails_t=$pf
            log "probe failed ($pf/$PROBE_TRIES)"
            dns_fallback
            if [ "$pf" -ge "$PROBE_TRIES" ]; then
                log "tunnel does not pass traffic while handshake is fresh, restart scheduled"
                nvram settmp wg_need_restart_t=1
            fi
            return 1
        fi
        nvram settmp wg_probe_fails_t=0
        dns_restore
    fi

    return 0
}
'''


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
    tmp = os.path.join(HERE, "_selftest_probe")
    shutil.rmtree(tmp, ignore_errors=True)
    fails = []
    try:
        p = make_tree(tmp)
        r = run(tmp)
        if r.returncode != 0 or "НЕ НАЙДЕНО" in r.stdout:
            fails.append("патч не применился: %s" % ((r.stdout or "") + (r.stderr or "")).strip())

        t = open(p, encoding="utf-8").read()
        for needle, why in (
            ("PROBE_URLS", "нет списка проб"),
            ("cp.cloudflare.com/generate_204", "нет пробы Cloudflare"),
            ("connectivitycheck.gstatic.com/generate_204", "нет пробы gstatic"),
            ("DNS_FAILS=2", "нет порога DNS"),
            ("DNS_HOLD=300", "нет гистерезиса"),
            ("wg_dns_restored_t", "нет отметки восстановления"),
            ("| return 0", "нет мягкого выхода до порога"),
        ):
            if needle not in t:
                fails.append("отсутствует: %s" % why)

        body = t.split("check_connected()", 1)[1].split("\n}\n", 1)[0]
        if "return 1" not in body.split("probe failed")[1].split("return 0")[0]:
            fails.append("при достижении порога не возвращается «не подключено»")
        if t.count("probe_tunnel()") != 1:
            fails.append("probe_tunnel встречается %d раз" % t.count("probe_tunnel()"))

        before = open(p, encoding="utf-8").read()
        r2 = run(tmp)
        if "сделано" in r2.stdout or open(p, encoding="utf-8").read() != before:
            fails.append("повторный запуск что-то изменил")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    if fails:
        print("FAIL")
        for f in fails:
            print("  -", f)
        return 1
    print("PASS: две 204-пробы, DNS на 2-й неудаче, до порога соединение считается живым, "
          "гистерезис 300 с, повторный запуск без изменений")
    return 0


if __name__ == "__main__":
    sys.exit(main())
