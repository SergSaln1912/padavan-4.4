#!/usr/bin/env python3
"""RM2100: устойчивость ZeroTier (сети, правила, WAN-up).

  python3 port-zerotier-fix.py [путь_к_padavan-4.4]

1. zerotier.sh: при старте в networks.d остаются только сети из zerotier_id
   (старые .conf удаляются); поддерживаются несколько ID через пробел/запятую.
2. rules()/del_rules(): правила применяются для каждого zt-интерфейса отдельно.
   Проверка route исправлена (одиночные пробелы в выводе ip route), поэтому NAT
   больше не пропускается из-за ложного «no route».
3. WAN up вызывает zerotier.sh refresh: если демон уже работает, правила просто
   переприменяются без остановки/запуска ZeroTier.
"""
import io, os, re, sys

REL_ZERO = os.path.join("trunk", "user", "zerotier", "zerotier.sh")
REL_WAN = os.path.join("trunk", "user", "rc", "net_wan.c")
MARK = "# ng-port: zerotier fix"

OLD_ADD_JOIN = """add_join() {
\t\ttouch $config_path/networks.d/$1.conf
}
"""

NEW_ADD_JOIN = """add_join() {
\t# ng-port: zerotier fix - keep only networks listed in zerotier_id
\tids="$*"
\t[ -n "$ids" ] || ids="$(nvram get zerotier_id)"
\tids=$(echo "$ids" | tr -s ' ,' ' ')

\tfor f in "$config_path"/networks.d/*.conf; do
\t\t[ -e "$f" ] || continue
\t\tid="${f##*/}"
\t\tid="${id%.conf}"
\t\tcase " $ids " in
\t\t\t*" $id "*) ;;
\t\t\t*) rm -f "$f" ;;
\t\tesac
\tdone

\tfor id in $ids; do
\t\t[ -n "$id" ] && touch "$config_path/networks.d/$id.conf"
\tdone
}
"""

NEW_RULES = """rules() {
\t# ng-port: zerotier fix - rules for every zt interface
\t[ -n "$(nvram get zerotier_id)" ] || return 0

\tzt_wait=0
\twhile [ -z "$(ifconfig | awk '$1 ~ /^zt/ {print $1}')" ]; do
\t\tzt_wait=$((zt_wait + 1))
\t\t[ "$zt_wait" -ge 20 ] && { logger -t "zerotier" "zt interface not found, skip rules"; return 0; }
\t\tsleep 1
\tdone

\tnat_enable=$(nvram get zerotier_nat)
\tfor zt0 in $(ifconfig | awk '$1 ~ /^zt/ {print $1}'); do
\t\tlogger -t "zerotier" "zt interface $zt0 is started!"
\t\tdel_rules_if "$zt0"
\t\tiptables -A INPUT -i "$zt0" -j ACCEPT
\t\tiptables -A FORWARD -i "$zt0" -o "$zt0" -j ACCEPT
\t\tiptables -A FORWARD -i "$zt0" -j ACCEPT
\t\tif [ "$nat_enable" = "1" ]; then
\t\t\tiptables -t nat -A POSTROUTING -o "$zt0" -j MASQUERADE
\t\t\trt_wait=0
\t\t\tip_segment=""
\t\t\twhile [ -z "$ip_segment" ]; do
\t\t\t\tip_segment=$(ip route | awk -v d="$zt0" '$2=="dev" && $3==d && $4=="proto" && $5=="kernel" {print $1; exit}')
\t\t\t\t[ -n "$ip_segment" ] && break
\t\t\t\trt_wait=$((rt_wait + 1))
\t\t\t\t[ "$rt_wait" -ge 15 ] && break
\t\t\t\tsleep 1
\t\t\tdone
\t\t\tif [ -n "$ip_segment" ]; then
\t\t\t\tiptables -t nat -A POSTROUTING -s "$ip_segment" -j MASQUERADE
\t\t\t\tzero_route "add"
\t\t\telse
\t\t\t\tlogger -t "zerotier" "no route on $zt0, skip NAT rules"
\t\t\tfi
\t\tfi
\tdone
}
"""

NEW_DEL_RULES = """del_rules_if() {
\t# ng-port: zerotier fix - remove rules for one zt interface
\tiface="$1"
\t[ -n "$iface" ] || return 0
\tip_segment=$(ip route | awk -v d="$iface" '$2=="dev" && $3==d && $4=="proto" && $5=="kernel" {print $1; exit}')
\tiptables -D INPUT -i "$iface" -j ACCEPT 2>/dev/null
\tiptables -D FORWARD -i "$iface" -o "$iface" -j ACCEPT 2>/dev/null
\tiptables -D FORWARD -i "$iface" -j ACCEPT 2>/dev/null
\tiptables -t nat -D POSTROUTING -o "$iface" -j MASQUERADE 2>/dev/null
\t[ -n "$ip_segment" ] && iptables -t nat -D POSTROUTING -s "$ip_segment" -j MASQUERADE 2>/dev/null
\treturn 0
}

del_rules() {
\t# ng-port: zerotier fix - all zt interfaces
\tfor iface in $(ifconfig | awk '$1 ~ /^zt/ {print $1}'); do
\t\tdel_rules_if "$iface"
\tdone
}
"""

