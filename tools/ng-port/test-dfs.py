#!/usr/bin/env python3
"""
Самопроверка port-dfs.py на копиях фрагмента gen_ralink_config() из ralink.c.

  python3 test-dfs.py
"""
import os, shutil, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
PATCH = os.path.join(HERE, "port-dfs.py")

DFSLINE = 'fprintf(fp, "IEEE80211H=%d\\n", (is_aband) ? nvram_invmatch("wl_dfs_enable", "0") : 0);'
DFSOLD = 'fprintf(fp, "IEEE80211H=%d\\n", (is_aband) ? nvram_safe_get_int("wl_dfs_enable", 1, 0, 1) : 0);'

FIXTURE = (
    "static int\ngen_ralink_config(int is_soc_ap, int is_aband, int disable_autoscan)\n"
    "{\n"
    "\tFILE *fp;\n"
    "\tint i_val;\n"
    "\tfprintf(fp, \"ShortSlot=%d\\n\", 1);\n"
    "\n"
    "\tfprintf(fp, \"IEEE80211H=%d\\n\", 0);\n"
    "\tfprintf(fp, \"CarrierDetect=%d\\n\", 0);\n"
    "\tfprintf(fp, \"PreAntSwitch=\\n\");\n"
    "\tfprintf(fp, \"RDRegion=%s\\n\", \"FCC\"); // used for Radar Detection\n"
    "\tfprintf(fp, \"DfsLowerLimit=%d\\n\", 0);\n"
    "\tfprintf(fp, \"DfsUpperLimit=%d\\n\", 0);\n"
    "\tfprintf(fp, \"DfsIndoor=%d\\n\", 0);\n"
    "\tfprintf(fp, \"DFSParamFromConfig=%d\\n\", 0);\n"
    "\tfprintf(fp, \"DfsOutdoor=%d\\n\", 0);\n"
    "\tfprintf(fp, \"DfsEnable=%d\\n\", 0);\n"
    "\tfprintf(fp, \"DFSParamFromConfig=%d\\n\", 0);\n"
    "\n"
    "\t//AutoChannelSkipList\n"
    "\tif (!is_aband)\n"
    "\t\tsprintf(list, \"%d\", 14);\n"
    "\telse\n"
    "\t\tsprintf(list, \"%d;%d;%d;%d\", 52, 56, 60, 64);\n"
    "\tfprintf(fp, \"AutoChannelSkipList=%s\\n\", list);\n"
    "\n"
    "\treturn 0;\n"
    "}\n"
)

# дерево, где правило уже применено первой версией (с nvram_safe_get_int)
FIXTURE_OLD = (
    "static int\ngen_ralink_config(int is_soc_ap, int is_aband, int disable_autoscan)\n"
    "{\n"
    "\tFILE *fp;\n"
    "\t" + DFSOLD + "\t/* ng-port: rm2100 dfs */\n"
    "\tfprintf(fp, \"CarrierDetect=%d\\n\", 0);\n"
    "\t//AutoChannelSkipList\n"
    "\tif (!is_aband)\n"
    "\t\tsprintf(list, \"%d\", 14);\n"
    "\telse if (nvram_safe_get_int(\"wl_dfs_enable\", 1, 0, 1))\n"
    "\t\tlist[0] = '\\0';\t/* ng-port: rm2100 dfs auto */\n"
    "\telse\n"
    "\t\tsprintf(list, \"%d;%d;%d;%d\", 52, 56, 60, 64);\n"
    "\tfprintf(fp, \"AutoChannelSkipList=%s\\n\", list);\n"
    "\treturn 0;\n"
    "}\n"
)


def make_tree(root, text=FIXTURE):
    rc = os.path.join(root, "trunk", "user", "rc")
    os.makedirs(rc)
    p = os.path.join(rc, "ralink.c")
    open(p, "w", encoding="utf-8", newline="").write(text)
    return p


