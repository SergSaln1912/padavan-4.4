#!/usr/bin/env python3
"""
RM2100: исправление MAC-адресов LAN/WAN (правило 37).

  python3 port-rm2100-mac.py <путь_к_padavan-4.4>
  python3 port-rm2100-mac.py            # путь не нужен: дерево ищется от текущего
                                        # каталога и от места, где лежит скрипт

Запускать после port-build-fixes.py (порядок с другими скриптами не важен).
Повторный запуск безопасен.

Что не так: в trunk/user/rc/ralink.c для платы RM2100 оба адреса (LAN и WAN)
читались с одного смещения 0xE006, а WAN получался как LAN|0x03.
На RM2100 0xE006 — это заводской WAN (MAC с наклейки), поэтому в прошивке
LAN получал WAN-адрес, а WAN — адрес 5-ГГц радио (последний бит + 0x03).

Что делает скрипт:
  1. get_wired_mac_is_single(): убирает BOARD_RM2100 из списка плат с одним
     проводным MAC (WAN|0x03 больше не применяется).
  2. get_wired_mac_e2p_offset(): для RM2100 LAN = 0xE000, WAN = 0xE006.
  3. Добавляет в ralink.c функцию ng_rm2100_mac_fixup(): исправляет уже
     записанные в nvram неверные lan_hwaddr/wan_hwaddr (однократно).
  4. Вызывает её из init_router() после nvram_convert_misc_values().
"""
import os, re, subprocess, sys

MARK = os.path.join("trunk", "user", "rc", "ralink.c")

# путь необязателен: без него ищем дерево от текущего каталога и от каталога скрипта
START = sys.argv[1] if len(sys.argv) > 1 else os.getcwd()


def find_repo(start):
    """Ищет корень дерева padavan-4.4 по наличию trunk/user/rc/ralink.c.

    Проверяет сам путь, затем его родителей, затем каталог скрипта и его
    родителей - поэтому скрипт можно звать и из tools/ng-port, и из корня
    дерева, и из любого подкаталога.
    """
    cands = []

    def add(p):
        p = os.path.abspath(p)
        if p not in cands:
            cands.append(p)

    def walk_up(p):
        cur = os.path.abspath(p)
        for _ in range(8):
            add(cur)
            parent = os.path.dirname(cur)
            if parent == cur:
                break
            cur = parent

    walk_up(start)
    walk_up(os.path.dirname(os.path.abspath(__file__)))

    for c in cands:
        if os.path.exists(os.path.join(c, MARK)):
            return c

    print("дерево padavan-4.4 не найдено. Проверены каталоги:")
    for c in cands:
        print("  %s" % os.path.join(c, MARK))
    print("\nУкажите путь к дереву явно, например:")
    print("  python3 %s ../..            # если скрипт лежит в padavan-4.4/tools/ng-port"
          % os.path.basename(__file__))
    print("  python3 %s ~/prometeus/update/padavan-4.4" % os.path.basename(__file__))
    sys.exit(1)


REPO = find_repo(START)
print("дерево: %s" % REPO)


def rd(p):
    with open(p, encoding="utf-8", errors="surrogateescape", newline="") as f:
        return f.read()


def wr(p, s):
    with open(p, "w", encoding="utf-8", errors="surrogateescape", newline="") as f:
        f.write(s)


def path(rel):
    p = os.path.join(REPO, rel)
    if not os.path.exists(p):
        print("НЕТ ФАЙЛА    %s" % p)
        return None
    return p


