#!/usr/bin/env python3
"""
RM2100: watchdog AmneziaWG проверяет трафик и возвращает DNS на WAN (правило 40).

  python3 port-awg-watchdog.py [путь_к_padavan-4.4]

Проблема 1: в trunk/user/wireguard/wgc.sh функция check_connected() считает
туннель живым, если рукопожатие свежее (моложе TIMEOUT_OFFLINE = 300 с).
Бывает иначе: рукопожатие обновляется, а ответный трафик не приходит
(в диагностике: FORWARD -i wg0 = 0 пакетов при растущем MASQUERADE на wg0).
Тогда watchdog ничего не делает, и туннель мёртв до перезагрузки.

Проблема 2: DNS-серверы туннеля (vpnc_wg_if_dns) маршрутизируются в wg0
(функция ng_dns_routes). Пока туннель мёртв, умирает и DNS — «не работает всё»,
хотя провайдер доступен.

Что делает скрипт (только в wgc.sh):
  1. probe_tunnel(): HTTP-запрос строго через интерфейс туннеля
     (curl --interface wg0; без привязки в режиме по списку запрос ушёл бы мимо).
  2. check_connected(): в рабочем состоянии (state=1) проверяет трафик.
     Неудача -> DNS переключается на серверы провайдера (dns_fallback) и
     считается; три неудачи подряд -> wg_need_restart_t=1, watchdog
     перезапустит клиента. Успех -> DNS возвращается в туннель (dns_restore).
  3. start_wg(): сбрасывает счётчик неудач и признак DNS-fallback.

Повторный запуск безопасен.
"""
import os, re, subprocess, sys

MARK = os.path.join("trunk", "user", "wireguard", "wgc.sh")
START = sys.argv[1] if len(sys.argv) > 1 else os.getcwd()

PROBE_BLOCK = '''
PROBE_URL="https://1.1.1.1/cdn-cgi/trace"
PROBE_TRIES=3

# ng-port: awg probe
# Проверка реального трафика через туннель. Рукопожатие может быть свежим,
# а данные не ходить, поэтому проверяем HTTP-запрос через wg0.
probe_tunnel()
{
    [ -x /usr/bin/curl ] || return 0
    timeout 8 /usr/bin/curl -sf --interface $IF_NAME --max-time 6 "$PROBE_URL" >/dev/null 2>&1
}

# ng-port: awg probe
# DNS провайдера: пока туннель мёртв, держим имена на WAN, иначе «не работает всё».
wan_dns_servers()
{
    local d
    d=$(nvram get wan_dns)
    [ "$d" ] || d=$(nvram get wan0_dns)
    [ "$d" ] || d="8.8.8.8 1.1.1.1"
    echo $d | tr -s ' ,' ' '
}

dns_fallback()
{
    [ -n "$(nvram get wg_dns_fallback_t)" ] && return
    [ "$IF_DNS" ] || return

    local d s
    d=$(wan_dns_servers)

    for s in $(echo "$IF_DNS" | tr -s ' ,' ' '); do
        ip route del $s/32 dev $IF_NAME 2>/dev/null
        ip -6 route del $s/128 dev $IF_NAME 2>/dev/null
    done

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
'''

OLD_TAIL = '''    nvram settmp wg_latest_handshakes_t=$lh

    return 0
}'''

NEW_TAIL = '''    nvram settmp wg_latest_handshakes_t=$lh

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
}'''

RESET_1 = "nvram settmp wg_probe_fails_t=0\t# ng-port: awg probe"
RESET_2 = "nvram settmp wg_dns_fallback_t=\t# ng-port: awg probe"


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

    print("дерево padavan-4.4 не найдено (искали %s)." % MARK)
    print("Укажите путь явно: python3 %s ~/prometeus/update/padavan-4.4" % os.path.basename(__file__))
    sys.exit(1)


REPO = find_repo(START)
print("дерево: %s" % REPO)

P = os.path.join(REPO, MARK)
raw = open(P, encoding="utf-8", errors="surrogateescape", newline="").read()
CRLF = "\r\n" in raw
s = raw.replace("\r\n", "\n")
changed = False

