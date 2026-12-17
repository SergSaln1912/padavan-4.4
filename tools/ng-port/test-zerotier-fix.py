#!/usr/bin/env python3
"""Самопроверка port-zerotier-fix.py на мини-дереве.

  python3 test-zerotier-fix.py
"""
import os, shutil, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
PATCH = os.path.join(HERE, "port-zerotier-fix.py")

ZERO = r'''#!/bin/sh
add_join() {
		touch $config_path/networks.d/$1.conf
}
rules() {
	echo old rules
}
del_rules() {
	echo old del rules
}
stop_zero() {
	del_rules
	zero_route "del"
	kill_z
	# keep identity and networks: otherwise the node gets a new ID
}
case $1 in
start)
	start_zero
	;;
stop)
	stop_zero
	;;
apply)
	if [ "$(nvram get zerotier_enable)" = "1" ]; then
		start_zero
	else
		stop_zero
	fi
	;;
*)
	echo "usage: $0 start|stop|apply"
	;;
esac
'''

WAN = '''void test(void)
{
	if (nvram_match("zerotier_enable", "1"))
		{doSystem("/usr/bin/zerotier.sh start");}
}
'''


def make_tree(root):
    for rel, text in (
        ("trunk/user/zerotier/zerotier.sh", ZERO),
        ("trunk/user/rc/net_wan.c", WAN),
    ):
        p = os.path.join(root, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        open(p, "w", encoding="utf-8", newline="").write(text)


def read(root, rel):
    return open(os.path.join(root, rel), encoding="utf-8", newline="").read()


def run(root):
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    return subprocess.run([sys.executable, PATCH, root], capture_output=True,
                          text=True, encoding="utf-8", errors="replace", env=env)


def main():
    tmp = os.path.join(HERE, "_selftest_zt")
    shutil.rmtree(tmp, ignore_errors=True)
    fails = []
    try:
        make_tree(tmp)
        r = run(tmp)
        if r.returncode != 0 or "НЕ НАЙДЕНО" in r.stdout or "Traceback" in (r.stderr or ""):
            fails.append("первый запуск: %s" % ((r.stdout or "") + (r.stderr or "")).strip())
        z = read(tmp, "trunk/user/zerotier/zerotier.sh")
        w = read(tmp, "trunk/user/rc/net_wan.c")
        if "# ng-port: zerotier fix" not in z:
            fails.append("нет метки исправления в zerotier.sh")
        if "networks.d/*.conf" not in z or 'case " $ids "' not in z:
            fails.append("add_join не чистит старые networks.d")
        if "del_rules_if()" not in z or "for zt0 in $(ifconfig" not in z:
            fails.append("rules/del_rules не обрабатывают каждый zt-интерфейс")
        if "no route on $zt0, skip NAT rules" not in z:
            fails.append("нет обработки отсутствия route")
        if "\nrefresh)\n" not in z:
            fails.append("нет action refresh")
        if 'echo "usage: $0 start|stop|refresh|apply"' not in z:
            fails.append("usage не обновлён")
        if "zerotier.sh refresh" not in w or "zerotier.sh start" in w:
            fails.append("net_wan.c не переведён на refresh")
        if "ip route | awk" not in z:
            fails.append("проверка route всё ещё через старый grep")
        r2 = run(tmp)
        if r2.returncode != 0 or "НЕ НАЙДЕНО" in r2.stdout or "сделано" in r2.stdout:
            fails.append("повторный запуск не идемпотентен: %s" % ((r2.stdout or "") + (r2.stderr or "")).strip())
        if read(tmp, "trunk/user/zerotier/zerotier.sh") != z or read(tmp, "trunk/user/rc/net_wan.c") != w:
            fails.append("повторный запуск изменил файлы")
        for rel, cmd in (
            ("trunk/user/zerotier/zerotier.sh", ["bash", "-n"]),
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
    print("PASS: networks.d, rules по zt-интерфейсам, route, refresh, идемпотентность")
    return 0


if __name__ == "__main__":
    sys.exit(main())
