#!/usr/bin/env python3
"""Самопроверка port-wg-ports.py на мини-дереве padavan-4.4.

  python3 test-wg-ports.py
"""
import os, shutil, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
PATCH = os.path.join(HERE, "port-wg-ports.py")

FILES = {
    "trunk/user/httpd/variables.c": (
        'void x(void) {\n'
        '\t\t\t{"vpnc_wg_peer_allowedips", "", NULL, EVM_RESTART_VPNCLI},\n'
        '\t\t\t{"vpnc_awg_jc", "", NULL, EVM_RESTART_VPNCLI},\n'
        '}\n'
    ),
    "trunk/user/shared/defaults.c": (
        'static struct nvram_pair defaults[] = {\n'
        '\t{ "vpnc_wg_peer_allowedips", "0.0.0.0/0, ::/0" },\n'
        '\t{ "vpnc_awg_jc", "4" },\n'
        '};\n'
    ),
    "trunk/user/wireguard/wgc.sh": (
        '#!/bin/sh\n'
        'PORT_LIST="/etc/storage/wg_ports.list"\n'
        'PEER_PORT="2408"\n'
        'log() { echo "$@"; }\n'
        '\n'
        'rotate_endpoint()\n'
        '{\n'
        '    return 1\n'
        '}\n'
        '\n'
        'check_connected()\n'
        '{\n'
        '    local pf=3\n'
        '    if [ "$(get_state)" = "1" ]; then\n'
        '        if ! probe_tunnel; then\n'
        '            if [ "$pf" -ge "$PROBE_TRIES" ]; then\n'
        '                log "tunnel does not pass traffic while handshake is fresh, restart scheduled"\n'
        '                nvram settmp wg_need_restart_t=1\n'
        '                return 1\n'
        '            fi\n'
        '        fi\n'
        '    fi\n'
        '}\n'
        '\n'
        'connect_wg()\n'
        '{\n'
        '    return 1\n'
        '}\n'
        '\n'
        'start_wg()\n'
        '{\n'
        '    (\n'
        '        wg_if_init\n'
        '        connect_wg\n'
        '    ) 200>$LOCK_WATCHDOG\n'
        '}\n'
    ),
    "trunk/user/scripts/mtd_storage.sh": (
        '#!/bin/sh\n'
        'func_fill()\n'
        '{\n'
        '\tif [ -s /lib/modules/x/amneziawg.ko ] ; then\n'
        '\t\tif [ ! -f "$dir_storage/vpnc_exclude_network.list" ] ; then\n'
        '\t\t\tcat > "$dir_storage/vpnc_exclude_network.list" <<\'EOF_AWG\'\n'
        '### List\n'
        'EOF_AWG\n'
        '\t\t\tchmod 644 "$dir_storage/vpnc_exclude_network.list"\n'
        '\t\tfi\n'
        '\tfi\n'
        '}\n'
    ),
    "trunk/user/www/n56u_ribbon_fixed/vpncli.asp": (
        '<script>\n'
        'function initial(){\n'
        '\tshow_footer();\n'
        '}\n'
        '\n'
        'function wg_conf_import() {\n'
        '\t\tif (settings.dns) document.form.vpnc_wg_if_dns.value = settings.dns;\n'
        '}\n'
        '\n'
        'function validForm(){\n'
        '\tvar mode = document.form.vpnc_type.value;\n'
        '\tif (mode == "3") {\n'
        '\t\tif (found_app_awg()) {\n'
        '\t\t\tif(!validate_range(document.form.vpnc_awg_jc, 0, 128)) {\n'
        '\t\t\t\treturn false;\n'
        '\t\t\t}\n'
        '\t\t}\n'
        '\t}\n'
        '}\n'
        '</script>\n'
        '<table class="table" id="tbl_vpnc_amnezia" style="display: none">\n'
        '                                <tr>\n'
        '                                    <th colspan="2" style="background-color: #E3E3E3;"><#AmneziaWG_Params#></th>\n'
        '                                </tr>\n'
        '</table>\n'
        '<input type="text" maxlength="5" size="5" name="vpnc_wg_peer_port" class="input" value="<% nvram_get_x("", "vpnc_wg_peer_port"); %>" onkeypress="return is_number(this,event);">\n'
    ),
    "trunk/user/www/dict/EN.footer": 'VPNC_WG_KeepAlive=Persistent keep alive\nVPNC_WG_UseDNS=Use DNS addresses from client settings:\n',
    "trunk/user/www/dict/RU.dict": 'VPNC_WG_KeepAlive=Постоянное соединение\nVPNC_WG_UseDNS=Использовать адреса DNS из настроек клиента:\n',
}


