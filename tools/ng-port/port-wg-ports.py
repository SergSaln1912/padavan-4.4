#!/usr/bin/env python3
"""RM2100: список портов ротации AmneziaWG в веб-интерфейсе.

  python3 port-wg-ports.py [путь_к_padavan-4.4]

Добавляет в vpncli.asp поле «Порты для перебора», nvram-переменную
vpnc_wg_ports (LANHostConfig, перезапуск клиента при изменении) и
запись списка из nvram в /etc/storage/wg_ports.list при старте wgc.sh.
При отсутствии файла wg_ports.list mtd_storage.sh создаёт его со списком
по умолчанию. nvram-переменная получает тот же список в defaults.c.

Повторный запуск безопасен.
"""
import io, os, sys

FILES = {
    "wgc": os.path.join("trunk", "user", "wireguard", "wgc.sh"),
    "vars": os.path.join("trunk", "user", "httpd", "variables.c"),
    "defaults": os.path.join("trunk", "user", "shared", "defaults.c"),
    "asp": os.path.join("trunk", "user", "www", "n56u_ribbon_fixed", "vpncli.asp"),
    "en": os.path.join("trunk", "user", "www", "dict", "EN.footer"),
    "ru": os.path.join("trunk", "user", "www", "dict", "RU.dict"),
    "storage": os.path.join("trunk", "user", "scripts", "mtd_storage.sh"),
}

PORTS = "7152 2408 500 1701 4500"
OLD_PORTS = "2408 500 1701 4500 7152"

APPLY_FUNC = r'''
# ng-port: wg ports from nvram
apply_ports_list()
{
    local ports new idx n p found first

    ports=$(nvram get vpnc_wg_ports | tr -s ' ,;\t\r\n' '\n' | awk '
        /^[0-9]+$/ {
            p = $1 + 0
            if (p >= 1 && p <= 65535 && !seen[p]++) print p
        }')
    [ -n "$ports" ] || return 0

    new=$(cat "$PORT_LIST" 2>/dev/null)
    if [ "$new" != "$ports" ]; then
        printf '%s\n' "$ports" > "$PORT_LIST" || return 1
        log "ports list updated from vpnc_wg_ports"
    fi

    idx=0
    n=0
    found=0
    first=""
    for p in $ports; do
        [ -n "$first" ] || first=$p
        if [ "$p" = "$PEER_PORT" ]; then
            idx=$n
            found=1
            break
        fi
        n=$((n + 1))
    done

    if [ "$found" = "1" ]; then
        nvram settmp wg_ep_idx_t=$idx
    else
        PEER_PORT="$first"
        nvram set vpnc_wg_peer_port="$PEER_PORT"
        nvram commit
        nvram settmp wg_ep_idx_t=0
        nvram settmp wg_ep_rotated_t=0
        log "current port not in list, switched to $PEER_PORT"
    fi

    return 0
}
'''

UI_ROW = '''                                <tr>
                                    <th width="50%"><#VPNC_WG_PortsList#></th>
                                    <td>
                                        <input type="text" name="vpnc_wg_ports" class="input" maxlength="512" size="32" value="<% nvram_get_x("", "vpnc_wg_ports"); %>"/>
                                        &nbsp;<span style="color:#888;">[ 1..65535 ]</span>
                                    </td>
                                </tr>
'''

JS_FUNC = '''function valid_wg_ports(value) {
	var list = value.replace(/[,;\\s]+/g, ' ').replace(/^\\s+|\\s+$/g, '');
	if (list === '')
		return true;

	var ports = list.split(' ');
	for (var i = 0; i < ports.length; i++) {
		if (!/^[0-9]+$/.test(ports[i]) || parseInt(ports[i], 10) < 1 || parseInt(ports[i], 10) > 65535) {
			alert("<#VPNC_WG_PortsList_Invalid#>");
			return false;
		}
	}
	return true;
}

'''

STORAGE_BLOCK = '''\t\tif [ ! -f "$dir_storage/wg_ports.list" ] ; then
\t\t\tcat > "$dir_storage/wg_ports.list" <<'EOF_AWG'
7152
2408
500
1701
4500
EOF_AWG
\t\t\tchmod 644 "$dir_storage/wg_ports.list"
\t\tfi
'''
OLD_STORAGE_BLOCK = STORAGE_BLOCK.replace(
    "7152\n2408\n500\n1701\n4500\n", "2408\n500\n1701\n4500\n7152\n")

