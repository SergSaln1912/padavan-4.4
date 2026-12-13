#!/usr/bin/env python3
"""
RM2100: исправление пробы в watchdog AWG (правило 44, продолжение правила 40).

  python3 port-probe-fix.py [путь_к_padavan-4.4]

Проблема, найденная по журналу 11.12: проба `curl --interface wg0 https://1.1.1.1/cdn-cgi/trace`
давала ложные отказы при живом туннеле. Следствия в журнале:
  probe failed (1/3) -> tunnel probe failed, DNS switched to WAN -> trying connect -> connected
и так каждые ~20 секунд полтора часа; DNS мигал, клиент переподключался на каждую неудачу,
порог 3/3 никогда не достигался.

Что делает:
  1. probe_tunnel(): две HTTP-пробы 204 (Cloudflare и gstatic), успех при любой.
  2. Порог DNS-переключения — 2 неудачи подряд (было: первая же).
  3. До достижения порога проба НЕ возвращает «не подключено» — переподключения нет.
  4. Гистерезис: после возврата DNS в туннель 300 секунд не переключать снова.

Повторный запуск безопасен.
"""
import os, re, subprocess, sys

MARK = os.path.join("trunk", "user", "wireguard", "wgc.sh")
START = sys.argv[1] if len(sys.argv) > 1 else os.getcwd()

NEW_PROBE = '''PROBE_URLS="http://cp.cloudflare.com/generate_204 http://connectivitycheck.gstatic.com/generate_204"
PROBE_TRIES=3
DNS_FAILS=2
DNS_HOLD=300

# ng-port: awg probe v2
# Две пробы вместо одной: TLS к 1.1.1.1 через WARP может не проходить, хотя туннель живой.
probe_tunnel()
{
    [ -x /usr/bin/curl ] || return 0
    local u
    for u in $PROBE_URLS; do
        timeout 8 /usr/bin/curl -sf --interface $IF_NAME --max-time 5 "$u" >/dev/null 2>&1 && return 0
    done
    return 1
}
'''

NEW_BLOCK = '''    # ng-port: awg probe v2 - в рабочем состоянии проверяем ещё и трафик
    if [ "$(get_state)" = "1" ]; then
        if ! probe_tunnel; then
            local pf
            pf=$(nvram get wg_probe_fails_t)
            [ "$pf" ] || pf=0
            pf=$((pf + 1))
            nvram settmp wg_probe_fails_t=$pf
            log "probe failed ($pf/$PROBE_TRIES)"
            [ "$pf" -ge "$DNS_FAILS" ] && dns_fallback
            if [ "$pf" -ge "$PROBE_TRIES" ]; then
                log "tunnel does not pass traffic while handshake is fresh, restart scheduled"
                nvram settmp wg_need_restart_t=1
                return 1
            fi
            return 0
        fi
        nvram settmp wg_probe_fails_t=0
        dns_restore
    fi
'''

FB_ADD = '''    local now last
    now=$(date +%s)
    last=$(nvram get wg_dns_restored_t)
    [ "$last" ] || last=0
    [ "$((now - last))" -lt "$DNS_HOLD" ] && return

'''
RS_ADD = '    nvram settmp wg_dns_restored_t=$(date +%s)\n'


def find_repo(start):
    cands = []

    def add(p):
        p = os.path.abspath(p)
        if p not in cands:
            cands.append(p)

    def walk_up(p):
        cur = os.path.abspath(p)
        for _ in range(8):
            add(cur)
            parent = os.path.dirname(cur)
            if parent == cur:
                break
            cur = parent

    walk_up(start)
    walk_up(os.path.dirname(os.path.abspath(__file__)))
    for c in cands:
        if os.path.exists(os.path.join(c, MARK)):
            return c
    return None


REPO = find_repo(START)
if not REPO:
    print("дерево padavan-4.4 не найдено (искали %s)." % MARK)
    sys.exit(1)
print("дерево: %s" % REPO)

P = os.path.join(REPO, MARK)
raw = open(P, encoding="utf-8", errors="surrogateescape", newline="").read()
CRLF = "\r\n" in raw
s = raw.replace("\r\n", "\n")
changed = False

# 1. probe_tunnel -> v2
if "awg probe v2" in s and "PROBE_URLS" in s:
    print("уже есть     wgc.sh: проба v2")
else:
    m = re.search(r'PROBE_URL[^\n]*\nPROBE_TRIES=\d+\n.*?\nprobe_tunnel\(\)\n\{\n.*?\n\}\n', s, re.S)
    if m:
        s = s[:m.start()] + NEW_PROBE + s[m.end():]
        changed = True
        print("сделано      wgc.sh: проба v2 (две 204-пробы, порог DNS 2, гистерезис 300 с)")
    else:
        print("НЕ НАЙДЕНО   wgc.sh: блок PROBE_URL/probe_tunnel()")

# 2. блок в check_connected
if "awg probe v2 - в рабочем состоянии" in s:
    print("уже есть     wgc.sh: блок пробы в check_connected")
else:
    m = re.search(r'[ \t]*# ng-port: awg probe - в рабочем состоянии.*?\n[ \t]*fi\n', s, re.S)
    if m:
        s = s[:m.start()] + NEW_BLOCK + s[m.end():]
        changed = True
        print("сделано      wgc.sh: без переподключения до порога, DNS на 2-й неудаче")
    else:
        print("НЕ НАЙДЕНО   wgc.sh: блок пробы в check_connected")

# 3. гистерезис в dns_fallback
if "wg_dns_restored_t" in s and "DNS_HOLD" in s:
    print("уже есть     wgc.sh: гистерезис DNS")
else:
    m = re.search(r'(dns_fallback\(\)\n\{)\n(.*?)(\n[ \t]*d=\$\(wan_dns_servers\))', s, re.S)
    if m:
        s = s[:m.end(1)] + "\n" + FB_ADD + s[m.end(1) + 1:]
        changed = True
        print("сделано      wgc.sh: dns_fallback с гистерезисом")
    else:
        print("НЕ НАЙДЕНО   wgc.sh: тело dns_fallback")

# 4. отметка времени в dns_restore
if "nvram settmp wg_dns_restored_t=$(date +%s)" in s:
    print("уже есть     wgc.sh: отметка восстановления DNS")
else:
    m = re.search(r'(dns_restore\(\)\n\{\n)', s)
    if m:
        s = s[:m.end(1)] + RS_ADD + s[m.end(1):]
        changed = True
        print("сделано      wgc.sh: dns_restore помечает время возврата")
    else:
        print("НЕ НАЙДЕНО   wgc.sh: функция dns_restore")

if changed:
    open(P, "w", encoding="utf-8", errors="surrogateescape", newline="").write(
        s.replace("\n", "\r\n") if CRLF else s)

print("""
Дальше:

  bash -n trunk/user/wireguard/wgc.sh && echo "bash ок"
  scp -O trunk/user/wireguard/wgc.sh admin@192.168.1.1:/tmp/wgc-new.sh
  ssh admin@192.168.1.1 'sh -n /tmp/wgc-new.sh && echo "busybox ash: ok"'
""")