def make_tree(root):
    for rel, text in FILES.items():
        p = os.path.join(root, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8", newline="") as f:
            f.write(text)


def run(root):
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    return subprocess.run([sys.executable, PATCH, root], capture_output=True,
                          text=True, encoding="utf-8", errors="replace", env=env)


def read(root, rel):
    with open(os.path.join(root, rel), encoding="utf-8", newline="") as f:
        return f.read()


def main():
    tmp = os.path.join(HERE, "_selftest_wgports")
    shutil.rmtree(tmp, ignore_errors=True)
    fails = []

    try:
        make_tree(tmp)
        r = run(tmp)
        if r.returncode != 0 or "НЕ НАЙДЕНО" in r.stdout or "Traceback" in (r.stderr or ""):
            fails.append("первый запуск: %s" % ((r.stdout or "") + (r.stderr or "")).strip())

        snapshot = {rel: read(tmp, rel) for rel in FILES}

        vars_c = snapshot["trunk/user/httpd/variables.c"]
        defaults_c = snapshot["trunk/user/shared/defaults.c"]
        wgc = snapshot["trunk/user/wireguard/wgc.sh"]
        storage = snapshot["trunk/user/scripts/mtd_storage.sh"]
        asp = snapshot["trunk/user/www/n56u_ribbon_fixed/vpncli.asp"]
        en = snapshot["trunk/user/www/dict/EN.footer"]
        ru = snapshot["trunk/user/www/dict/RU.dict"]

        if '{"vpnc_wg_ports", "", NULL, EVM_RESTART_VPNCLI},' not in vars_c:
            fails.append("нет nvram-переменной vpnc_wg_ports в variables.c")
        if '{ "vpnc_wg_ports", "" },' not in defaults_c:
            fails.append("значение по умолчанию vpnc_wg_ports должно быть пустым")
        if "# ng-port: wg ports from nvram" not in wgc:
            fails.append("нет apply_ports_list в wgc.sh")
        if "        wg_if_init\n        apply_ports_list\n        connect_wg\n" not in wgc:
            fails.append("apply_ports_list не вызывается перед connect_wg")
        if 'for p in $PEER_PORT 2408 500 1701 4500 7152;' not in wgc or 'src="config port + defaults"' not in wgc:
            fails.append("apply_ports_list не строит дефолтный список из порта конфига + остальных")
        if "nvram settmp wg_ep_idx_t=$((n - 1))" not in wgc:
            fails.append("apply_ports_list не ставит индекс на конец списка, если текущего порта нет")
        if "current port not in list, switched to" in wgc:
            fails.append("apply_ports_list не должен подменять текущий порт конфига")
        if "port rotated, restart scheduled" not in wgc:
            fails.append("нет ротации после неудачной пробы трафика")
        if 'cat > "$dir_storage/wg_ports.list"' not in storage:
            fails.append("mtd_storage.sh не создаёт wg_ports.list")
        if "<<'EOF_AWG'\nEOF_AWG" not in storage:
            fails.append("mtd_storage.sh должен создавать пустой wg_ports.list")
        if 'name="vpnc_wg_ports"' not in asp:
            fails.append("нет поля vpnc_wg_ports в vpncli.asp")
        if 'placeholder="<% nvram_get_x("", "vpnc_wg_peer_port"); %>"' not in asp:
            fails.append("нет placeholder с портом из конфига в vpncli.asp")
        if 'WG_PORTS_POOL = ["2408", "500", "1701", "4500", "7152"]' not in asp:
            fails.append("нет пула остальных портов в vpncli.asp")
        if "function wg_ports_default(" not in asp or "function update_wg_ports_placeholder(" not in asp:
            fails.append("нет функций дефолтного списка в vpncli.asp")
        if asp.count("update_wg_ports_placeholder();") < 3:
            fails.append("placeholder не обновляется в initial()/импорте конфига")
        if 'oninput="update_wg_ports_placeholder();"' not in asp:
            fails.append("placeholder не обновляется при смене vpnc_wg_peer_port")
        if "function valid_wg_ports(" not in asp or "valid_wg_ports(document.form.vpnc_wg_ports.value)" not in asp:
            fails.append("нет проверки списка портов в vpncli.asp")
        if "VPNC_WG_PortsList=Ports to rotate" not in en or "VPNC_WG_PortsList_Invalid=" not in en:
            fails.append("нет ключей в EN.footer")
        if "VPNC_WG_PortsList=Порты для перебора" not in ru or "VPNC_WG_PortsList_Invalid=" not in ru:
            fails.append("нет ключей в RU.dict")

        r2 = run(tmp)
        if r2.returncode != 0 or "НЕ НАЙДЕНО" in r2.stdout or "сделано" in r2.stdout or "обновлено" in r2.stdout:
            fails.append("повторный запуск не идемпотентен: %s" % ((r2.stdout or "") + (r2.stderr or "")).strip())
        if any(read(tmp, rel) != snapshot[rel] for rel in FILES):
            fails.append("повторный запуск изменил файлы")

        for rel, cmd in (
            ("trunk/user/wireguard/wgc.sh", ["bash", "-n"]),
            ("trunk/user/scripts/mtd_storage.sh", ["sh", "-n"]),
        ):
            try:
                rc = subprocess.run(cmd + [os.path.join(tmp, rel)], capture_output=True,
                                    text=True, encoding="utf-8", errors="replace")
                if rc.returncode != 0:
                    fails.append("синтаксис %s: %s" % (rel, (rc.stderr or "").strip()))
            except FileNotFoundError:
                pass

    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    if fails:
        print("FAIL")
        for x in fails:
            print(" -", x)
        return 1
    print("PASS: поле, nvram-переменная, запись в wg_ports.list, словари, идемпотентность")
    return 0


if __name__ == "__main__":
    sys.exit(main())