FIXUP_FUNC = '''
#if defined (BOARD_RM2100)
/* ng-port: rm2100 mac
 * Before this fix both LAN and WAN were read from offset 0xE006 (factory WAN)
 * and WAN was built as LAN|0x03, i.e. it took the 5GHz radio MAC. Now each
 * address comes from its own cell: LAN = 0xE000, WAN = 0xE006.
 * Wrong values written by the old code are corrected once (nvram ng_rm2100_mac). */
void ng_rm2100_mac_fixup(void)
{
	unsigned char lan[6], wan[6], wan3[6], zero[6];
	char s_lan[18], s_wan[18], s_wan3[18];
	int old_bug;

	memset(zero, 0, sizeof(zero));

	if (flash_mtd_read(MTD_PART_NAME_FACTORY, 0xe000, lan, ETHER_ADDR_LEN) < 0)
		return;
	if (flash_mtd_read(MTD_PART_NAME_FACTORY, 0xe006, wan, ETHER_ADDR_LEN) < 0)
		return;

	/* no factory addresses - do not touch anything */
	if (!memcmp(lan, zero, sizeof(lan)) || !memcmp(wan, zero, sizeof(wan)))
		return;
	if ((lan[0] == 0xff && lan[1] == 0xff) || (wan[0] == 0xff && wan[1] == 0xff))
		return;

	memcpy(wan3, wan, sizeof(wan3));
	wan3[5] |= 0x03;

	ether_etoa(lan, s_lan);
	ether_etoa(wan, s_wan);
	ether_etoa(wan3, s_wan3);

	/* same address in both cells - unexpected layout, leave it alone */
	if (!strcasecmp(s_lan, s_wan))
		return;

	old_bug = (!strcasecmp(nvram_safe_get("lan_hwaddr"), s_wan) ||
		   !strcasecmp(nvram_safe_get("wan_hwaddr"), s_wan3));
	if (!old_bug)
		return;	/* values were not produced by the old code - user choice */

	nvram_set("lan_hwaddr", s_lan);
	nvram_set("wan_hwaddr", s_wan);

	if (!nvram_match("ng_rm2100_mac", "1")) {
		nvram_set("ng_rm2100_mac", "1");
		nvram_commit();
	}

	logmessage(LOGNAME, "RM2100: MAC fixed (LAN %s, WAN %s)", s_lan, s_wan);
}
#endif
'''


def fix_is_single():
    p = path("trunk/user/rc/ralink.c")
    if not p:
        return
    raw = rd(p)
    crlf = "\r\n" in raw
    s = raw.replace("\r\n", "\n")

    m = re.search(r'(inline int\nget_wired_mac_is_single\(void\)\n\{\n)(#if[^\n]*BOARD_N14U[^\n]*\n)', s)
    if not m:
        print("НЕ НАЙДЕНО   ralink.c: get_wired_mac_is_single()")
        return
    line = m.group(2)
    if "BOARD_RM2100" not in line:
        print("уже есть     ralink.c: get_wired_mac_is_single() без RM2100")
        return
    new_line = line.replace(" || defined (BOARD_RM2100)", "").replace("defined (BOARD_RM2100) || ", "")
    if "BOARD_RM2100" in new_line:
        print("НЕ НАЙДЕНО   ralink.c: BOARD_RM2100 в неожиданном виде: %s" % line.strip())
        return
    s = s[:m.start(2)] + new_line + s[m.end(2):]
    wr(p, s.replace("\n", "\r\n") if crlf else s)
    print("сделано      ralink.c: get_wired_mac_is_single() - RM2100 убран (WAN больше не LAN|0x03)")


def fix_offset():
    p = path("trunk/user/rc/ralink.c")
    if not p:
        return
    raw = rd(p)
    crlf = "\r\n" in raw
    s = raw.replace("\r\n", "\n")

    if "return (is_wan) ? 0xe006 : 0xe000;" in s:
        print("уже есть     ralink.c: get_wired_mac_e2p_offset() для RM2100")
        return

    m = re.search(r'^#elif defined \(BOARD_RM2100\) \|\| defined \(BOARD_NEWIFI\)[ \t]*\n[ \t]*return 0xe006;[ \t]*\n',
                  s, re.M)
    if not m:
        print("НЕ НАЙДЕНО   ralink.c: ветка BOARD_RM2100 || BOARD_NEWIFI в get_wired_mac_e2p_offset()")
        return
    new = ("#elif defined (BOARD_RM2100)\n"
           "\treturn (is_wan) ? 0xe006 : 0xe000;\t/* ng-port: rm2100 mac - LAN 0xE000, WAN 0xE006 */\n"
           "#elif defined (BOARD_NEWIFI)\n"
           "\treturn 0xe006;\n")
    s = s[:m.start()] + new + s[m.end():]
    wr(p, s.replace("\n", "\r\n") if crlf else s)
    print("сделано      ralink.c: get_wired_mac_e2p_offset() - RM2100: LAN 0xE000, WAN 0xE006")