NEW_STOP = """stop_zero() {
\tdel_rules
\tfor zt0 in $(ifconfig | awk '$1 ~ /^zt/ {print $1}'); do
\t\tzero_route "del"
\tdone
\tkill_z
\t# keep identity and networks: otherwise the node gets a new ID
}
"""

REFRESH_CASE = """refresh)
\tif [ "$(nvram get zerotier_enable)" = "1" ]; then
\t\tif [ -n "$(pidof zerotier-one)" ]; then
\t\t\trules
\t\telse
\t\t\tstart_zero
\t\tfi
\tfi
\t;;
"""

OLD_STOP = """stop_zero() {
\tdel_rules
\tzero_route "del"
\tkill_z
\t# keep identity and networks: otherwise the node gets a new ID
}
"""


def read(p):
    return io.open(p, encoding="utf-8", errors="surrogateescape", newline="").read()


def write(p, s):
    io.open(p, "w", encoding="utf-8", errors="surrogateescape", newline="").write(s)


def find_repo(start):
    cands = []
    for root in (os.path.abspath(start), os.path.dirname(os.path.abspath(__file__))):
        cur = root
        for _ in range(8):
            if cur not in cands:
                cands.append(cur)
            p = os.path.dirname(cur)
            if p == cur:
                break
            cur = p
    for c in cands:
        if os.path.exists(os.path.join(c, REL_ZERO)):
            return c
    return None


repo = find_repo(sys.argv[1] if len(sys.argv) > 1 else os.getcwd())
if not repo:
    print("не найден %s" % REL_ZERO)
    sys.exit(1)
print("дерево: %s" % repo)

p = os.path.join(repo, REL_ZERO)
s = read(p)
changed = False

if MARK in s:
    print("уже есть     zerotier.sh: %s" % MARK)
else:
    if OLD_ADD_JOIN in s:
        s = s.replace(OLD_ADD_JOIN, NEW_ADD_JOIN, 1)
        print("сделано      zerotier.sh: add_join чистит старые networks.d")
    else:
        print("НЕ НАЙДЕНО   zerotier.sh: add_join")

    s2 = re.sub(r"(?ms)^rules\(\) \{.*?^\}\n", NEW_RULES, s, count=1)
    if s2 != s:
        s = s2
        print("сделано      zerotier.sh: rules() для каждого zt-интерфейса")
    else:
        print("НЕ НАЙДЕНО   zerotier.sh: rules()")

    s2 = re.sub(r"(?ms)^del_rules\(\) \{.*?^\}\n", NEW_DEL_RULES, s, count=1)
    if s2 != s:
        s = s2
        print("сделано      zerotier.sh: del_rules() для каждого zt-интерфейса")
    else:
        print("НЕ НАЙДЕНО   zerotier.sh: del_rules()")

    if OLD_STOP in s:
        s = s.replace(OLD_STOP, NEW_STOP, 1)
        print("сделано      zerotier.sh: zero_route del для всех интерфейсов")
    else:
        print("НЕ НАЙДЕНО   zerotier.sh: stop_zero()")

    if "\nrefresh)\n" not in s:
        old = "\napply)\n"
        if old in s:
            s = s.replace(old, "\n" + REFRESH_CASE + "apply)\n", 1)
            print("сделано      zerotier.sh: action refresh")
        else:
            print("НЕ НАЙДЕНО   zerotier.sh: case apply")
    else:
        print("уже есть     zerotier.sh: action refresh")

    s = s.replace('echo "usage: $0 start|stop|apply"',
                  'echo "usage: $0 start|stop|refresh|apply"', 1)

    changed = True

if changed:
    write(p, s)

# ---- net_wan.c: WAN up не перезапускает ZeroTier ---------------------------
p = os.path.join(repo, REL_WAN)
s = read(p)
old = 'if (nvram_match("zerotier_enable", "1"))\n\t\t{doSystem("/usr/bin/zerotier.sh start");}'
new = 'if (nvram_match("zerotier_enable", "1"))\n\t\t{doSystem("/usr/bin/zerotier.sh refresh");}'
if 'zerotier.sh refresh' in s:
    print("уже есть     net_wan.c: refresh при WAN up")
elif old in s:
    s = s.replace(old, new, 1)
    write(p, s)
    print("сделано      net_wan.c: refresh при WAN up")
else:
    print("НЕ НАЙДЕНО   net_wan.c: вызов zerotier.sh start")

print("""
Дальше: unset STAGEDIR && make RM2100
На роутере: проверить networks.d, iptables -vnL | grep zt, журнал zerotier.
""")
