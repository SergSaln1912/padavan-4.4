#!/usr/bin/env python3
"""
RM2100: восстановление функций start_wg() и watchdog() в wgc.sh (ремонт правила 40).

  python3 fix-wgc.py [путь_к_padavan-4.4]

Когда нужно: после неудачного применения правил 40/41 в trunk/user/wireguard/wgc.sh
остался слипшийся участок — заголовок start_wg() с телом, обрезанным на
«check_host_available || exit 1», к которому приклеен хвост watchdog() (строки
«start_wg», «exit», «fi», «is_started || return»). dash на этом падает:
  wgc.sh: 485: Syntax error: word unexpected (expecting "}")

Скрипт заменяет ВЕСЬ участок от start_wg() до reload_wg() каноническим текстом
обеих функций (с метками правил 40/41) и ничего больше не трогает.

Повторный запуск безопасен.
"""
import os, subprocess, sys

MARK = os.path.join("trunk", "user", "wireguard", "wgc.sh")
START = sys.argv[1] if len(sys.argv) > 1 else os.getcwd()

CANON = '''start_wg()
{
    is_started && die "already started"

    (
        flock -n 200 || exit 1

        set_state 0
        check_host_available || exit 1

        nvram settmp wg_latest_handshakes_t=$(date +%s)
        nvram unset wg_need_restart_t
        nvram unset wg_log_reduce_t
        nvram settmp wg_probe_fails_t=0\t# ng-port: awg probe
        nvram settmp wg_dns_fallback_t=\t# ng-port: awg probe

        ipset_create
        wg_if_init
        connect_wg
        add_route
        wg_setdns
        ng_dns_routes
        start_fw

        call_post_script start

    ) 200>$LOCK_WATCHDOG
}

watchdog()
{
    (
        flock -n 200 || exit 1

        if [ -n "$(nvram get wg_need_restart_t)" ]; then
            stop_wg
            start_wg
            exit
        fi

        is_started || return

        ng_dns_routes
        connect_wg reconnect
        call_post_script watchdog

    ) 200>$LOCK_WATCHDOG
}

'''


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

i_start = s.find("start_wg()\n{")
i_reload = s.find("\nreload_wg()")
if i_start < 0 or i_reload < 0 or i_reload < i_start:
    print("НЕ НАЙДЕНЫ границы участка: start_wg()=%d, reload_wg()=%d" % (i_start, i_reload))
    sys.exit(1)

old = s[i_start:i_reload + 1]
# признаки уже целого участка
ok = ("nvram settmp wg_probe_fails_t=0" in old
      and "connect_wg reconnect" in old
      and old.count("watchdog()") == 1
      and "start_fw\n" in old)

if ok:
    print("уже есть     wgc.sh: start_wg() и watchdog() в порядке")
else:
    s = s[:i_start] + CANON + s[i_reload + 1:]
    open(P, "w", encoding="utf-8", errors="surrogateescape", newline="").write(
        s.replace("\n", "\r\n") if CRLF else s)
    print("сделано      wgc.sh: участок start_wg()/watchdog() восстановлен (%d -> %d строк)"
          % (old.count("\n"), CANON.count("\n")))

# проверка остальных правок
need = {
    "probe_tunnel()": "правило 40 (проба туннеля)",
    "dns_fallback()": "правило 40 (DNS fallback)",
    "ng-port: fw-guard": "правило 41 (надёжные правила)",
}
missing = [d for k, d in need.items() if k not in s]
if missing:
    print("ВНИМАНИЕ: не хватает: %s — запустите port-awg-watchdog.py и port-fw-guard.py"
          % ", ".join(missing))
else:
    print("все правки на месте: проба, DNS fallback, fw-guard")

print("""
Дальше:

  sh -n trunk/user/wireguard/wgc.sh && echo "синтаксис ок"
  bash -n trunk/user/wireguard/wgc.sh && echo "bash ок"

Если sh ругается — пришлите `sed -n '<строка-10>,<строка+10>p'`.
""")