PROBE_DOES_NOT_PASS = '''            if [ "$pf" -ge "$PROBE_TRIES" ]; then
                log "tunnel does not pass traffic while handshake is fresh, restart scheduled"
                nvram settmp wg_need_restart_t=1
                return 1
            fi
'''
PROBE_ROTATE = '''            if [ "$pf" -ge "$PROBE_TRIES" ]; then
                # ng-port: rotate port on probe failure
                if rotate_endpoint; then
                    log "tunnel does not pass traffic while handshake is fresh, port rotated, restart scheduled"
                else
                    log "tunnel does not pass traffic while handshake is fresh, restart scheduled"
                fi
                nvram settmp wg_need_restart_t=1
                return 1
            fi
'''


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
        if os.path.exists(os.path.join(c, FILES["wgc"])):
            return c
    return None


repo = find_repo(sys.argv[1] if len(sys.argv) > 1 else os.getcwd())
if not repo:
    print("не найден %s" % FILES["wgc"])
    sys.exit(1)
print("дерево: %s" % repo)

changed = {}

# ---- variables.c -----------------------------------------------------------
p = os.path.join(repo, FILES["vars"])
s = read(p)
if '"vpnc_wg_ports"' in s:
    print("уже есть     variables.c: vpnc_wg_ports")
else:
    old = '{"vpnc_wg_peer_allowedips", "", NULL, EVM_RESTART_VPNCLI},\n'
    new = old + '\t\t\t{"vpnc_wg_ports", "", NULL, EVM_RESTART_VPNCLI},\n'
    if old in s:
        s = s.replace(old, new, 1)
        changed[p] = s
        print("сделано      variables.c: vpnc_wg_ports (LANHostConfig)")
    else:
        print("НЕ НАЙДЕНО   variables.c: vpnc_wg_peer_allowedips")

# ---- defaults.c ------------------------------------------------------------
p = os.path.join(repo, FILES["defaults"])
s = read(p)
olddef = '\t{ "vpnc_wg_ports", "%s" },\n' % OLD_PORTS
newdef = '\t{ "vpnc_wg_ports", "%s" },\n' % PORTS
if newdef in s:
    print("уже есть     defaults.c: vpnc_wg_ports")
elif olddef in s:
    s = s.replace(olddef, newdef, 1)
    changed[p] = s
    print("обновлено    defaults.c: vpnc_wg_ports = %s" % PORTS)
elif '"vpnc_wg_ports"' in s:
    print("уже есть     defaults.c: vpnc_wg_ports (другое значение)")
else:
    old = '\t{ "vpnc_wg_peer_allowedips", "0.0.0.0/0, ::/0" },\n'
    new = old + newdef
    if old in s:
        s = s.replace(old, new, 1)
        changed[p] = s
        print("сделано      defaults.c: vpnc_wg_ports = %s" % PORTS)
    else:
        print("НЕ НАЙДЕНО   defaults.c: vpnc_wg_peer_allowedips")

# ---- wgc.sh ----------------------------------------------------------------
p = os.path.join(repo, FILES["wgc"])
s = read(p)
mark = "# ng-port: wg ports from nvram\n"
if mark in s:
    i = s.find(mark)
    j = s.find("\nconnect_wg()\n{", i)
    if j > i:
        ns = s[:i] + APPLY_FUNC.lstrip("\n") + s[j:]
        if ns == s:
            print("уже есть     wgc.sh: apply_ports_list")
        else:
            s = ns
            print("обновлено    wgc.sh: apply_ports_list")
    else:
        print("НЕ НАЙДЕНО   wgc.sh: хвост apply_ports_list")
else:
    old = "\nconnect_wg()\n{"
    if old in s:
        s = s.replace(old, APPLY_FUNC + old, 1)
        print("сделано      wgc.sh: apply_ports_list()")
    else:
        print("НЕ НАЙДЕНО   wgc.sh: connect_wg()")

old = "        wg_if_init\n        connect_wg\n"
if "        wg_if_init\n        apply_ports_list\n        connect_wg\n" in s:
    print("уже есть     wgc.sh: вызов apply_ports_list")
elif old in s:
    s = s.replace(old, "        wg_if_init\n        apply_ports_list\n        connect_wg\n", 1)
    print("сделано      wgc.sh: apply_ports_list перед connect_wg")
else:
    print("НЕ НАЙДЕНО   wgc.sh: start_wg (wg_if_init / connect_wg)")

if "port rotated, restart scheduled" in s:
    print("уже есть     wgc.sh: ротация после неудачной пробы трафика")
elif PROBE_DOES_NOT_PASS in s:
    s = s.replace(PROBE_DOES_NOT_PASS, PROBE_ROTATE, 1)
    print("сделано      wgc.sh: ротация после неудачной пробы трафика")
