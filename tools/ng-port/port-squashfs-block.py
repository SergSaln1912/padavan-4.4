#!/usr/bin/env python3
"""
RM2100: блок squashfs 1M -> 128K (правило 36).

  python3 port-squashfs-block.py [путь_к_padavan-4.4]

Путь необязателен: дерево ищется от текущего каталога и от каталога скрипта.
Повторный запуск безопасен. Другой размер: NG_SQUASHFS_BLOCK=256K python3 ...

Что меняется: в trunk/vendors/Ralink/Makefile строка сборки образа
  $(ROOTDIR)/tools/mksquashfs_xz/mksquashfs $(ROMFSDIR) $(RAMDISK) ... -b 1M
получает -b 128K. Больше ничего не трогается.

Зачем: squashfs при монтировании держит в памяти кэши и словари декомпрессора,
размер которых пропорционален блоку (по одному на процессор; на MT7621 их 4).
При блоке 1 МБ это около 10 МБ ОЗУ постоянно, при 128 КБ - около 1,5 МБ.
Плата: образ сжимается хуже (вырастет на несколько сотен КБ).
"""
import os, re, subprocess, sys

MARK = os.path.join("trunk", "user", "rc", "ralink.c")
CONFIG = os.path.join("trunk", "vendors", "Ralink", "Makefile")
BLOCK = os.environ.get("NG_SQUASHFS_BLOCK", "128K")

START = sys.argv[1] if len(sys.argv) > 1 else os.getcwd()


def find_repo(start):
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
    print("\nУкажите путь явно: python3 %s ~/prometeus/update/padavan-4.4"
          % os.path.basename(__file__))
    sys.exit(1)


REPO = find_repo(START)
print("дерево: %s" % REPO)

if not re.match(r"^\d+[KMG]$", BLOCK):
    print("НЕВЕРНЫЙ РАЗМЕР БЛОКА: %r (ожидается вида 128K, 256K, 1M)" % BLOCK)
    sys.exit(1)


def rd(p):
    with open(p, encoding="utf-8", errors="surrogateescape", newline="") as f:
        return f.read()


def wr(p, s):
    with open(p, "w", encoding="utf-8", errors="surrogateescape", newline="") as f:
        f.write(s)


def patch_block():
    p = os.path.join(REPO, CONFIG)
    if not os.path.exists(p):
        print("НЕТ ФАЙЛА    %s" % p)
        return

    raw = rd(p)
    crlf = "\r\n" in raw
    s = raw.replace("\r\n", "\n")

    line_re = re.compile(r"^([ \t]*\$\(ROOTDIR\)/tools/mksquashfs_xz/mksquashfs[^\n]*?)-b[ \t]+(\S+)([ \t]*)$",
                         re.M)
    m = line_re.search(s)
    if not m:
        print("НЕ НАЙДЕНО   %s: строка mksquashfs с ключом -b" % CONFIG)
        return

    cur = m.group(2)
    if cur == BLOCK:
        print("уже есть     блок squashfs: -b %s" % BLOCK)
        return

    new_line = m.group(1) + "-b " + BLOCK + m.group(3)
    s = s[:m.start()] + new_line + s[m.end():]
    wr(p, s.replace("\n", "\r\n") if crlf else s)
    print("сделано      блок squashfs: -b %s -> -b %s" % (cur, BLOCK))


def git_reminder():
    if not os.path.isdir(os.path.join(REPO, ".git")):
        return
    files = [CONFIG]
    try:
        r = subprocess.run(["git", "-C", REPO, "status", "--porcelain", "--"] + files,
                           capture_output=True, text=True, timeout=20)
        head = subprocess.run(["git", "-C", REPO, "rev-parse", "--short=7", "HEAD"],
                              capture_output=True, text=True, timeout=20).stdout.strip()
    except Exception:
        return

    dirty = [l for l in r.stdout.splitlines() if l.strip()]
    if dirty:
        print("ВНИМАНИЕ: правка не закоммичена, версия образа возьмётся из git HEAD%s." % ((" (%s)" % head) if head else ""))
        print("           Перед сборкой: git add %s && git commit -m \"...\"" % " ".join(files))
    else:
        print("git: правка закоммичена%s" % ((" (HEAD %s)" % head) if head else ""))


patch_block()
git_reminder()

print("""
Что ожидать после сборки и прошивки:

  free            # до и после, при одинаковом наборе включённых сервисов
  cat /proc/meminfo | grep -E "MemTotal|MemFree|Slab"

Ожидается рост свободной памяти на 8-10 МБ (на MT7621 четыре процессора: кэш чтения
и словари xz масштабируются блоком). Образ при этом станет больше - блоки 128 КБ
сжимаются хуже 1 МБ.

Проверить блок в готовом образе: python3 check-squashfs-block.py <файл.trx>
(должно быть 131072 байт). Раздел firmware на RM2100 - 20 МБ, места хватает.
Вернуть как было: NG_SQUASHFS_BLOCK=1M python3 port-squashfs-block.py, затем пересборка.
""")
