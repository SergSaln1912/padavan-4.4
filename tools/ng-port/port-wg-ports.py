#!/usr/bin/env python3
"""RM2100: список портов ротации AmneziaWG в веб-интерфейсе.

  python3 port-wg-ports.py [путь_к_padavan-4.4]

Добавляет в vpncli.asp поле «Порты для перебора», nvram-переменную
vpnc_wg_ports (LANHostConfig, перезапуск клиента при изменении) и
запись списка из nvram в /etc/storage/wg_ports.list при старте wgc.sh.
Если vpnc_wg_ports пуста, берётся порт из загруженного конфига
(vpnc_wg_peer_port). mtd_storage.sh создаёт пустой wg_ports.list.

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

DEFAULT_PORTS = ""
DEFAULT_POOL = ["2408", "500", "1701", "4500", "7152"]
OLD_PORT_LISTS = ["2408 500 1701 4500 7152", "7152 2408 500 1701 4500"]

APPLY_FUNC = r'''
# ng-port: wg ports from nvram
apply_ports_list()
{
    local ports new idx n p found src seen

    ports=$(nvram get vpnc_wg_ports | tr -s ' ,;\t\r\n' '\n' | awk '
        /^[0-9]+$/ {
            p = $1 + 0
            if (p >= 1 && p <= 65535 && !seen[p]++) print p
        }')

    if [ -n "$ports" ]; then
        src="vpnc_wg_ports"
    else
        seen=" "
        ports=""
        for p in $PEER_PORT 2408 500 1701 4500 7152; do
            case "$p" in
                ''|*[!0-9]*) continue ;;
            esac
            [ "$p" -ge 1 ] && [ "$p" -le 65535 ] || continue
            case "$seen" in
                *" $p "*) continue ;;
            esac
            seen="$seen$p "
            ports="${ports:+$ports
}$p"
        done
        [ -n "$ports" ] || return 0
        src="config port + defaults"
    fi

    new=$(cat "$PORT_LIST" 2>/dev/null)
    if [ "$new" != "$ports" ]; then
        printf '%s\n' "$ports" > "$PORT_LIST" || return 1
        log "ports list updated from $src"
    fi

    idx=0
    n=0
    found=0
    for p in $ports; do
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
        nvram settmp wg_ep_idx_t=$((n - 1))
    fi

    return 0
}
'''

UI_INPUT_OLD = '<input type="text" name="vpnc_wg_ports" class="input" maxlength="512" size="32" value="<% nvram_get_x("", "vpnc_wg_ports"); %>"/>'
UI_INPUT = '<input type="text" name="vpnc_wg_ports" class="input" maxlength="512" size="32" value="<% nvram_get_x("", "vpnc_wg_ports"); %>" placeholder="<% nvram_get_x("", "vpnc_wg_peer_port"); %>"/>'

UI_ROW = '''                                <tr>
                                    <th width="50%"><#VPNC_WG_PortsList#></th>
                                    <td>
                                        ''' + UI_INPUT + '''
                                        &nbsp;<span style="color:#888;">[ 1..65535 ]</span>
                                    </td>
                                </tr>
'''

JS_DEFAULT_FUNC = '''var WG_PORTS_POOL = [@POOL@];

function wg_ports_default() {
	var port = document.form.vpnc_wg_peer_port ? document.form.vpnc_wg_peer_port.value.trim() : '';
	var list = [];

	if (port && /^[0-9]+$/.test(port))
		list.push(port);

	for (var i = 0; i < WG_PORTS_POOL.length; i++) {
		if (WG_PORTS_POOL[i] !== port)
			list.push(WG_PORTS_POOL[i]);
	}

	return list.join(' ');
}

function update_wg_ports_placeholder() {
	if (document.form.vpnc_wg_ports)
		document.form.vpnc_wg_ports.placeholder = wg_ports_default();
}

'''
JS_DEFAULT_FUNC = JS_DEFAULT_FUNC.replace(
    "@POOL@", ", ".join('"%s"' % p for p in DEFAULT_POOL))

JS_VALID_FUNC = '''function valid_wg_ports(value) {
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

JS_FUNC = JS_DEFAULT_FUNC + JS_VALID_FUNC

def storage_block(ports_text):
    body = ""
    if ports_text:
        body = "\n".join(ports_text.split()) + "\n"
    return ('\t\tif [ ! -f "$dir_storage/wg_ports.list" ] ; then\n'
            '\t\t\tcat > "$dir_storage/wg_ports.list" <<\'EOF_AWG\'\n'
            + body +
            'EOF_AWG\n'
            '\t\t\tchmod 644 "$dir_storage/wg_ports.list"\n'
            '\t\tfi\n')

STORAGE_BLOCK = storage_block(DEFAULT_PORTS)
OLD_STORAGE_BLOCKS = [storage_block(v) for v in OLD_PORT_LISTS]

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
newdef = '\t{ "vpnc_wg_ports", "%s" },\n' % DEFAULT_PORTS
olddefs = ['\t{ "vpnc_wg_ports", "%s" },\n' % v for v in OLD_PORT_LISTS]
if newdef in s:
    print("уже есть     defaults.c: vpnc_wg_ports (пусто — порт из конфига)")
elif any(v in s for v in olddefs):
    for v in olddefs:
        if v in s:
            s = s.replace(v, newdef, 1)
            break
    changed[p] = s
    print("обновлено    defaults.c: vpnc_wg_ports пустой (порт из конфига)")
elif '"vpnc_wg_ports"' in s:
    print("уже есть     defaults.c: vpnc_wg_ports (другое значение)")
else:
    old = '\t{ "vpnc_wg_peer_allowedips", "0.0.0.0/0, ::/0" },\n'
    new = old + newdef
    if old in s:
        s = s.replace(old, new, 1)
        changed[p] = s
        print("сделано      defaults.c: vpnc_wg_ports пустой (порт из конфига)")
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
    print("уже есть     mtd_storage.sh: пустой wg_ports.list")
else:
    replaced = False
    for old in OLD_STORAGE_BLOCKS:
        if old in s:
            s = s.replace(old, STORAGE_BLOCK, 1)
            changed[p] = s
            replaced = True
            print("обновлено    mtd_storage.sh: wg_ports.list пустой (порт из конфига)")
            break
    if not replaced:
        if "wg_ports.list" in s:
            print("уже есть     mtd_storage.sh: wg_ports.list (другой вид блока)")
        else:
            old = '\t\t\tchmod 644 "$dir_storage/vpnc_exclude_network.list"\n\t\tfi\n'
            if old in s:
                s = s.replace(old, old + STORAGE_BLOCK, 1)
                changed[p] = s
                print("сделано      mtd_storage.sh: пустой wg_ports.list (порт из конфига)")
            else:
                print("НЕ НАЙДЕНО   mtd_storage.sh: vpnc_exclude_network.list")

# ---- vpncli.asp ------------------------------------------------------------
p = os.path.join(repo, FILES["asp"])
s = read(p)
if 'name="vpnc_wg_ports"' in s:
    if UI_INPUT in s:
        print("уже есть     vpncli.asp: поле vpnc_wg_ports (placeholder — порт из конфига)")
    elif UI_INPUT_OLD in s:
        s = s.replace(UI_INPUT_OLD, UI_INPUT, 1)
        print("обновлено    vpncli.asp: placeholder с портом из конфига")
    else:
        print("уже есть     vpncli.asp: поле vpnc_wg_ports (другой вид)")
else:
    old = '                                <tr>\n                                    <th colspan="2" style="background-color: #E3E3E3;"><#AmneziaWG_Params#></th>\n                                </tr>\n'
    if old in s:
        s = s.replace(old, old + UI_ROW, 1)
        print("сделано      vpncli.asp: поле «Порты для перебора»")
    else:
        print("НЕ НАЙДЕНО   vpncli.asp: заголовок AmneziaWG_Params")

if "function wg_ports_default(" not in s:
    if "function valid_wg_ports(" in s:
        s = s.replace("function valid_wg_ports(", JS_DEFAULT_FUNC + "function valid_wg_ports(", 1)
        print("сделано      vpncli.asp: wg_ports_default()/placeholder")
    elif "function validForm(){" in s:
        s = s.replace("function validForm(){", JS_FUNC + "function validForm(){", 1)
        print("сделано      vpncli.asp: wg_ports_default()/valid_wg_ports()")
    else:
        print("НЕ НАЙДЕНО   vpncli.asp: validForm()")
else:
    print("уже есть     vpncli.asp: wg_ports_default()")

old = "\tshow_footer();\n"
if "\tshow_footer();\n\tupdate_wg_ports_placeholder();\n" in s:
    print("уже есть     vpncli.asp: вызов placeholder в initial()")
elif old in s:
    s = s.replace(old, "\tshow_footer();\n\tupdate_wg_ports_placeholder();\n", 1)
    print("сделано      vpncli.asp: вызов placeholder в initial()")
else:
    print("НЕ НАЙДЕНО   vpncli.asp: show_footer()")

old = "\t\tif (settings.dns) document.form.vpnc_wg_if_dns.value = settings.dns;\n"
if "if (settings.dns) document.form.vpnc_wg_if_dns.value = settings.dns;\n\t\tupdate_wg_ports_placeholder();\n" in s:
    print("уже есть     vpncli.asp: обновление placeholder после импорта")
elif old in s:
    s = s.replace(old, old + "\t\tupdate_wg_ports_placeholder();\n", 1)
    print("сделано      vpncli.asp: обновление placeholder после импорта")
else:
    print("НЕ НАЙДЕНО   vpncli.asp: блок settings.dns")

old = '<input type="text" maxlength="5" size="5" name="vpnc_wg_peer_port" class="input" value="<% nvram_get_x("", "vpnc_wg_peer_port"); %>" onkeypress="return is_number(this,event);">'
new = old[:-1] + ' oninput="update_wg_ports_placeholder();">'
if new in s:
    print("уже есть     vpncli.asp: oninput у vpnc_wg_peer_port")
elif old in s:
    s = s.replace(old, new, 1)
    print("сделано      vpncli.asp: oninput у vpnc_wg_peer_port")
else:
    print("НЕ НАЙДЕНО   vpncli.asp: поле vpnc_wg_peer_port")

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