else:
    print("НЕ НАЙДЕНО   wgc.sh: блок проверки пробы трафика")
changed[p] = s

# ---- mtd_storage.sh --------------------------------------------------------
p = os.path.join(repo, FILES["storage"])
s = read(p)
if STORAGE_BLOCK in s:
    print("уже есть     mtd_storage.sh: wg_ports.list")
elif OLD_STORAGE_BLOCK in s:
    s = s.replace(OLD_STORAGE_BLOCK, STORAGE_BLOCK, 1)
    changed[p] = s
    print("обновлено    mtd_storage.sh: порядок портов по умолчанию")
elif "wg_ports.list" in s:
    print("уже есть     mtd_storage.sh: wg_ports.list (другой вид блока)")
else:
    old = '\t\t\tchmod 644 "$dir_storage/vpnc_exclude_network.list"\n\t\tfi\n'
    if old in s:
        s = s.replace(old, old + STORAGE_BLOCK, 1)
        changed[p] = s
        print("сделано      mtd_storage.sh: список портов по умолчанию")
    else:
        print("НЕ НАЙДЕНО   mtd_storage.sh: vpnc_exclude_network.list")

# ---- vpncli.asp ------------------------------------------------------------
p = os.path.join(repo, FILES["asp"])
s = read(p)
if 'name="vpnc_wg_ports"' in s:
    print("уже есть     vpncli.asp: поле vpnc_wg_ports")
else:
    old = '                                <tr>\n                                    <th colspan="2" style="background-color: #E3E3E3;"><#AmneziaWG_Params#></th>\n                                </tr>\n'
    if old in s:
        s = s.replace(old, old + UI_ROW, 1)
        print("сделано      vpncli.asp: поле «Порты для перебора»")
    else:
        print("НЕ НАЙДЕНО   vpncli.asp: заголовок AmneziaWG_Params")

if "function valid_wg_ports(" in s:
    print("уже есть     vpncli.asp: valid_wg_ports()")
elif "function validForm(){" in s:
    s = s.replace("function validForm(){", JS_FUNC + "function validForm(){", 1)
    print("сделано      vpncli.asp: valid_wg_ports()")
else:
    print("НЕ НАЙДЕНО   vpncli.asp: validForm()")

old = '\t\tif (found_app_awg()) {\n\t\t\tif(!validate_range(document.form.vpnc_awg_jc, 0, 128)) {\n'
if "valid_wg_ports(document.form.vpnc_wg_ports.value)" in s:
    print("уже есть     vpncli.asp: проверка списка портов")
elif old in s:
    new = '\t\tif (found_app_awg()) {\n\t\t\tif (!valid_wg_ports(document.form.vpnc_wg_ports.value))\n\t\t\t\treturn false;\n\t\t\tif(!validate_range(document.form.vpnc_awg_jc, 0, 128)) {\n'
    s = s.replace(old, new, 1)
    print("сделано      vpncli.asp: проверка списка портов в validForm")
else:
    print("НЕ НАЙДЕНО   vpncli.asp: блок found_app_awg в validForm")
changed[p] = s

# ---- словари ---------------------------------------------------------------
en_add = "VPNC_WG_PortsList=Ports to rotate (space-separated):\nVPNC_WG_PortsList_Invalid=Enter ports from 1 to 65535 separated by spaces or commas.\n"
ru_add = "VPNC_WG_PortsList=Порты для перебора (через пробел):\nVPNC_WG_PortsList_Invalid=Укажите порты от 1 до 65535 через пробел или запятую.\n"

for key, add, anchor in (
    ("en", en_add, "VPNC_WG_UseDNS=Use DNS addresses from client settings:\n"),
    ("ru", ru_add, "VPNC_WG_UseDNS=Использовать адреса DNS из настроек клиента:\n"),
):
    p = os.path.join(repo, FILES[key])
    s = read(p)
    if "VPNC_WG_PortsList=" in s:
        print("уже есть     %s: VPNC_WG_PortsList" % key)
        continue
    if anchor in s:
        s = s.replace(anchor, anchor + add, 1)
        changed[p] = s
        print("сделано      %s: VPNC_WG_PortsList" % key)
    else:
        print("НЕ НАЙДЕНО   %s: VPNC_WG_UseDNS" % key)

for p, s in changed.items():
    write(p, s)

print("""
Дальше: unset STAGEDIR && make RM2100
На роутере: Настройки → VPN-клиент, тип AmneziaWG, поле «Порты для перебора».
После «Применить» nvram vpnc_wg_ports перезапишет /etc/storage/wg_ports.list.
""")
