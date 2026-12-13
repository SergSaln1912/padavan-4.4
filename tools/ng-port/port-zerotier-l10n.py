#!/usr/bin/env python3
"""RM2100: перевод страницы ZeroTier на русский и английский (правило 47).

  python3 port-zerotier-l10n.py [путь_к_padavan-4.4]

Китайский текст зашит в Advanced_zerotier.asp. Скрипт заменяет его метками
<#ZT_...#> и дописывает значения в dict/RU.dict, dict/EN.dict (создаёт), dict/CN.dict.
Идемпотентен.
"""
import io, os, re, sys

ARG = next((a for a in sys.argv[1:] if not a.startswith("--")), os.getcwd())
ASP = os.path.join("trunk", "user", "www", "n56u_ribbon_fixed", "Advanced_zerotier.asp")
DICT = os.path.join("trunk", "user", "www", "dict")

# (китайский текст, метка, русский, английский)
M = [
 ("已禁用", "ZT_disabled", "Отключено", "Disabled"),
 ("已启用", "ZT_enabled", "Включено", "Enabled"),
 ("Zerotier官网", "ZT_site", "Сайт ZeroTier", "ZeroTier website"),
 ("Zerotier是一个开源，跨平台，而且适合内网穿透互联的傻瓜配置虚拟 VPN LAN",
  "ZT_about1", "ZeroTier — открытая кроссплатформенная виртуальная сеть для объединения устройств через интернет.",
  "ZeroTier is an open-source cross-platform virtual network that links devices over the internet."),
 ("新建或者管理网络，并允许客户端接入访问你私人网路（新接入的节点默认不允许访问）",
  "ZT_about2", "Создайте сеть или управляйте ею и разрешите клиентам доступ к вашей частной сети (новые узлы по умолчанию не допускаются).",
  "Create or manage a network and allow clients to reach your private network (new nodes are not allowed by default)."),
 ("启用ZeroTier客户端", "ZT_enable_client", "Включить клиент ZeroTier", "Enable ZeroTier client"),
 ("ZeroTier 客户端 ID", "ZT_client_id", "ID клиента ZeroTier", "ZeroTier client ID"),
 ("允许客户端NAT", "ZT_nat", "Разрешить NAT для клиентов", "Allow client NAT"),
 ("允许Zerotier的拨入客户端访问路由器LAN资源（需要在 Zerotier管理页面设定到LAN网段的路由表）",
  "ZT_nat_hint", "Разрешить входящим клиентам ZeroTier доступ к ресурсам LAN роутера (в панели ZeroTier нужно задать маршрут до подсети LAN).",
  "Allow incoming ZeroTier clients to reach the router LAN (a route to the LAN subnet must be set in the ZeroTier panel)."),
 ("启用ZeroTier Moon服务器", "ZT_moon", "Включить сервер Moon", "Enable ZeroTier Moon server"),
 ("ZeroTier Moon服务器 IP or DomainName", "ZT_moon_addr", "IP или домен сервера Moon", "Moon server IP or hostname"),
 ("如果没有填写，将使用Wan获得的IP；如果填写IP地址，将使用该IP；如果填写域名，将使用域名获得IP（请注意为公网IP）。",
  "ZT_moon_addr_hint", "Если поле пустое, используется IP от провайдера. Можно указать IP или домен (должен резолвиться в публичный адрес).",
  "If empty, the WAN IP is used. An IP or hostname can be given (it must resolve to a public address)."),
 ("ZeroTier Moon服务器 ID", "ZT_moon_id", "ID сервера Moon", "Moon server ID"),
 ("服务器启用后自动生成Moon服务器的ID，在加入Moon时请使用客户端zerotier-cli orbit <该ID> <该ID>。",
  "ZT_moon_id_hint", "ID сервера Moon создаётся автоматически. Для подключения выполните на клиенте: zerotier-cli orbit <ID> <ID>.",
  "The Moon server ID is generated automatically. To join, run on the client: zerotier-cli orbit <ID> <ID>."),
 ("需要访问其它zerotier的内网LAN网段,IP和网关和zerotier后台对应即可(本机的LAN网段不用填进去)",
  "ZT_routes", "Маршруты к другим подсетям LAN в ZeroTier: IP и шлюз должны совпадать с настройками в панели ZeroTier (собственную подсеть LAN указывать не нужно).",
  "Routes to other ZeroTier LAN subnets: IP and gateway must match the ZeroTier panel (your own LAN subnet is not needed)."),
 ("启用", "ZT_col_enable", "Включить", "Enable"),
 ("网关", "ZT_col_gw", "Шлюз", "Gateway"),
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
        if os.path.exists(os.path.join(c, ASP)):
            return c
    return None


repo = find_repo(ARG)
if not repo:
    print("не найден %s" % ASP)
    sys.exit(1)
print("дерево: %s" % repo)

p = os.path.join(repo, ASP)
s = io.open(p, encoding="utf-8", errors="surrogateescape", newline="").read()
changed = 0
for zh, tag, ru, en in M:
    if zh in s:
        s = s.replace(zh, "<#%s#>" % tag)
        changed += 1
if changed:
    io.open(p, "w", encoding="utf-8", errors="surrogateescape", newline="").write(s)
print("заменено вхождений: %d" % changed)


def add_dict(lang, idx):
    f = os.path.join(repo, DICT, "%s.dict" % lang)
    body = io.open(f, encoding="utf-8", errors="surrogateescape").read() if os.path.exists(f) else ""
    add = []
    for row in M:
        tag = row[1]
        if re.search(r"(?m)^%s=" % re.escape(tag), body):
            continue
        add.append("%s=%s" % (tag, row[idx]))
    if not add:
        print("%s.dict: уже есть" % lang)
        return
    if body and not body.endswith("\n"):
        body += "\n"
    io.open(f, "w", encoding="utf-8", errors="surrogateescape").write(body + "\n".join(add) + "\n")
    print("%s.dict: добавлено %d" % (lang, len(add)))


add_dict("RU", 2)
add_dict("EN", 3)
add_dict("CN", 0)

rest = re.findall(r"[^\x00-\x7F]", io.open(p, encoding="utf-8", errors="surrogateescape").read())
print("не-ASCII символов в .asp осталось: %d" % len(rest))
print("""
Дальше: unset STAGEDIR && make RM2100
На роутере: очистить кеш браузера (Ctrl+Shift+R), открыть Сервисы → ZeroTier.
""")
