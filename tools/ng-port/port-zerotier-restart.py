#!/usr/bin/env python3
"""RM2100: ZeroTier не поднимается после смены настроек из веб-интерфейса.

  python3 port-zerotier-restart.py [путь_к_padavan-4.4]

При Apply на странице ZeroTier вызывается restart_zerotier(): stop_zerotier()
запускает zerotier.sh stop, а kill_z() внутри скрипта ставит
nvram zerotier_enable=0. После этого start_zerotier() видит 0 и не запускает
службу — ZeroTier остаётся остановленным (в журнале только «stopping
process...», новых «starting zerotier» нет).

Скрипт запоминает zerotier_enable до stop и запускает службу после stop, если
она была включена. kill_z() и семантика ручного ``zerotier.sh stop`` не меняются.
"""
import io, os, sys

REL = os.path.join("trunk", "user", "rc", "services.c")
OLD = '''void restart_zerotier(void){
\tstop_zerotier();
\tstart_zerotier();
}
'''
NEW = '''void restart_zerotier(void){
\t/* ng-port: zerotier restart - keep enable flag across stop/start */
\tint zerotier_enable = nvram_get_int("zerotier_enable");
\tstop_zerotier();
\tif (zerotier_enable == 1)
\t\teval("/usr/bin/zerotier.sh","start");
}
'''


def read(p):
    return io.open(p, encoding="utf-8", errors="surrogateescape", newline="").read()


def write(p, s):
    io.open(p, "w", encoding="utf-8", errors="surrogateescape", newline="").write(s)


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
        if os.path.exists(os.path.join(c, REL)):
            return c
    return None


repo = find_repo(sys.argv[1] if len(sys.argv) > 1 else os.getcwd())
if not repo:
    print("не найден %s" % REL)
    sys.exit(1)
print("дерево: %s" % repo)

p = os.path.join(repo, REL)
s = read(p)
if "zerotier restart - keep enable flag across stop/start" in s:
    print("уже есть     services.c: restart_zerotier сохраняет enable")
elif OLD in s:
    s = s.replace(OLD, NEW, 1)
    write(p, s)
    print("сделано      services.c: restart_zerotier сохраняет enable")
else:
    print("НЕ НАЙДЕНО   services.c: restart_zerotier()")

print("""
Дальше: unset STAGEDIR && make RM2100
На роутере: после «Применить» на странице ZeroTier служба должна остаться запущенной.
""")
