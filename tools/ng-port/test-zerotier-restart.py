#!/usr/bin/env python3
"""Самопроверка port-zerotier-restart.py на мини-дереве.

  python3 test-zerotier-restart.py
"""
import os, shutil, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
PATCH = os.path.join(HERE, "port-zerotier-restart.py")

SERVICES = '''#if defined(APP_ZEROTIER)
void stop_zerotier(void){
\teval("/usr/bin/zerotier.sh","stop");
}

void start_zerotier(void){
\tint zerotier_enable = nvram_get_int("zerotier_enable");
\tif ( zerotier_enable == 1)
\t\teval("/usr/bin/zerotier.sh","start");
}

void restart_zerotier(void){
\tstop_zerotier();
\tstart_zerotier();
}
#endif
'''


def main():
    tmp = os.path.join(HERE, "_selftest_zt_restart")
    shutil.rmtree(tmp, ignore_errors=True)
    fails = []
    try:
        p = os.path.join(tmp, "trunk", "user", "rc", "services.c")
        os.makedirs(os.path.dirname(p))
        open(p, "w", encoding="utf-8", newline="").write(SERVICES)
        r = subprocess.run([sys.executable, PATCH, tmp], capture_output=True,
                           text=True, encoding="utf-8", errors="replace",
                           env=dict(os.environ, PYTHONIOENCODING="utf-8"))
        if r.returncode != 0 or "НЕ НАЙДЕНО" in r.stdout or "Traceback" in (r.stderr or ""):
            fails.append("первый запуск: %s" % ((r.stdout or "") + (r.stderr or "")).strip())
        s = open(p, encoding="utf-8", newline="").read()
        if "keep enable flag across stop/start" not in s:
            fails.append("нет исправления restart_zerotier")
        if 'int zerotier_enable = nvram_get_int("zerotier_enable");\n\tstop_zerotier();\n\tif (zerotier_enable == 1)' not in s:
            fails.append("restart_zerotier не запоминает enable до stop")
        if 'stop_zerotier();\n\tstart_zerotier();' in s:
            fails.append("остался старый вызов start_zerotier после stop")
        r2 = subprocess.run([sys.executable, PATCH, tmp], capture_output=True,
                            text=True, encoding="utf-8", errors="replace",
                            env=dict(os.environ, PYTHONIOENCODING="utf-8"))
        if r2.returncode != 0 or "НЕ НАЙДЕНО" in r2.stdout or "сделано" in r2.stdout:
            fails.append("повторный запуск не идемпотентен: %s" % ((r2.stdout or "") + (r2.stderr or "")).strip())
        if open(p, encoding="utf-8", newline="").read() != s:
            fails.append("повторный запуск изменил файл")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    if fails:
        print("FAIL")
        for x in fails:
            print(" -", x)
        return 1
    print("PASS: restart_zerotier сохраняет enable, идемпотентность")
    return 0


if __name__ == "__main__":
    sys.exit(main())