# 1. probe_tunnel + DNS-fallback после send_ping()
if "probe_tunnel()" in s and "dns_fallback()" in s:
    print("уже есть     wgc.sh: probe_tunnel() и dns_fallback()")
elif "probe_tunnel()" in s and "dns_fallback()" not in s:
    m = re.search(r'(probe_tunnel\(\)\n\{\n.*?\n\}\n)', s, re.S)
    if m:
        dns_part = PROBE_BLOCK.split("# ng-port: awg probe")[2]
        s = s[:m.end(1)] + "# ng-port: awg probe" + dns_part + s[m.end(1):]
        changed = True
        print("сделано      wgc.sh: добавлены dns_fallback() и dns_restore()")
    else:
        print("НЕ НАЙДЕНО   wgc.sh: функция probe_tunnel()")
else:
    m = re.search(r'(send_ping\(\)\n\{\n.*?\n\}\n)', s, re.S)
    if m:
        s = s[:m.end(1)] + PROBE_BLOCK + s[m.end(1):]
        changed = True
        print("сделано      wgc.sh: добавлены probe_tunnel(), dns_fallback(), dns_restore()")
    else:
        print("НЕ НАЙДЕНО   wgc.sh: функция send_ping()")

# 2. проба и DNS-fallback в check_connected()
if "probe failed" in s and "\n            dns_fallback\n" in s:
    print("уже есть     wgc.sh: проба в check_connected()")
elif OLD_TAIL in s:
    s = s.replace(OLD_TAIL, NEW_TAIL, 1)
    changed = True
    print("сделано      wgc.sh: check_connected() проверяет трафик и переключает DNS")
else:
    print("НЕ НАЙДЕНО   wgc.sh: хвост check_connected() (сверьте версию файла)")

# 3. сброс счётчиков при старте
if RESET_2 in s:
    print("уже есть     wgc.sh: сброс счётчиков при старте")
else:
    m = re.search(r'([ \t]*)nvram unset wg_log_reduce_t\n', s)
    if m:
        ind = m.group(1)
        lines = "%s%s\n%s%s\n" % (ind, RESET_1, ind, RESET_2)
        s = s[:m.end()] + lines + s[m.end():]
        changed = True
        print("сделано      wgc.sh: счётчики сбрасываются в start_wg")
    else:
        print("НЕ НАЙДЕНО   wgc.sh: строка nvram unset wg_log_reduce_t")

if changed:
    open(P, "w", encoding="utf-8", errors="surrogateescape", newline="").write(
        s.replace("\n", "\r\n") if CRLF else s)

if os.path.isdir(os.path.join(REPO, ".git")):
    try:
        st = subprocess.run(["git", "-C", REPO, "status", "--porcelain", "--", MARK],
                            capture_output=True, text=True, timeout=20).stdout
        head = subprocess.run(["git", "-C", REPO, "rev-parse", "--short=7", "HEAD"],
                              capture_output=True, text=True, timeout=20).stdout.strip()
        if st.strip():
            print("ВНИМАНИЕ: правка не закоммичена, версия образа возьмётся из git HEAD%s." % ((" (%s)" % head) if head else ""))
            print("           Перед сборкой: git add %s && git commit -m \"...\"" % MARK)
        else:
            print("git: правка закоммичена%s" % ((" (HEAD %s)" % head) if head else ""))
    except Exception:
        pass

print("""
Как это работает после прошивки:

  rc периодически зовёт `wgc.sh watchdog`. check_connected() проверяет
  рукопожатие И HTTP-запрос через wg0. При неудаче DNS переключается на
  серверы провайдера (nvram wan_dns / wan0_dns), маршруты DNS в туннель
  снимаются. Три неудачи подряд -> wg_need_restart_t=1 -> stop_wg + start_wg,
  после чего DNS возвращается в туннель.

Проверка на роутере:

  logread -t wireguard | tail -20     # "probe failed", "DNS switched to WAN", "restored"
  nvram get wg_dns_fallback_t         # 1, пока DNS на WAN
  nvram get vpnc_dns_t                # какие DNS подставлены сейчас
  cat /etc/resolv.conf

Вернуть DNS в туннель вручную:

  nvram set vpnc_dns_t="$(nvram get vpnc_wg_if_dns)"
  update_resolvconf && killall -HUP dnsmasq
""")
