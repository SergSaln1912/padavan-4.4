#!/usr/bin/env python3
"""RM2100: вкладка ZeroTier в «Сервисах» (правило 46).

  python3 port-zerotier-tab.py [путь_к_padavan-4.4]

В state.js вкладка 16 выбирается по цепочке if/else-if, где AliDDNS идёт раньше
ZeroTier. Если в образе есть aliddns, ветка ZeroTier не выполняется и страницы
не видно. Скрипт добавляет ZeroTier второй вкладкой к той же группе.
"""
import glob, io, os, sys

pos = [x for x in sys.argv[1:] if not x.startswith("--")]
ARG = pos[0] if pos else os.getcwd()
BLOCK = '''if (found_app_zerotier() && tablink[16] && tablink[16][1] != "Advanced_zerotier.asp") {
	tabtitle[16].push("ZeroTier");
	tablink[16].push("Advanced_zerotier.asp");
}

'''
MARK = "tablink[16][1] != \"Advanced_zerotier.asp\""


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
        if glob.glob(os.path.join(c, "trunk", "user", "www", "*", "state.js")):
            return c
    return None


repo = find_repo(ARG)
if not repo:
    print("не найден state.js")
    sys.exit(1)
print("дерево: %s" % repo)

files = sorted(glob.glob(os.path.join(repo, "trunk", "user", "www", "*", "state.js")))
done = 0
for p in files:
    s = io.open(p, encoding="utf-8", errors="surrogateescape", newline="").read()
    if MARK in s:
        continue
    i = s.find("if (found_app_aldriver()){")
    if i < 0:
        print("  нет якоря: %s" % os.path.basename(os.path.dirname(p)))
        continue
    s = s[:i] + BLOCK + s[i:]
    io.open(p, "w", encoding="utf-8", errors="surrogateescape", newline="").write(s)
    done += 1
    print("  добавлено: %s" % os.path.relpath(p, repo))
print("файлов изменено: %d из %d" % (done, len(files)))
print("""
Дальше: unset STAGEDIR && make RM2100
На роутере: Сервисы → ZeroTier должна быть отдельной вкладкой рядом с AliDDNS.
""")