def run(root, **extra):
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    env.pop("NG_AUTO_SKIP", None)
    env.update(extra)
    return subprocess.run([sys.executable, PATCH, root], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", env=env)


def main():
    tmp = os.path.join(HERE, "_selftest_dfs")
    shutil.rmtree(tmp, ignore_errors=True)
    fails = []

    try:
        p = make_tree(tmp)

        r = run(tmp)
        if r.returncode != 0 or "НЕ НАЙДЕНО" in r.stdout or "НЕТ ФАЙЛА" in r.stdout:
            fails.append("первый запуск: %s" % ((r.stdout or "") + (r.stderr or "")).strip())

        text = open(p, encoding="utf-8").read()

        if text.count("/* ng-port: rm2100 dfs */") != 2:
            fails.append("ожидались 2 помеченные строки DFS, найдено %d"
                         % text.count("/* ng-port: rm2100 dfs */"))
        if DFSLINE not in text:
            fails.append("IEEE80211H не переведён на nvram_invmatch")
        if 'DfsEnable=%d\\n", (is_aband) ? nvram_invmatch("wl_dfs_enable", "0") : 0' not in text:
            fails.append("DfsEnable не переведён на nvram_invmatch")
        if "nvram_safe_get_int" in text:
            fails.append("остался ненадёжный nvram_safe_get_int")
        if 'fprintf(fp, "CarrierDetect=%d\\n", 0);' not in text:
            fails.append("изменена строка CarrierDetect")
        if 'fprintf(fp, "DfsIndoor=%d\\n", 0);' not in text:
            fails.append("изменена строка DfsIndoor")
        if '"RDRegion=%s\\n", "FCC"' not in text:
            fails.append("изменён RDRegion")
        if text.count('DFSParamFromConfig=%d\\n", 0') != 2:
            fails.append("изменены строки DFSParamFromConfig")

        # автовыбор: расширенные (DFS) каналы исключены
        if text.count("/* ng-port: rm2100 dfs auto skip */") != 1:
            fails.append("нет метки правки AutoChannelSkipList")
        if 'sprintf(list, "%d;%d;%d;%d;%d;%d;%d", 52, 56, 60, 64, 132, 136, 140);' not in text:
            fails.append("список исключений автовыбора не содержит 52-64 и 132-140")
        if "list[0] = '\\0';" in text:
            fails.append("остался старый вариант с очисткой списка исключений")
        if '"%d;%d;%d;%d", 52, 56, 60, 64' in text:
            fails.append("остался старый четырёхэлементный список исключений")
        if 'sprintf(list, "%d", 14);' not in text:
            fails.append("изменена ветка 2,4 ГГц (канал 14)")

        r2 = run(tmp)
        if "сделано" in r2.stdout or "миграция" in r2.stdout:
            fails.append("повторный запуск что-то изменил:\n%s" % r2.stdout.strip())
        if open(p, encoding="utf-8").read() != text:
            fails.append("файл изменился при повторном запуске")

        # свой список исключений: автовыбор только на 36-48
        strict_tree = os.path.join(tmp, "tree_strict")
        p_strict = make_tree(strict_tree)
        run(strict_tree, NG_AUTO_SKIP="52,56,60,64,100,104,108,112,116,120,124,128,132,136,140,149,153,157,161,165")
        strict = open(p_strict, encoding="utf-8").read()
        if "149, 153, 157, 161, 165" not in strict:
            fails.append("NG_AUTO_SKIP: каналы 149-165 не попали в исключения")
        if strict.count('sprintf(list, "%d", 14);') != 1:
            fails.append("NG_AUTO_SKIP: пострадала ветка 2,4 ГГц")

        # миграция с первой версии правила (там был list[0] = '\0')
        old_tree = os.path.join(tmp, "tree_old")
        p_old = make_tree(old_tree, FIXTURE_OLD)
        r3 = run(old_tree)
        old_text = open(p_old, encoding="utf-8").read()
        if "nvram_safe_get_int" in old_text:
            fails.append("миграция: старый nvram_safe_get_int остался")
        if old_text.count('nvram_invmatch("wl_dfs_enable", "0")') != 1:
            fails.append("миграция: ожидалась 1 замена на nvram_invmatch, найдено %d"
                         % old_text.count('nvram_invmatch("wl_dfs_enable", "0")'))
        if "list[0] = '\\0';" in old_text:
            fails.append("миграция: остался старый вариант с list[0]")
        if 'sprintf(list, "%d;%d;%d;%d;%d;%d;%d", 52, 56, 60, 64, 132, 136, 140);' not in old_text:
            fails.append("миграция: список исключений не обновлён")
        if "миграция" not in r3.stdout:
            fails.append("миграция: скрипт не сообщил о замене")
        if "/* ng-port: rm2100 dfs auto */" in old_text:
            fails.append("миграция: остался старый маркер AutoChannelSkipList")
        if old_text.count("/* ng-port: rm2100 dfs auto skip */") != 1:
            fails.append("миграция: нет нового маркера AutoChannelSkipList")
        if "не надёжный" in old_text:
            fails.append("миграция: остался старый комментарий")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    if fails:
        print("FAIL")
        for f in fails:
            print("  -", f)
        return 1

    print("PASS: DFS включается через nvram_invmatch (пустое/отсутствующее значение = вкл), "
          "миграция со старой версии работает, остальные строки не тронуты")
    return 0


if __name__ == "__main__":
    sys.exit(main())
