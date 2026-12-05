#!/usr/bin/env python3
"""
RM2100: DFS для 5 ГГц (правило 39).

  python3 port-dfs.py [путь_к_padavan-4.4]

Путь необязателен: дерево ищется от текущего каталога и от каталога скрипта.
Повторный запуск безопасен.

Что не так: в trunk/user/rc/ralink.c при генерации iNIC_ap.dat жёстко пишется
  IEEE80211H=0 и DfsEnable=0
поэтому каналы 52-64 и 132-140 (DFS) не работают, хотя RU-набор их предлагает.

Что делает скрипт:
  1. На 5 ГГц пишет IEEE80211H=1 и DfsEnable=1, на 2,4 ГГц оставляет 0.
  2. Убирает из автовыбора каналы из списка NG_AUTO_SKIP (по умолчанию
     расширенные: 52,56,60,64,132,136,140). Вручную они остаются доступны.
     Если клиенты не работают и на 149-165, задать:
       NG_AUTO_SKIP="52,56,60,64,100,104,108,112,116,120,124,128,132,136,140,149,153,157,161,165"
     тогда автовыбор останется только на 36-48.

Управление — nvram `wl_dfs_enable` (по умолчанию 1 = включено,
`nvram set wl_dfs_enable=0` выключает DFS без пересборки; список исключений
автовыбора при этом не меняется).

Важно: DfsIndoor/DfsOutdoor/RDRegion скрипт не меняет (RDRegion остаётся FCC).
Если каналы появятся, но AP не поднимется, следующими крутилками будут
DfsIndoor и RDRegion — это отдельное изменение.
"""
import os, re, subprocess, sys

MARK = os.path.join("trunk", "user", "rc", "ralink.c")
START = sys.argv[1] if len(sys.argv) > 1 else os.getcwd()

# DFS включён, пока переменная явно не равна "0": отсутствие/пустое значение
# (например, после сброса) даёт 1, а не 0 — nvram_safe_get_int здесь ненадёжен.
DFS_EXPR = '(is_aband) ? nvram_invmatch("wl_dfs_enable", "0") : 0'
TAG = "/* ng-port: rm2100 dfs */"
TAG_AUTO = "/* ng-port: rm2100 dfs auto skip */"

# Какие каналы 5 ГГц не отдавать автовыбору. По умолчанию — расширенные (DFS):
# 52-64 и 132-140. Если клиенты не поддерживают и 149-165, задать, например:
#   NG_AUTO_SKIP="52,56,60,64,100,104,108,112,116,120,124,128,132,136,140,149,153,157,161,165"
# тогда автовыбор останется только на 36-48. Вручную каналы доступны всегда.
AUTO_SKIP = [int(x) for x in
             os.environ.get("NG_AUTO_SKIP", "52,56,60,64,132,136,140").replace(";", ",").split(",")
             if x.strip()]


def auto_list_line():
    fmt = ";".join(["%d"] * len(AUTO_SKIP))
    args = ", ".join(str(c) for c in AUTO_SKIP)
    return 'sprintf(list, "%s", %s);\t%s' % (fmt, args, TAG_AUTO)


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
    print("\nУкажите путь явно: python3 %s ~/prometeus/update/padavan-4.4" % os.path.basename(__file__))
    sys.exit(1)


REPO = find_repo(START)
print("дерево: %s" % REPO)

P = os.path.join(REPO, MARK)
if not os.path.exists(P):
    print("НЕТ ФАЙЛА    %s" % P)
    sys.exit(1)

raw = open(P, encoding="utf-8", errors="surrogateescape", newline="").read()
CRLF = "\r\n" in raw
s = raw.replace("\r\n", "\n")
changed = False

# 1. IEEE80211H
if TAG in s and "IEEE80211H" in s.split(TAG)[0][-200:]:
    print("уже есть     ralink.c: IEEE80211H")
else:
    pat = r'([ \t]*)fprintf\(fp, "IEEE80211H=%d\\n", 0\);\n'
    if re.search(pat, s):
        s = re.sub(pat, lambda m: '%sfprintf(fp, "IEEE80211H=%%d\\n", %s);\t%s\n'
                   % (m.group(1), DFS_EXPR, TAG), s, count=1)
        changed = True
        print("сделано      ralink.c: IEEE80211H = 1 на 5 ГГц")
    else:
        print("НЕ НАЙДЕНО   ralink.c: fprintf IEEE80211H=0")

