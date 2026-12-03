#!/usr/bin/env python3
"""
Самопроверка port-rm2100-mac.py на копиях функций из настоящих исходников.

  python3 test-rm2100-mac.py

Создаёт временное дерево с trunk/user/rc/{ralink.c,rc.c} (фрагменты взяты
дословно из репозитория), запускает патч дважды и проверяет:
  - что все четыре правки применились;
  - что повторный запуск ничего не меняет (идемпотентность);
  - что в сгенерированном C нет не-ASCII символов.
"""
import os, re, shutil, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
PATCH = os.path.join(HERE, "port-rm2100-mac.py")

RALINK = (
    "/* fixture: fragments copied from trunk/user/rc/ralink.c */\n"
    "#include <string.h>\n"
    "#include <ralink_priv.h>\n"
    "#include <flash_mtd.h>\n"
    "\n"
    '#include "rc.h"\n'
    "\n"
    "inline int\n"
    "get_wired_mac_is_single(void)\n"
    "{\n"
    "#if defined (BOARD_N14U) || defined (BOARD_N11P) || defined (BOARD_MZ_R13) || defined (BOARD_MZ_R13P) || defined (BOARD_CR660x) || defined (BOARD_Q20) || defined (BOARD_RM2100) || defined (BOARD_RE_CP_02) || defined (BOARD_T6M)\n"
    "\treturn 1;\n"
    "#else\n"
    "\treturn 0;\n"
    "#endif\n"
    "}\n"
    "\n"
    "inline int\n"
    "get_wired_mac_e2p_offset(int is_wan)\n"
    "{\n"
    "#if defined (BOARD_N14U) || defined (BOARD_N11P)\n"
    "\treturn 0x018E;\n"
    "#elif defined (BOARD_MZ_R13) || defined (BOARD_MZ_R13P) || defined (BOARD_MIR3G)\n"
    "\treturn 0xe000;\n"
    "#elif defined (BOARD_RM2100) || defined (BOARD_NEWIFI) \n"
    "\treturn 0xe006;\t\n"
    "#elif defined (BOARD_CR660x) || defined (BOARD_Q20) || defined (BOARD_RE_CP_02) || defined (BOARD_T6M)\n"
    "\treturn 0x3FFFA;\n"
    "#else\n"
    "\treturn (is_wan) ? OFFSET_MAC_GMAC2 : OFFSET_MAC_GMAC0;\n"
    "#endif\n"
    "}\n"
    "\n"
    "int\nget_wired_mac(int is_wan)\n{\n\treturn 0;\n}\n"
)

RC_C = (
    "/* fixture: fragments copied from trunk/user/rc/rc.c */\n"
    "#include <string.h>\n"
    "#include <rstats.h>\n"
    "\n"
    '#include "rc.h"\n'
    '#include "gpio_pins.h"\n'
    '#include "switch.h"\n'
    "#include <ralink_priv.h>\n"
    "#include <gpioutils.h>\n"
    "\n"
    "extern struct nvram_pair router_defaults[];\n"
    "\n"
    "static int\n"
    "nvram_restore_defaults(void)\n"
    "{\n"
    "\tint i_offset = get_wired_mac_e2p_offset(0) + 4;\n"
    "\treturn i_offset;\n"
    "}\n"
    "\n"
    "void\n"
    "init_router(void)\n"
    "{\n"
    "\tint nvram_need_commit;\n"
    "\n"
    "\tnvram_need_commit = nvram_restore_defaults();\n"
    "\n"
    "\tget_eeprom_params();\n"
    "\n"
    "\tnvram_convert_misc_values();\n"
    "\n"
    "\tmount_rwfs_partition();\n"
    "\n"
    "\tinit_bridge(0);\n"
    "}\n"
)

CHECKS = [
    ("ralink.c", r"get_wired_mac_is_single", "BOARD_RM2100) || defined (BOARD_RE_CP_02)", False),
    ("ralink.c", r"get_wired_mac_e2p_offset", "return (is_wan) ? 0xe006 : 0xe000;", True),
    ("ralink.c", r"ng_rm2100_mac_fixup", "void ng_rm2100_mac_fixup(void)", True),
    ("rc.c", r"init_router", "\tng_rm2100_mac_fixup();", True),
]


