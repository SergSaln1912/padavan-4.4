#!/usr/bin/env python3
"""
RM2100: надёжное создание правил VPN-клиента (правило 41).

  python3 port-fw-guard.py [путь_к_padavan-4.4]

Проблема (проявилась на втором роутере той же прошивкой): в wgc.sh функция
start_fw() собирает правила через iptables-restore и подставляет в них
$(nvram get lan_ipaddr_t)/24 и $(nvram get vpns_vnet)/24. Если эти nvram-переменные
пусты (чистые настройки, ранний старт клиента, сброс), в правилах получается
«-s /24», iptables-restore падает целиком — и ни одна цепочка
(vpnc_wireguard, vpnc_wireguard_remote, vpnc_wireguard_mark) не создаётся.
Итог: трафик клиентов не маркируется, туннель не используется вообще
(MASQUERADE на wg0 = 0 пакетов), в журнале только «firewall rules update failed».

Что делает скрипт (только wgc.sh, функция start_fw):
  1. Берёт LAN-сеть из lan_ipaddr_t, при пустом значении — из lan_ipaddr,
     затем из 192.168.1.1; считает сеть /24.
  2. Правило для vpns_vnet добавляет только если значение непустое.
  3. Собирает правила в файл и подставляет, ловит вывод iptables-restore,
     при ошибке пишет её в журнал (видно, что именно не понравилось).
  4. После применения проверяет, что цепочка vpnc_wireguard реально есть,
     и сообщает, если нет.

Повторный запуск безопасен.
"""
import os, re, subprocess, sys

MARK = os.path.join("trunk", "user", "wireguard", "wgc.sh")
START = sys.argv[1] if len(sys.argv) > 1 else os.getcwd()
TAG = "# ng-port: fw-guard"

NEW_FUNC = '''start_fw()
{
    is_started || return 1
    check_fw && return

    # ng-port: fw-guard
    # Пустые lan_ipaddr_t / vpns_vnet давали «-s /24» и роняли весь iptables-restore:
    # цепочки не создавались, трафик клиентов не маркировался, AWG «не работал».
    local fw=/tmp/wgc_fw.$$ lan_ip lan_net vpn_net out

    lan_ip=$(nvram get lan_ipaddr_t)
    [ "$lan_ip" ] || lan_ip=$(nvram get lan_ipaddr)
    [ "$lan_ip" ] || lan_ip=192.168.1.1
    lan_net=${lan_ip%.*}.0/24

    vpn_net=$(nvram get vpns_vnet)
    [ "$vpn_net" ] && vpn_net=$vpn_net/24

    {
        echo "*mangle"
        echo ":vpnc_wireguard - [0:0]"
        echo ":vpnc_wireguard_remote - [0:0]"
        echo ":vpnc_wireguard_mark - [0:0]"
        echo "-A PREROUTING -s $lan_net -j vpnc_wireguard"
        [ -n "$vpn_net" ] && echo "-A PREROUTING -s $vpn_net -j vpnc_wireguard"
        echo "-A vpnc_wireguard -p udp --dport 53 -j RETURN"
        echo "-A vpnc_wireguard -p tcp --dport 53 -j RETURN"
        echo "-A vpnc_wireguard -p udp --dport 123 -j RETURN"
        ipt_set_rules
        echo "-A vpnc_wireguard_mark -j CONNMARK --restore-mark"
        echo "-A vpnc_wireguard_mark -m mark --mark 0 -m conntrack --ctstate NEW -j MARK --set-mark $FWMARK"
        echo "-A vpnc_wireguard_mark -m mark --mark $FWMARK -j CONNMARK --save-mark"
        echo "COMMIT"
    } > $fw

    out=$(iptables-restore -n < $fw 2>&1)
    if [ $? -ne 0 ]; then
        log "firewall rules update failed: $out"
        rm -f $fw
        return 1
    fi
    rm -f $fw

    if ! check_fw; then
        log "firewall rules not applied: chain vpnc_wireguard missing"
        return 1
    fi
}
'''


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

    print("дерево padavan-4.4 не найдено (искали %s)." % MARK)
    print("Укажите путь явно: python3 %s ~/prometeus/update/padavan-4.4" % os.path.basename(__file__))
    sys.exit(1)


REPO = find_repo(START)
print("дерево: %s" % REPO)

P = os.path.join(REPO, MARK)
raw = open(P, encoding="utf-8", errors="surrogateescape", newline="").read()
CRLF = "\r\n" in raw
s = raw.replace("\r\n", "\n")

if "ng-port: fw-guard" in s:
    print("уже есть     wgc.sh: защита создания правил (fw-guard)")
    changed = False
else:
    m = re.search(r'start_fw\(\)\n\{\n.*?\n\}\n', s, re.S)
    if not m:
        print("НЕ НАЙДЕНО   wgc.sh: функция start_fw()")
        sys.exit(1)
    s = s[:m.start()] + NEW_FUNC + s[m.end():]
    changed = True
    print("сделано      wgc.sh: start_fw() не падает на пустых lan_ipaddr_t/vpns_vnet")

if changed:
    open(P, "w", encoding="utf-8", errors="surrogateescape", newline="").write(
        s.replace("\n", "\r\n") if CRLF else s)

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
Проверка на роутере, где AWG «не работал»:

  nvram get lan_ipaddr_t            # если пусто — это и была причина
  nvram get vpns_vnet
  iptables -t mangle -S vpnc_wireguard      # до правки: "No chain/target/match"

После прошивки с правилом 41:

  iptables -t mangle -S vpnc_wireguard | head -5     # цепочка должна быть
  iptables -t mangle -L vpnc_wireguard_mark -vn     # счётчики маркировки растут
  logread -t wireguard | tail -20                    # без "firewall rules update failed"

Если снова нет цепочки — в журнале теперь будет текст ошибки iptables-restore,
по нему видно конкретную строку правил.
""")