def add_fixup_func():
    p = path("trunk/user/rc/ralink.c")
    if not p:
        return
    raw = rd(p)
    crlf = "\r\n" in raw
    s = raw.replace("\r\n", "\n")

    if "ng_rm2100_mac_fixup" in s:
        print("уже есть     ralink.c: ng_rm2100_mac_fixup()")
        return
    if "flash_mtd.h" not in s or "rc.h" not in s:
        print("ВНИМАНИЕ     ralink.c: нет flash_mtd.h/rc.h - функция добавлена, но проверьте сборку")
    if not s.endswith("\n"):
        s += "\n"
    s += FIXUP_FUNC
    wr(p, s.replace("\n", "\r\n") if crlf else s)
    print("сделано      ralink.c: добавлена ng_rm2100_mac_fixup()")


def call_fixup():
    p = path("trunk/user/rc/rc.c")
    if not p:
        return
    raw = rd(p)
    crlf = "\r\n" in raw
    s = raw.replace("\r\n", "\n")

    if "ng_rm2100_mac_fixup" in s:
        print("уже есть     rc.c: вызов ng_rm2100_mac_fixup()")
        return

    # 1. прототип после блока include
    proto = ("#include <gpioutils.h>\n")
    if proto not in s:
        print("НЕ НАЙДЕНО   rc.c: #include <gpioutils.h>")
        return
    s = s.replace(proto,
                  proto + "\n#if defined (BOARD_RM2100)\n"
                          "void ng_rm2100_mac_fixup(void);\t/* ng-port: rm2100 mac */\n"
                          "#endif\n", 1)

    # 2. вызов после nvram_convert_misc_values() в init_router()
    anchor = "\tnvram_convert_misc_values();\n"
    if anchor not in s:
        print("НЕ НАЙДЕНО   rc.c: nvram_convert_misc_values() в init_router()")
        return
    s = s.replace(anchor,
                  anchor + "\n#if defined (BOARD_RM2100)\n"
                           "\tng_rm2100_mac_fixup();\t/* ng-port: rm2100 mac */\n"
                           "#endif\n", 1)

    wr(p, s.replace("\n", "\r\n") if crlf else s)
    print("сделано      rc.c: вызов ng_rm2100_mac_fixup() в init_router()")


def git_reminder():
    """Версия и имя образа берутся из git HEAD: незакоммиченные правки в них не попадут."""
    if not os.path.isdir(os.path.join(REPO, ".git")):
        return
    files = ["trunk/user/rc/ralink.c", "trunk/user/rc/rc.c"]
    try:
        r = subprocess.run(["git", "-C", REPO, "status", "--porcelain", "--"] + files,
                           capture_output=True, text=True, timeout=20)
    except Exception:
        return

    head = ""
    try:
        head = subprocess.run(["git", "-C", REPO, "rev-parse", "--short=7", "HEAD"],
                              capture_output=True, text=True, timeout=20).stdout.strip()
    except Exception:
        pass

    dirty = [l for l in r.stdout.splitlines() if l.strip()]
    if dirty:
        print("ВНИМАНИЕ: правки MAC не закоммичены, а версия образа берётся из git HEAD%s." % ((" (%s)" % head) if head else ""))
        print("           Сборка сейчас даст образ с прежним именем и той же версией - не отличить от прошлого.")
        print("           Перед сборкой: git add %s && git commit -m \"...\"" % " ".join(files))
        for l in dirty:
            print("           " + l)
    else:
        print("git: правки закоммичены%s - версия образа обновится" % ((" (HEAD %s)" % head) if head else ""))


fix_is_single()
fix_offset()
add_fixup_func()
call_fixup()
git_reminder()

print("""
Проверка после сборки и прошивки (на роутере):

  nvram get lan_hwaddr   # должен быть LAN из Factory (наклейка MAC+1)
  nvram get wan_hwaddr   # должен совпадать с MAC на наклейке
  for i in eth2 eth3 ra0 rai0 br0; do echo -n "$i "; cat /sys/class/net/$i/address; done

Ожидается: br0 = LAN, eth3 = WAN (наклейка), ra0/rai0 - радио, все адреса разные.
Побочный эффект: суффикс SSID по умолчанию считается от LAN+4 байт, поэтому после
сброса он изменится (было от 0xE00A, станет от 0xE004) - это косметика.
""")
