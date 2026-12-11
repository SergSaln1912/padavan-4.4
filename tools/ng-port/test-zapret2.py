#!/usr/bin/env python3
"""
Самопроверка port-zapret2.py на копии Makefile из дерева.

  python3 test-zapret2.py
"""
import os, re, shutil, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
PATCH = os.path.join(HERE, "port-zapret2.py")

MAKEFILE = (
    "# https://github.com/bol-van/zapret2\n"
    "\n"
    "SRC_VER = 1.0.7\n"
    "SRC_NAME = zapret2-$(SRC_VER)\n"
    "SRC_URL = https://github.com/bol-van/zapret2/archive/refs/tags/v$(SRC_VER).tar.gz\n"
    "\n"
    "CFLAGS += -DZAPRET_GH_VER=v$(SRC_VER) -DZAPRET_GH_HASH=release\n"
    "\n"
    "all: download_test extract_test\n"
    "\t$(MAKE) -C $(SRC_NAME)\n"
    "\n"
    "download_test:\n"
    "\t( if [ ! -f $(SRC_NAME).tar.gz ]; then \\\n"
    "\t\twget -t5 -T20 --no-check-certificate -O $(SRC_NAME).tar.gz $(SRC_URL) || rm -f $(SRC_NAME).tar.gz; \\\n"
    "\tfi )\n"
    "\n"
    "romfs:\n"
    "\t$(ROMFSINST) -p +x $(SRC_NAME)/binaries/my/nfqws2 /usr/bin/nfqws2\n"
)


def make_tree(root):
    d = os.path.join(root, "trunk", "user", "zapret", "zapret2")
    os.makedirs(os.path.join(d, "patches"))
    open(os.path.join(d, "Makefile"), "w", encoding="utf-8", newline="").write(MAKEFILE)
    open(os.path.join(d, "patches", "001-test.patch"), "w", encoding="utf-8").write(
        "--- a/x\n+++ b/x\n@@ -1 +1 @@\n-a\n+b\n")
    os.makedirs(os.path.join(d, "zapret2-1.0.7"))
    open(os.path.join(d, "zapret2-1.0.7.tar.gz"), "w").write("stub")
    return d


def run(root, extra=None):
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    cmd = [sys.executable, PATCH, "--no-net"] + (extra or []) + [root]
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", env=env)


def main():
    tmp = os.path.join(HERE, "_selftest_z2")
    shutil.rmtree(tmp, ignore_errors=True)
    fails = []

    try:
        d = make_tree(tmp)
        mf = os.path.join(d, "Makefile")

        r = run(tmp)
        if r.returncode != 0:
            fails.append("первый запуск: %s" % ((r.stdout or "") + (r.stderr or "")).strip())

        text = open(mf, encoding="utf-8").read()
        if "SRC_VER = 1.0.8" not in text:
            fails.append("SRC_VER не поднят до 1.0.8")
        if "SRC_VER = 1.0.7" in text:
            fails.append("старая версия осталась в файле")
        for needle in ("SRC_NAME = zapret2-$(SRC_VER)",
                       "SRC_URL = https://github.com/bol-van/zapret2/archive/refs/tags/v$(SRC_VER).tar.gz",
                       "-DZAPRET_GH_VER=v$(SRC_VER)",
                       "romfs:"):
            if needle not in text:
                fails.append("потеряна строка: %s" % needle)
        if text.count("SRC_VER") != text.count("SRC_VER") or "$(SRC_VER)" not in text:
            fails.append("подстановки $(SRC_VER) повреждены")

        if os.path.isdir(os.path.join(d, "zapret2-1.0.7")):
            fails.append("каталог старой версии не удалён")
        if os.path.exists(os.path.join(d, "zapret2-1.0.7.tar.gz")):
            fails.append("архив старой версии не удалён")
        if not os.path.exists(os.path.join(d, "patches", "001-test.patch")):
            fails.append("патчи удалены вместе с артефактами")

        # идемпотентность
        before = open(mf, encoding="utf-8").read()
        r2 = run(tmp)
        if "SRC_VER 1.0.7 -> 1.0.8" in r2.stdout or "сделано" in r2.stdout:
            fails.append("повторный запуск что-то изменил:\n%s" % r2.stdout.strip())
        if open(mf, encoding="utf-8").read() != before:
            fails.append("Makefile изменился при повторном запуске")

        # явная версия
        d2 = os.path.join(tmp, "v109")
        os.makedirs(d2)
        make_tree(d2)
        r3 = run(d2, ["--ver", "1.0.9"])
        if "SRC_VER = 1.0.9" not in open(os.path.join(d2, "trunk/user/zapret/zapret2/Makefile"),
                                         encoding="utf-8").read():
            fails.append("не срабатывает --ver 1.0.9 (вывод: %s)" % r3.stdout.strip()[:200])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    if fails:
        print("FAIL")
        for f in fails:
            print("  -", f)
        return 1

    print("PASS: SRC_VER поднимается, подстановки целы, артефакты прошлой версии удаляются, "
          "патчи не тронуты, повторный запуск без изменений")
    return 0


if __name__ == "__main__":
    sys.exit(main())
