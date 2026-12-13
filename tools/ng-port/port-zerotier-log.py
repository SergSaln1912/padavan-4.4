#!/usr/bin/env python3
"""RM2100: перевод сообщений zerotier.sh на английский (правило 50).

  python3 port-zerotier-log.py [путь_к_padavan-4.4]

Все logger-сообщения и комментарии в scripts/zerotier.sh на китайском; в syslog
это выглядит нечитаемо. Скрипт заменяет их на английские и проверяет, что
не-ASCII символов не осталось. Идемпотентен.
"""
import io, os, re, sys

ARG = next((a for a in sys.argv[1:] if not a.startswith("--")), os.getcwd())
REL = os.path.join("trunk", "user", "zerotier", "zerotier.sh")

M = [
 ("设备密匙为空,正在生成密匙,请稍后...", "identity is empty, generating a new one, please wait..."),
 ("找到密匙,正在写入文件,请稍后...", "identity found, writing to file, please wait..."),
 ("找到planet,正在写入文件,请稍后...", "planet found, writing to file, please wait..."),
 ("自定义planet文件为空,删除...", "custom planet is empty, removing..."),
 ("自定义planet文件不为空,创建...", "custom planet is not empty, creating..."),
 ("正在启动zerotier", "starting zerotier"),
 ("关闭进程...", "stopping process..."),
 ("搭建ZeroTier的Moon中转服务器，生成moon配置文件", "setting up ZeroTier moon relay, generating moon config"),
 ("生成moon配置文件成功", "moon config generated"),
 ("生成moon配置文件失败", "failed to generate moon config"),
 ("生成签名文件", "generating signed moon file"),
 ("创建moons.d文件夹，并把签名文件移动到文件夹内", "creating moons.d and moving signed file into it"),
 ("moon节点创建完成", "moon node created"),
 ("identity.public不存在", "identity.public not found"),
 ("#创建moon节点", "# create moon node"),
 ("#检查是否合法ip", "# validate IP address"),
 ("#自动获取wanip", "# auto-detect WAN IP"),
 ("#不是ip", "# not an IP"),
 ("#服务器加入moon server", "# add server as moon"),
]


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


repo = find_repo(ARG)
if not repo:
    print("не найден %s" % REL)
    sys.exit(1)
print("дерево: %s" % repo)

p = os.path.join(repo, REL)
s = io.open(p, encoding="utf-8", errors="surrogateescape", newline="").read()
n = 0
for zh, en in M:
    if zh in s:
        s = s.replace(zh, en)
        n += 1
if n:
    io.open(p, "w", encoding="utf-8", errors="surrogateescape", newline="").write(s)
print("строк заменено: %d" % n)

left = re.findall(r"[^\x00-\x7F]", s)
print("не-ASCII осталось: %d" % len(left))
if left:
    for line in s.splitlines():
        if re.search(r"[^\x00-\x7F]", line):
            print("  ! %s" % line.strip()[:100])
print("""
Дальше: sh -n trunk/user/zerotier/zerotier.sh && unset STAGEDIR && make RM2100
""")
