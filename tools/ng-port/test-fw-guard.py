#!/usr/bin/env python3
"""
Самопроверка port-fw-guard.py на копии функции start_fw() из настоящего wgc.sh.

  python3 test-fw-guard.py
"""
import os, shutil, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
PATCH = os.path.join(HERE, "port-fw-guard.py")

WGC = (
    "#!/bin/sh\n"
    "\n"
    "FWMARK=51820\n"
    "\n"
    "check_fw()\n"
    "{\n"
    "    iptables -t mangle -nL vpnc_wireguard >/dev/null 2>&1\n"
    "}\n"
    "\n"
    "ipt_set_rules()\n"
    "{\n"
    "    echo \"-A vpnc_wireguard -j vpnc_wireguard_mark\"\n"
    "}\n"
    "\n"
    "start_fw()\n"
    "{\n"
    "    is_started || return 1\n"
    "    check_fw && return\n"
    "\n"
    "    iptables-restore -n <<EOF\n"
    "*mangle\n"
    ":vpnc_wireguard - [0:0]\n"
    ":vpnc_wireguard_remote - [0:0]\n"
    ":vpnc_wireguard_mark - [0:0]\n"
    "-A PREROUTING -s $(nvram get lan_ipaddr_t)/24 -j vpnc_wireguard\n"
    "-A PREROUTING -s $(nvram get vpns_vnet)/24 -j vpnc_wireguard\n"
    "-A vpnc_wireguard -p udp --dport 53 -j RETURN\n"
    "-A vpnc_wireguard -p tcp --dport 53 -j RETURN\n"
    "-A vpnc_wireguard -p udp --dport 123 -j RETURN\n"
    "$(ipt_set_rules)\n"
    "-A vpnc_wireguard_mark -j CONNMARK --restore-mark\n"
    "-A vpnc_wireguard_mark -m mark --mark 0 -m conntrack --ctstate NEW -j MARK --set-mark $FWMARK\n"
    "-A vpnc_wireguard_mark -m mark --mark $FWMARK -j CONNMARK --save-mark\n"
    "COMMIT\n"
    "EOF\n"
    "    [ $? -eq 0 ] || log \"firewall rules update failed\"\n"
    "}\n"
    "\n"
    "case $1 in\n"
    "    start)\n"
    "        start_wg\n"
    "    ;;\n"
    "esac\n"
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
    tmp = os.path.join(HERE, "_selftest_fw")
    shutil.rmtree(tmp, ignore_errors=True)
    fails = []

    try:
        p = make_tree(tmp)

        r = run(tmp)
        if r.returncode != 0 or "НЕ НАЙДЕНО" in r.stdout or "НЕТ ФАЙЛА" in r.stdout:
            fails.append("первый запуск: %s" % ((r.stdout or "") + (r.stderr or "")).strip())

        text = open(p, encoding="utf-8").read()
        fw = text.split("start_fw()", 1)[1].split("\ncase $1 in", 1)[0]

        if "$(nvram get lan_ipaddr_t)/24" in text:
            fails.append("осталась подстановка lan_ipaddr_t/24 без проверки")
        if "$(nvram get vpns_vnet)/24" in text:
            fails.append("осталась подстановка vpns_vnet/24 без проверки")
        if "lan_ipaddr_t" not in fw or "lan_ipaddr)" not in fw:
            fails.append("нет цепочки fallback для LAN-адреса")
        if "192.168.1.1" not in fw:
            fails.append("нет последнего fallback 192.168.1.1")
        if "lan_net=${lan_ip%.*}.0/24" not in fw:
            fails.append("сеть /24 не вычисляется из адреса")
        if "[ -n \"$vpn_net\" ] && echo \"-A PREROUTING -s $vpn_net" not in fw:
            fails.append("правило для vpns_vnet не защищено проверкой на пустоту")
        if 'out=$(iptables-restore -n < $fw 2>&1)' not in fw:
            fails.append("вывод iptables-restore не перехватывается")
        if 'log "firewall rules update failed: $out"' not in fw:
            fails.append("ошибка iptables-restore не попадает в журнал")
        if "check_fw; then" not in fw:
            fails.append("нет проверки, что цепочка создалась")
        for needle in ("*mangle", ":vpnc_wireguard - [0:0]", "ipt_set_rules", "COMMIT"):
            if needle not in fw:
                fails.append("потеряна строка правил: %s" % needle)

        # старый код не должен оставаться целиком
        if "iptables-restore -n <<EOF" in text:
            fails.append("старый heredoc остался")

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

    print("PASS: пустые lan_ipaddr_t/vpns_vnet больше не ломают правила, "
          "ошибки попадают в журнал, цепочка проверяется, повторный запуск без изменений")
    return 0


if __name__ == "__main__":
    sys.exit(main())
