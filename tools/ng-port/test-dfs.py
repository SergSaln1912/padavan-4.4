#!/usr/bin/env python3
"""
Самопроверка port-dfs.py на копии фрагмента gen_ralink_config() из ralink.c.

  python3 test-dfs.py
"""
import os, shutil, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
PATCH = os.path.join(HERE, "port-dfs.py")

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


def make_tree(root):
    rc = os.path.join(root, "trunk", "user", "rc")
    os.makedirs(rc)
    p = os.path.join(rc, "ralink.c")
    open(p, "w", encoding="utf-8", newline="").write(FIXTURE)
    return p


def run(root):
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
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
        if 'IEEE80211H=%d\\n", (is_aband) ? nvram_safe_get_int("wl_dfs_enable", 1, 0, 1) : 0' not in text:
            fails.append("IEEE80211H не переведён на wl_dfs_enable")
        if 'DfsEnable=%d\\n", (is_aband) ? nvram_safe_get_int("wl_dfs_enable", 1, 0, 1) : 0' not in text:
            fails.append("DfsEnable не переведён на wl_dfs_enable")
        if 'fprintf(fp, "CarrierDetect=%d\\n", 0);' not in text:
            fails.append("изменена строка CarrierDetect")
        if 'fprintf(fp, "DfsIndoor=%d\\n", 0);' not in text:
            fails.append("изменена строка DfsIndoor")
        if '"RDRegion=%s\\n", "FCC"' not in text:
            fails.append("изменён RDRegion")
        if text.count('DFSParamFromConfig=%d\\n", 0') != 2:
            fails.append("изменены строки DFSParamFromConfig")

        # автовыбор: 52-64 больше не пропускаются при включённом DFS
        if text.count("ng-port: rm2100 dfs auto") != 1:
            fails.append("нет метки правки AutoChannelSkipList")
        if 'else if (nvram_safe_get_int("wl_dfs_enable", 1, 0, 1))' not in text:
            fails.append("AutoChannelSkipList не зависит от wl_dfs_enable")
        if "list[0] = '\\0';" not in text:
            fails.append("не сбрасывается список исключений автовыбора")
        if 'sprintf(list, "%d;%d;%d;%d", 52, 56, 60, 64);' not in text:
            fails.append("потеряна ветка с прежним списком 52;56;60;64")
        if 'sprintf(list, "%d", 14);' not in text:
            fails.append("изменена ветка 2,4 ГГц (канал 14)")

        r2 = run(tmp)
        if "сделано" in r2.stdout:
            fails.append("повторный запуск что-то изменил:\n%s" % r2.stdout.strip())
        if open(p, encoding="utf-8").read() != text:
            fails.append("файл изменился при повторном запуске")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    if fails:
        print("FAIL")
        for f in fails:
            print("  -", f)
        return 1

    print("PASS: IEEE80211H и DfsEnable включаются на 5 ГГц через wl_dfs_enable, "
          "остальные строки не тронуты, повторный запуск без изменений")
    return 0


if __name__ == "__main__":
    sys.exit(main())