def run(root, cwd=None, script=PATCH):
    # дочернему процессу задаём UTF-8, иначе на Windows он пишет в кодировке консоли
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    return subprocess.run([sys.executable, script, root], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", env=env, cwd=cwd)


def make_tree(root):
    rc_dir = os.path.join(root, "trunk", "user", "rc")
    os.makedirs(rc_dir)
    for name, text in (("ralink.c", RALINK), ("rc.c", RC_C)):
        with open(os.path.join(rc_dir, name), "w", encoding="utf-8", newline="") as f:
            f.write(text)
    return rc_dir


def check_detect_root(tmp, fails):
    """Скрипт лежит в <дерево>/tools/ng-port и запущен с неверным путём padavan-4.4."""
    tree = os.path.join(tmp, "tree2")
    rc_dir = make_tree(tree)

    ng_port = os.path.join(tree, "tools", "ng-port")
    os.makedirs(ng_port)
    script = os.path.join(ng_port, "port-rm2100-mac.py")
    shutil.copyfile(PATCH, script)

    r = run("padavan-4.4", cwd=ng_port, script=script)
    if r.returncode != 0:
        fails.append("автоопределение дерева: запуск упал: %s" % ((r.stderr or "") + (r.stdout or "")).strip())
        return
    if ("дерево: %s" % os.path.abspath(tree).replace("\\", "/")) not in r.stdout.replace("\\", "/"):
        fails.append("автоопределение дерева: найден не тот корень:\n%s" % r.stdout.strip())
    if "сделано" not in r.stdout:
        fails.append("автоопределение дерева: правки не применились:\n%s" % r.stdout.strip())
    with open(os.path.join(rc_dir, "ralink.c"), encoding="utf-8", newline="") as f:
        if "return (is_wan) ? 0xe006 : 0xe000;" not in f.read():
            fails.append("автоопределение дерева: ralink.c не пропатчен")


def main():
    # каталог рядом со скриптом: во временном каталоге песочницы запись может быть запрещена
    tmp = os.path.join(HERE, "_selftest")
    shutil.rmtree(tmp, ignore_errors=True)
    fails = []

    try:
        tree = os.path.join(tmp, "tree1")
        rc_dir = make_tree(tree)

        r1 = run(tree)
        if r1.returncode != 0:
            fails.append("первый запуск завершился с ошибкой: %s" % (r1.stderr or "").strip())
        if "НЕ НАЙДЕНО" in r1.stdout or "НЕТ ФАЙЛА" in r1.stdout:
            fails.append("первый запуск: есть НЕ НАЙДЕНО/НЕТ ФАЙЛА:\n%s" % r1.stdout.strip())

        texts = {}
        for name in ("ralink.c", "rc.c"):
            with open(os.path.join(rc_dir, name), encoding="utf-8", newline="") as f:
                texts[name] = f.read()

        # 1. RM2100 убран из списка single-MAC
        m = re.search(r"#if[^\n]*\n\treturn 1;\n#else", texts["ralink.c"])
        if not m or "BOARD_RM2100" in m.group(0):
            fails.append("get_wired_mac_is_single(): BOARD_RM2100 не убран")
        if "defined (BOARD_T6M)" not in texts["ralink.c"]:
            fails.append("get_wired_mac_is_single(): повреждён список плат")

        # 2-4. остальные правки
        for fname, _, needle, must in CHECKS[1:]:
            if needle not in texts[fname]:
                fails.append("%s: нет «%s»" % (fname, needle))

        # NEWIFI остался на 0xe006
        if not re.search(r"#elif defined \(BOARD_NEWIFI\)\n\treturn 0xe006;", texts["ralink.c"]):
            fails.append("ralink.c: ветка BOARD_NEWIFI потеряна или изменена")

        # вызов стоит после nvram_convert_misc_values()
        rc = texts["rc.c"]
        pos_conv = rc.find("\tnvram_convert_misc_values();")
        pos_call = rc.find("\tng_rm2100_mac_fixup();")
        if pos_conv < 0 or pos_call < pos_conv:
            fails.append("rc.c: вызов ng_rm2100_mac_fixup() не после nvram_convert_misc_values()")

        # C без не-ASCII
        for name, text in texts.items():
            if re.search(r"[^\x00-\x7f]", text):
                fails.append("%s: в сгенерированном C есть не-ASCII символы" % name)

        # идемпотентность
        before = dict(texts)
        r2 = run(tree)
        if r2.returncode != 0:
            fails.append("повторный запуск упал: %s" % (r2.stderr or "").strip())
        if "сделано" in r2.stdout:
            fails.append("повторный запуск что-то изменил:\n%s" % r2.stdout.strip())
        for name in ("ralink.c", "rc.c"):
            with open(os.path.join(rc_dir, name), encoding="utf-8", newline="") as f:
                if f.read() != before[name]:
                    fails.append("%s: файл изменился при повторном запуске" % name)

        # автоопределение корня, когда скрипт зовут из tools/ng-port с неверным путём
        check_detect_root(tmp, fails)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    if fails:
        print("FAIL")
        for f in fails:
            print("  -", f)
        return 1

    print("PASS: все 4 правки применяются, повторный запуск ничего не меняет, "
          "дерево находится при запуске из tools/ng-port с неверным путём")
    return 0


if __name__ == "__main__":
    sys.exit(main())