# 2. DfsEnable
pat2 = r'([ \t]*)fprintf\(fp, "DfsEnable=%d\\n", 0\);\n'
if re.search(pat2, s):
    s = re.sub(pat2, lambda m: '%sfprintf(fp, "DfsEnable=%%d\\n", %s);\t%s\n'
               % (m.group(1), DFS_EXPR, TAG), s, count=1)
    changed = True
    print("сделано      ralink.c: DfsEnable = 1 на 5 ГГц")
elif 'DfsEnable=%d\\n", (is_aband)' in s:
    print("уже есть     ralink.c: DfsEnable")
else:
    print("НЕ НАЙДЕНО   ralink.c: fprintf DfsEnable=0")

# 3. AutoChannelSkipList: каналы из AUTO_SKIP не участвуют в автовыборе.
#    По умолчанию это расширенные (DFS) 52-64 и 132-140: вручную они доступны,
#    но в авторежиме CAC делает подъём AP непредсказуемым, а клиенты со своим
#    региональным набором на таких каналах могут просто не работать.
DESIRED_AUTO = auto_list_line()
if DESIRED_AUTO in s:
    print("уже есть     ralink.c: AutoChannelSkipList (%s)" % ",".join(str(c) for c in AUTO_SKIP))
else:
    m3 = re.search(r'([ \t]*)//AutoChannelSkipList\n(.*?)([ \t]*fprintf\(fp, "AutoChannelSkipList=%s\\n", list\);\n)',
                   s, re.S)
    if m3:
        body = ('%sif (!is_aband)\n'
                '%s\tsprintf(list, "%%d", 14);\n'
                '%selse\n'
                '%s\t%s\n'
                % (m3.group(1), m3.group(1), m3.group(1), m3.group(1), DESIRED_AUTO))
        s = s[:m3.start(2)] + body + s[m3.end(2):]
        changed = True
        print("сделано      ralink.c: автовыбор исключает каналы %s" % ",".join(str(c) for c in AUTO_SKIP))
    else:
        print("НЕ НАЙДЕНО   ralink.c: блок AutoChannelSkipList")

# 4. Миграция с первой версии правила (nvram_safe_get_int возвращал 0,
#    когда переменной нет, и DFS молча оставался выключенным)
OLD_EXPR = 'nvram_safe_get_int("wl_dfs_enable", 1, 0, 1)'
NEW_EXPR = 'nvram_invmatch("wl_dfs_enable", "0")'
if OLD_EXPR in s:
    n = s.count(OLD_EXPR)
    s = s.replace(OLD_EXPR, NEW_EXPR)
    changed = True
    print("миграция     ralink.c: %d выражение(й) nvram_safe_get_int -> nvram_invmatch" % n)

if changed:
    open(P, "w", encoding="utf-8", errors="surrogateescape", newline="").write(
        s.replace("\n", "\r\n") if CRLF else s)

# 5. git-напоминание
if os.path.isdir(os.path.join(REPO, ".git")):
    try:
        st = subprocess.run(["git", "-C", REPO, "status", "--porcelain", "--", MARK],
                            capture_output=True, text=True, timeout=20).stdout
        head = subprocess.run(["git", "-C", REPO, "rev-parse", "--short=7", "HEAD"],
                              capture_output=True, text=True, timeout=20).stdout.strip()
        if st.strip():
            print("ВНИМАНИЕ: правка не закоммичена, версия образа возьмётся из git HEAD%s." % ((" (%s)" % head) if head else ""))
            print("           Перед сборкой: git add %s && git commit -m \"...\"" % MARK)
        else:
            print("git: правка закоммичена%s" % ((" (HEAD %s)" % head) if head else ""))
    except Exception:
        pass

print("""
Проверка после прошивки (настройки Wi-Fi применить заново, чтобы .dat пересоздался):

  grep -E "IEEE80211H|DfsEnable|AutoChannelSkipList" /etc/Wireless/iNIC/iNIC_ap.dat
      ожидается IEEE80211H=1, DfsEnable=1 и AutoChannelSkipList=52;56;60;64;132;136;140
      (расширенные каналы исключены из автовыбора)
  grep -E "IEEE80211H|DfsEnable" /etc/Wireless/RT2860/RT2860AP.dat
      ожидается 0/0 (2,4 ГГц)

  Вручную канал 52 / 100 / 132 выбрать можно и на странице Wi-Fi: при старте AP
  на DFS-канале около минуты идёт CAC, затем AP поднимается.

Выключить DFS без пересборки: nvram set wl_dfs_enable=0 && nvram commit, затем
применить настройки Wi-Fi. Включить обратно: wl_dfs_enable=1.
""")
