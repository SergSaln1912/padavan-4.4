#!/usr/bin/env python3
"""RM2100: ротация ТОЛЬКО портов эндпоинта AmneziaWG (правило 43).

  python3 port-wg-rotate.py [путь_к_padavan-4.4]

Адрес Cloudflare не меняется, перебираются порты из /etc/storage/wg_ports.list
(по одному числу в строке, '#' — комментарий). Часто провайдер режет конкретный
UDP-порт, а не адрес — смена порта оживляет рукопожатие.

При unable connect берётся следующий порт по кругу (позиция — wg_ep_idx_t),
обновляется nvram vpnc_wg_peer_port, конфиг применяется заново. Не чаще раза
в 300 секунд (wg_ep_rotated_t). Если файла нет — поведение прежнее.

Идемпотентно.
"""
import io, os, sys

REL = os.path.join("trunk", "user", "wireguard", "wgc.sh")
TAG = "# ng-port: rotate endpoint (ports only)"
FUNC = '''
# ng-port: rotate endpoint (ports only)
PORT_LIST="/etc/storage/wg_ports.list"
PORT_HOLD=300

rotate_endpoint()
{
    [ -s "$PORT_LIST" ] || return 1

    local now last total idx line
    now=$(date +%s)
    last=$(nvram get wg_ep_rotated_t)
    [ "$last" ] || last=0
    [ "$((now - last))" -lt "$PORT_HOLD" ] && return 1

    total=$(grep -cve '^[[:space:]]*\\(#\\|$\\)' "$PORT_LIST")
    [ "$total" -gt 0 ] || return 1

    idx=$(nvram get wg_ep_idx_t)
    [ "$idx" ] || idx=0
    idx=$(( (idx + 1) % total ))
    line=$(grep -ve '^[[:space:]]*\\(#\\|$\\)' "$PORT_LIST" | sed -n "$((idx + 1))p")
    [ -n "$line" ] || return 1

    case "$line" in
        ''|*[!0-9]*) return 1 ;;
    esac
    [ "$line" -ge 1 ] && [ "$line" -le 65535 ] || return 1
    [ "$line" = "$PEER_PORT" ] && return 1

    PEER_PORT="$line"
    nvram set vpnc_wg_peer_port="$PEER_PORT"
    nvram commit
    nvram settmp wg_ep_idx_t=$idx
    nvram settmp wg_ep_rotated_t=$now

    log "endpoint port rotated to $PEER_PORT (address $PEER_ENDPOINT unchanged)"
    return 0
}
'''

OLD = '''            log_unable_connect
            return 1'''
NEW = '''            log_unable_connect
            if rotate_endpoint; then
                setconf_wg $1
                if check_connection_status; then
                    log_success_connect
                    return 0
                fi
            fi
            return 1'''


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
        if os.path.exists(os.path.join(c, REL)):
            return c
    return None


repo = find_repo(sys.argv[1] if len(sys.argv) > 1 else os.getcwd())
if not repo:
    print("не найден %s" % REL)
    sys.exit(1)
print("дерево: %s" % repo)

p = os.path.join(repo, REL)
s = io.open(p, encoding="utf-8", errors="surrogateescape", newline="").read()
changed = 0

old_start = s.find("# ng-port: rotate endpoint\n")
if old_start >= 0:
    old_end = s.find("\nconnect_wg()\n{", old_start)
    if old_end > old_start:
        s = s[:old_start] + FUNC.lstrip("\n") + "\n" + s[old_end + 1:]
        changed = 1
        print("сделано      wgc.sh: функция заменена на перебор портов")

if TAG in s:
    print("уже есть     wgc.sh: rotate_endpoint (ports)")
else:
    i = s.find("\nconnect_wg()\n{")
    if i < 0:
        print("НЕ НАЙДЕНО   connect_wg()")
        sys.exit(1)
    s = s[:i] + FUNC + s[i:]
    changed += 1
    print("сделано      wgc.sh: добавлена rotate_endpoint() (только порты)")

if "if rotate_endpoint; then" in s:
    print("уже есть     wgc.sh: вызов ротации")
elif OLD in s:
    s = s.replace(OLD, NEW, 1)
    changed += 1
    print("сделано      wgc.sh: ротация вызывается при unable connect")
else:
    print("НЕ НАЙДЕНО   хвост connect_wg")

if changed:
    io.open(p, "w", encoding="utf-8", errors="surrogateescape", newline="").write(s)

print("""
Список портов на роутере (по одному в строке):

  cat > /etc/storage/wg_ports.list <<'EOF'
  2408
  500
  1701
  4500
  7152
  EOF

Адрес эндпоинта не меняется — перебираются только порты.
""")
