#!/usr/bin/env python3
"""RM2100: включение ZeroTier во всех конфигах плат (правило 45).

  python3 port-zerotier.py [путь_к_padavan-4.4] [--only RM2100]

Добавляет CONFIG_FIRMWARE_INCLUDE_ZEROTIER=y в каждый trunk/configs/templates/*.config
(или только в указанные через --only). Компонент готов: статический mipsel-бинарник
ZeroTierOne-1.14.0 и zerotier.sh (идентичность в /etc/storage/zerotier-one).
Идемпотентно.
"""
import glob, io, os, re, sys

pos = [x for x in sys.argv[1:] if not x.startswith("--")]
ONLY = None
if "--only" in sys.argv:
    i = sys.argv.index("--only")
    ONLY = sys.argv[i + 1] if len(sys.argv) > i + 1 else None
    pos = [x for x in pos if x != ONLY]
ARG = pos[0] if pos else os.getcwd()


def find_repo(start):
    cands = []
    for root in (os.path.abspath(start), os.path.dirname(os.path.abspath(__file__))):
        cur = root
        for _ in range(8):
            if cur not in cands:
                cands.append(cur)
            p = os.path.dirname(cur)
            if p == cur:
                break
            cur = p
    for c in cands:
        if glob.glob(os.path.join(c, "trunk", "configs", "templates", "*.config")):
            return c
    return None


repo = find_repo(ARG)
if not repo:
    print("не найдены trunk/configs/templates/*.config")
    sys.exit(1)
print("дерево: %s" % repo)

files = sorted(glob.glob(os.path.join(repo, "trunk", "configs", "templates", "*.config")))
if ONLY:
    files = [f for f in files if os.path.basename(f).startswith(ONLY)]

done = have = 0
for p in files:
    s = io.open(p, encoding="utf-8", errors="surrogateescape", newline="").read()
    if re.search(r"(?m)^CONFIG_FIRMWARE_INCLUDE_ZEROTIER=y\s*$", s):
        have += 1
        continue
    nl = "\r\n" if "\r\n" in s else "\n"
    line = "CONFIG_FIRMWARE_INCLUDE_ZEROTIER=y"
    m = re.search(r"(?m)^(#\s*)?CONFIG_FIRMWARE_INCLUDE_ZAPRET\b.*$", s)
    if m:
        s = s[:m.end()] + nl + line + s[m.end():]
    else:
        if not s.endswith(nl):
            s += nl
        s += line + nl
    io.open(p, "w", encoding="utf-8", errors="surrogateescape", newline="").write(s)
    done += 1

print("файлов: %d, добавлено: %d, уже было: %d" % (len(files), done, have))
d = os.path.join(repo, "trunk", "user", "zerotier")
for f in ("Makefile", "zerotier.sh", "ZeroTierOne-1.14.0"):
    print("  %-22s %s" % (f, "есть" if os.path.exists(os.path.join(d, f)) else "НЕТ"))
print("""
Дальше:

  unset STAGEDIR
  make RM2100 2>&1 | tee build.log

Бинарник статический mipsel — подходит всем платам padavan-4.4 (все MIPS).
На роутере: zerotier-one -v && zerotier-cli info
""")
