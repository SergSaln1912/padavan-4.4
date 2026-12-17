#!/usr/bin/env python3
"""Самопроверка port-zerotier-off.py на мини-дереве.

  python3 test-zerotier-off.py
"""
import os, shutil, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
PATCH = os.path.join(HERE, "port-zerotier-off.py")

CFG_Y = """### zerotier ~1.3M
CONFIG_FIRMWARE_INCLUDE_ZEROTIER=y

CONFIG_FIRMWARE_INCLUDE_ALIDDNS=n
"""
CFG_OTHER = """CONFIG_FIRMWARE_INCLUDE_ALIDDNS=n
"""
NET_WAN = '''\tif (nvram_match("zerotier_enable", "1"))
\t\t{doSystem("/usr/bin/zerotier.sh refresh");}
'''
AUTOSTART = '''if [ $(nvram get zerotier_enable) = 1 ] ; then
logger -t "autostart" "Starting ZeroTier..."
/usr/bin/zerotier.sh start
fi
'''


def run(tmp, *args):
    return subprocess.run([sys.executable, PATCH, tmp] + list(args), capture_output=True,
                          text=True, encoding="utf-8", errors="replace",
                          env=dict(os.environ, PYTHONIOENCODING="utf-8"))


def main():
    tmp = os.path.join(HERE, "_selftest_zt_off")
    shutil.rmtree(tmp, ignore_errors=True)
    fails = []
    try:
        tdir = os.path.join(tmp, "trunk", "configs", "templates")
        os.makedirs(tdir)
        p1 = os.path.join(tdir, "RM2100.config")
        p2 = os.path.join(tdir, "OTHER.config")
        open(p1, "w", encoding="utf-8", newline="").write(CFG_Y)
        open(p2, "w", encoding="utf-8", newline="").write(CFG_OTHER)
        nw = os.path.join(tmp, "trunk", "user", "rc", "net_wan.c")
        os.makedirs(os.path.dirname(nw))
        open(nw, "w", encoding="utf-8", newline="").write(NET_WAN)
        au = os.path.join(tmp, "trunk", "user", "scripts", "autostart.sh")
        os.makedirs(os.path.dirname(au))
        open(au, "w", encoding="utf-8", newline="").write(AUTOSTART)

        r = run(tmp)
        if r.returncode != 0 or "НЕ НАЙДЕНО" in r.stdout or "Traceback" in (r.stderr or ""):
            fails.append("первый запуск: %s" % ((r.stdout or "") + (r.stderr or "")).strip())
        s1 = open(p1, encoding="utf-8", newline="").read()
        s2 = open(p2, encoding="utf-8", newline="").read()
        if "CONFIG_FIRMWARE_INCLUDE_ZEROTIER=n" not in s1 or "=y" in s1:
            fails.append("RM2100.config: флаг не выключен")
        if s2 != CFG_OTHER:
            fails.append("OTHER.config: тронут шаблон без флага")
        ns = open(nw, encoding="utf-8", newline="").read()
        if '#if defined(APP_ZEROTIER)\n\tif (nvram_match("zerotier_enable", "1"))' not in ns:
            fails.append("net_wan.c: нет защиты APP_ZEROTIER")
        if '\t\t{doSystem("/usr/bin/zerotier.sh refresh");}\n#endif' not in ns:
            fails.append("net_wan.c: не закрыт #endif")
        aus = open(au, encoding="utf-8", newline="").read()
        if "[ -x /usr/bin/zerotier.sh ]" not in aus:
            fails.append("autostart.sh: нет проверки наличия скрипта")

        r2 = run(tmp)
        if r2.returncode != 0 or "сделано" in r2.stdout or "НЕ НАЙДЕНО" in r2.stdout:
            fails.append("повторный запуск не идемпотентен: %s" % ((r2.stdout or "") + (r2.stderr or "")).strip())
        if open(p1, encoding="utf-8", newline="").read() != s1 or open(nw, encoding="utf-8", newline="").read() != ns:
            fails.append("повторный запуск изменил файлы")

        # --only не должен трогать другой шаблон
        open(p1, "w", encoding="utf-8", newline="").write(CFG_Y)
        open(p2, "w", encoding="utf-8", newline="").write(CFG_Y)
        r3 = run(tmp, "--only", "RM2100")
        if r3.returncode != 0:
            fails.append("запуск --only: %s" % ((r3.stdout or "") + (r3.stderr or "")).strip())
        if "=n" not in open(p1, encoding="utf-8", newline="").read():
            fails.append("--only RM2100: флаг не выключен")
        if "=y" not in open(p2, encoding="utf-8", newline="").read():
            fails.append("--only RM2100: тронут OTHER.config")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    if fails:
        print("FAIL")
        for x in fails:
            print(" -", x)
        return 1
    print("PASS: флаги, net_wan.c, autostart.sh, --only, идемпотентность")
    return 0


if __name__ == "__main__":
    sys.exit(main())
