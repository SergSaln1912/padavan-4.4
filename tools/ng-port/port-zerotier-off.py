#!/usr/bin/env python3
"""RM2100/Padavan: отключение ZeroTier в сборке.

  python3 port-zerotier-off.py [путь_к_padavan-4.4] [--only RM2100]

Что делает:
  * CONFIG_FIRMWARE_INCLUDE_ZEROTIER=y -> n в шаблонах плат
    (по умолчанию во всех; --only ограничивает одной/несколькими платами);
  * закрывает #if defined(APP_ZEROTIER) вызов zerotier.sh refresh в
    trunk/user/rc/net_wan.c, чтобы при выключенном флаге rc не пытался
    запускать отсутствующий скрипт;
  * добавляет проверку [ -x /usr/bin/zerotier.sh ] в autostart.sh, чтобы
    старое nvram zerotier_enable=1 не давало ошибок после обновления.

Сами исходники ZeroTier остаются в дереве: их можно вернуть скриптом
port-zerotier.py. Идемпотентно.
"""
import glob, io, os, re, sys

pos = []
ONLY = []
i = 1
while i < len(sys.argv):
    a = sys.argv[i]
    if a == "--only":
        i += 1
        while i < len(sys.argv) and not sys.argv[i].startswith("--"):
            ONLY.append(sys.argv[i])
            i += 1
        continue
    if not a.startswith("--"):
        pos.append(a)
    i += 1
ARG = pos[0] if pos else os.getcwd()

NET_WAN_OLD = '''\tif (nvram_match("zerotier_enable", "1"))
\t\t{doSystem("/usr/bin/zerotier.sh refresh");}
'''
NET_WAN_NEW = '''#if defined(APP_ZEROTIER)
\tif (nvram_match("zerotier_enable", "1"))
\t\t{doSystem("/usr/bin/zerotier.sh refresh");}
#endif
'''
AUTOSTART_OLD = 'if [ $(nvram get zerotier_enable) = 1 ] ; then\n'
AUTOSTART_NEW = 'if [ -x /usr/bin/zerotier.sh ] && [ $(nvram get zerotier_enable) = 1 ] ; then\n'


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


def read(p):
    return io.open(p, encoding="utf-8", errors="surrogateescape", newline="").read()


def write(p, s):
    io.open(p, "w", encoding="utf-8", errors="surrogateescape", newline="").write(s)


repo = find_repo(ARG)
if not repo:
    print("не найдены trunk/configs/templates/*.config")
    sys.exit(1)
print("дерево: %s" % repo)

files = sorted(glob.glob(os.path.join(repo, "trunk", "configs", "templates", "*.config")))
if ONLY:
    names = tuple(n if n.endswith(".config") else n + ".config" for n in ONLY)
    files = [f for f in files if os.path.basename(f) in names]

done = already = 0
for p in files:
    s = read(p)
    if re.search(r"(?m)^CONFIG_FIRMWARE_INCLUDE_ZEROTIER=n\s*$", s):
        already += 1
        continue
    if re.search(r"(?m)^CONFIG_FIRMWARE_INCLUDE_ZEROTIER=y\s*$", s):
        s = re.sub(r"(?m)^CONFIG_FIRMWARE_INCLUDE_ZEROTIER=y\s*$", "CONFIG_FIRMWARE_INCLUDE_ZEROTIER=n", s)
        write(p, s)
        done += 1

print("шаблонов: %d, выключено: %d, уже выключено: %d" % (len(files), done, already))

for rel, old, new, marker in (
    (os.path.join("trunk", "user", "rc", "net_wan.c"), NET_WAN_OLD, NET_WAN_NEW,
     '#if defined(APP_ZEROTIER)\n\tif (nvram_match("zerotier_enable", "1"))'),
    (os.path.join("trunk", "user", "scripts", "autostart.sh"), AUTOSTART_OLD, AUTOSTART_NEW,
     "[ -x /usr/bin/zerotier.sh ]"),
):
    p = os.path.join(repo, rel)
    s = read(p)
    if marker in s:
        print("уже есть     %s" % rel)
    elif old in s:
        s = s.replace(old, new, 1)
        write(p, s)
        print("сделано      %s" % rel)
    else:
        print("НЕ НАЙДЕНО   %s" % rel)

print("""
Дальше:

  unset STAGEDIR
  make RM2100

В образе не будет /usr/bin/zerotier-one, /usr/bin/zerotier.sh и
Advanced_zerotier.asp; пункт меню ZeroTier скрыт (found_app_zerotier=0).
""")
