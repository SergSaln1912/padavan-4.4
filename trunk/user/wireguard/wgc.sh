#!/bin/sh

###

TIMEOUT_OFFLINE=300

MODULE="wireguard"
[ -d "/lib/modules/$(uname -r)/kernel/net/amneziawg" ] \
    && MODULE="amneziawg"

WG="wg"
IF_NAME="wg0"
IF_ADDR="$(nvram get vpnc_wg_if_addr | tr -s ' ,' '\n')"
IF_MTU="$(nvram get vpnc_wg_mtu)"
[ "$IF_MTU" ] || IF_MTU=1420
IF_PRIVATE="$(nvram get vpnc_wg_if_private)"
IF_PRESHARED="$(nvram get vpnc_wg_if_preshared)"
IF_DNS="$(nvram get vpnc_wg_if_dns | tr -s ',' ' ')"

unset DEFAULT
[ "$(nvram get vpnc_dgw)" = "1" ] && DEFAULT=1

LOCK_WATCHDOG="/var/lock/wgc_watchdog.lock"

PEER_PUBLIC="$(nvram get vpnc_wg_peer_public)"
PEER_PORT="$(nvram get vpnc_wg_peer_port)"
PEER_ENDPOINT="$(nvram get vpnc_wg_peer_endpoint)"
PEER_KEEPALIVE="$(nvram get vpnc_wg_peer_keepalive)"
[ -n "$PEER_KEEPALIVE" ] || PEER_KEEPALIVE=25
PEER_ALLOWEDIPS="$(nvram get vpnc_wg_peer_allowedips | tr -s ',' '\n')"
POST_SCRIPT="/etc/storage/vpnc_post_script.sh"

REMOTE_NETWORK_LIST="/etc/storage/vpnc_remote_network.list"
EXCLUDE_NETWORK_LIST="/etc/storage/vpnc_exclude_network.list"

NV_CLIENTS_LIST="$(nvram get vpnc_clients_allowed | tr -s ' ,' '\n')"
NV_REMOTE_IPSET_LIST="$(nvram get vpnc_ipset_allowed | tr -s ' ,' '\n')"
NV_EXCLUDE_IPSET_LIST="$(nvram get vpnc_ipset_exclude | tr -s ' ,' '\n')"

TABLE=51
FWMARK=51820
PREF_WG=5182
PREF_MAIN=5181

# remote networks
VPN_REMOTE_IPSET="vpn.remote"
VPN_REMOTE_IPSET_LIST="vpn.remote.list"

# excluded remote networks
VPN_EXCLUDE_IPSET="vpn.exclude"
VPN_EXCLUDE_IPSET_LIST="vpn.exclude.list"

# allowed LAN clients
VPN_CLIENTS_IPSET="vpn.clients"

###

unset IPSET
[ -x "/sbin/ipset" ] && IPSET=1

log()
{
    [ -n "$*" ] || return
    echo "$@"
    logger -t $MODULE "$@"
}

error()
{
    [ -n "$*" ] && log "error: $@" >&2
    stop_wg
    exit 1
}

die()
{
    [ -n "$*" ] && echo "$@" >&2
    exit 1
}

is_started()
{
    [ -d "/sys/class/net/${IF_NAME}" ]
}

set_state()
{
    nvram settmp vpnc_state_t=$1
}

get_state()
{
    nvram get vpnc_state_t
}

prepare_wg()
{
    modprobe -q $MODULE

    # ng-port: src_valid_mark=0 (с =1 строгий rp_filter на br0 отбрасывает пакеты клиентов LAN, идущие в wg0 по fwmark)
    echo 0 > /proc/sys/net/ipv4/conf/all/src_valid_mark 2>/dev/null
    sysctl -q net.ipv6.conf.all.disable_ipv6=0 2>/dev/null
    sysctl -q net.ipv6.conf.all.forwarding=1 2>/dev/null
}

# ng-port: dns-routes v2
# Внешние DNS из /etc/resolv.conf (статические WAN, DNS туннеля) идут через интерфейс туннеля:
# иначе провайдер портит ответы для заблокированных и служебных доменов (ТВ, приставки).
ng_dns_routes()
{
    [ "$IF_NAME" ] || return
    for _s in $(grep '^nameserver' /etc/resolv.conf | awk '{print $2}'); do
        case "$_s" in 127.*|10.*|192.168.*|172.1[6-9].*|172.2[0-9].*|172.3[01].*|*:*) continue ;; esac
        ip route replace $_s/32 dev $IF_NAME 2>/dev/null
    done
}

wg_setdns()
{
    [ "$IF_DNS" ] || return

    nvram set vpnc_dns_t="$IF_DNS"
    update_resolvconf
    ng_dns_routes
    killall -HUP dnsmasq 2>/dev/null
}

check_endpoint()
{
    echo $PEER_ENDPOINT | grep -qi '[a-z]' || return 0

    local r=5
    while [ $r -gt 0 ]; do
        timeout 3 2>&1 /usr/bin/nslookup $PEER_ENDPOINT >/dev/null 2>&1 && return 0
        r=$((r - 1))
    done
    return 1
}

check_host_available()
{
    if ! check_endpoint; then
        [ -z "$(nvram get wg_log_reduce_t)" ] && log "error: host $PEER_ENDPOINT not found"
        nvram settmp wg_log_reduce_t=1
        nvram settmp wg_need_restart_t=1
        return 1
    fi
}

setconf_wg()
{
    is_started || return 1

    check_host_available || exit 1

    local allowed_ipv6
    ip addr show $IF_NAME | grep -q "inet6" && allowed_ipv6=", ::/0"

    if [ "$MODULE" = "amneziawg" ]; then
        cps()
        {
            local i nv
            for i in \
                jc jmin jmax \
                i1 i2 i3 i4 i5 \
                h1 h2 h3 h4 \
                s1 s2 s3 s4 \
                contentpaddingaddition headerprotectionkey \
                rekeyaftertime rekeytimeout rejectaftertime \
                keepalivetimeout maxhandshakeattempts \
                randomtrailers disablecookies
            do
                nv=$(nvram get vpnc_awg_$i | tr -d '\n\r')
                [ -n "$nv" ] && echo "$i = $nv"
            done
        }
        awg="$(cps)"
    fi

    cat > "/tmp/${IF_NAME}.conf.$$" <<EOF
[Interface]
PrivateKey = $IF_PRIVATE
FwMark = $FWMARK
$awg

[Peer]
PublicKey = $PEER_PUBLIC
Endpoint = ${PEER_ENDPOINT}:${PEER_PORT}
PersistentKeepalive = $PEER_KEEPALIVE
AllowedIPs = 0.0.0.0/0$allowed_ipv6
EOF
    [ "$IF_PRESHARED" ] && echo "PresharedKey = $IF_PRESHARED" >> "/tmp/${IF_NAME}.conf.$$"

    log_try_connect
    local res=$($WG setconf $IF_NAME "/tmp/${IF_NAME}.conf.$$" 2>&1)
    rm -f "/tmp/${IF_NAME}.conf.$$"

    [ "$1" = "reconnect" ] && return

    if ! echo $res | grep -q "error"; then
        $WG show $IF_NAME | grep -A 5 "peer:" | grep -E "peer|endpoint" | while read i; do
            log "$i"
        done
        send_ping
    else
        echo "$res" | while read i; do
            log "$i"
        done
        return 1
    fi
}

prevent_access_loss()
{
    local i ep

    for i in \
        $(nvram get lan_ipaddr_t) \
        $(nvram get wan_ipaddr) \
        $(nvram get wan0_ipaddr)
    do
        [ "$i" = "0.0.0.0" ] && continue
        ip rule add from $i table main pref $PREF_MAIN
    done

    ep=$($WG show $IF_NAME endpoints | sed -r 's/^.+\t//; s/:[0-9]+$//; s/[][]*//g')
    [ -n "$ep" ] || return

    if [ "$ep" = "${ep#*:}" ]; then
        ip rule add to "$ep" table main pref $PREF_MAIN
    else
        ip -6 rule add to "$ep" table main pref $PREF_MAIN
    fi
}

add_default_route()
{
    ip rule add fwmark $FWMARK table $TABLE pref $PREF_WG
    ip route replace default dev $IF_NAME table $TABLE 2>/dev/null \
        || error "unable to add default route dev $IF_NAME table $TABLE"
}

add_route()
{
    # ¯\_(ツ)_/¯
    sync && sysctl -q vm.drop_caches=3 2>/dev/null
    sleep 1

    add_default_route

    # for local cloudflare warp support on the router
    # padavan does not support nat64

    ip addr show $IF_NAME | grep -q "inet6" \
        && ip -6 route replace default dev $IF_NAME metric 1024 2>/dev/null

    prevent_access_loss
}

wg_if_init()
{
    local i p

    prepare_wg

    ip link add dev $IF_NAME type $MODULE 2>/dev/null || error "cannot create $IF_NAME"
    ip link set dev $IF_NAME mtu $IF_MTU
    # ng-port: rp_filter=0 (ответы из туннеля для клиентов LAN, иначе отбрасываются)
    echo 0 > /proc/sys/net/ipv4/conf/all/rp_filter 2>/dev/null
    echo 0 > /proc/sys/net/ipv4/conf/$IF_NAME/rp_filter 2>/dev/null

    for i in $IF_ADDR; do
        p=4; [ "$i" != "${i#*:}" ] && p=6
        ip -$p addr add "$i" dev $IF_NAME 2>/dev/null || log "warning: cannot set $IF_NAME address $i"
    done

    local if_ip=$(ip addr show dev $IF_NAME | awk '/inet/{print $2}')
    [ "$if_ip" ] || error "$IF_NAME interface address not set"

    if ip link set $IF_NAME up; then
        log "client started, interface: $IF_NAME, addresses: "$if_ip
    else
        error "$IF_NAME startup failed"
    fi
}

log_try_connect()
{
    set_state 2
    [ -n "$(nvram get wg_log_reduce_t)" ] && return
    log "trying connect to $PEER_ENDPOINT"
}

log_unable_connect()
{
    set_state 0
    [ -n "$(nvram get wg_log_reduce_t)" ] && return
    log "unable connect to $PEER_ENDPOINT"

    # prevent multiple messages
    nvram settmp wg_log_reduce_t=1
}

log_success_connect()
{
    [ "$(get_state)" = "1" ] && return
    log "successfully connected"
    set_state 1
    nvram unset wg_log_reduce_t
    nvram settmp wg_probe_fails_t=0	# ng-port: awg probe
    nvram settmp wg_dns_fallback_t=	# ng-port: awg probe
}

# ng-port: rotate endpoint (ports only)
PORT_LIST="/etc/storage/wg_ports.list"
PORT_HOLD=300

rotate_endpoint()
{
    [ -s "$PORT_LIST" ] || return 1

    local now last total idx line
    now=$(date +%s)
    last=$(nvram get wg_ep_rotated_t)
    [ "$last" ] || last=0
    [ "$((now - last))" -lt "$PORT_HOLD" ] && return 1

    total=$(grep -cve '^[[:space:]]*\(#\|$\)' "$PORT_LIST")
    [ "$total" -gt 0 ] || return 1

    idx=$(nvram get wg_ep_idx_t)
    [ "$idx" ] || idx=0
    idx=$(( (idx + 1) % total ))
    line=$(grep -ve '^[[:space:]]*\(#\|$\)' "$PORT_LIST" | sed -n "$((idx + 1))p")
    [ -n "$line" ] || return 1

    case "$line" in
        ''|*[!0-9]*) return 1 ;;
    esac
    [ "$line" -ge 1 ] && [ "$line" -le 65535 ] || return 1
    [ "$line" = "$PEER_PORT" ] && return 1

    PEER_PORT="$line"
    nvram set vpnc_wg_peer_port="$PEER_PORT"
    nvram commit
    nvram settmp wg_ep_idx_t=$idx
    nvram settmp wg_ep_rotated_t=$now

    log "endpoint port rotated to $PEER_PORT (address $PEER_ENDPOINT unchanged)"
    return 0
}

# ng-port: wg ports from nvram
apply_ports_list()
{
    local ports new idx n p found src seen

    ports=$(nvram get vpnc_wg_ports | tr -s ' ,;\t\r\n' '\n' | awk '
        /^[0-9]+$/ {
            p = $1 + 0
            if (p >= 1 && p <= 65535 && !seen[p]++) print p
        }')

    if [ -n "$ports" ]; then
        src="vpnc_wg_ports"
    else
        seen=" "
        ports=""
        for p in $PEER_PORT 2408 500 1701 4500 7152; do
            case "$p" in
                ''|*[!0-9]*) continue ;;
            esac
            [ "$p" -ge 1 ] && [ "$p" -le 65535 ] || continue
            case "$seen" in
                *" $p "*) continue ;;
            esac
            seen="$seen$p "
            ports="${ports:+$ports
}$p"
        done
        [ -n "$ports" ] || return 0
        src="config port + defaults"
    fi

    new=$(cat "$PORT_LIST" 2>/dev/null)
    if [ "$new" != "$ports" ]; then
        printf '%s\n' "$ports" > "$PORT_LIST" || return 1
        log "ports list updated from $src"
    fi

    idx=0
    n=0
    found=0
    for p in $ports; do
        if [ "$p" = "$PEER_PORT" ]; then
            idx=$n
            found=1
            break
        fi
        n=$((n + 1))
    done

    if [ "$found" = "1" ]; then
        nvram settmp wg_ep_idx_t=$idx
    else
        nvram settmp wg_ep_idx_t=$((n - 1))
    fi

    return 0
}

connect_wg()
{
    # $1 reconnect

    if check_connected; then
        [ -n "$(nvram get wg_log_reduce_t)" ] && log_success_connect
    else
        setconf_wg $1
        if check_connection_status; then
            log_success_connect
            return 0
        else
            log_unable_connect
            if rotate_endpoint; then
                setconf_wg $1
                if check_connection_status; then
                    log_success_connect
                    return 0
                fi
            fi
            return 1
        fi
    fi
}

get_latest_handshakes()
{
    $WG show $IF_NAME latest-handshakes | cut -f2
}

send_ping()
{
    timeout 1 ping -I $IF_NAME 255.255.255.255 >/dev/null 2>&1
}

PROBE_URLS="http://cp.cloudflare.com/generate_204 http://connectivitycheck.gstatic.com/generate_204"
PROBE_TRIES=3
DNS_FAILS=2
DNS_HOLD=300

# ng-port: awg probe v2
# Две пробы вместо одной: TLS к 1.1.1.1 через WARP может не проходить, хотя туннель живой.
probe_tunnel()
{
    [ -x /usr/bin/curl ] || return 0
    local u
    for u in $PROBE_URLS; do
        timeout 8 /usr/bin/curl -sf --interface $IF_NAME --max-time 5 "$u" >/dev/null 2>&1 && return 0
    done
    return 1
}

# ng-port: awg probe
# DNS провайдера: пока туннель мёртв, держим имена на WAN, иначе «не работает всё».
wan_dns_servers()
{
    local d
    d=$(nvram get wan_dns)
    [ "$d" ] || d=$(nvram get wan0_dns)
    [ "$d" ] || d="8.8.8.8 1.1.1.1"
    echo $d | tr -s ' ,' ' '
}

dns_fallback()
{
    local now last
    now=$(date +%s)
    last=$(nvram get wg_dns_restored_t)
    [ "$last" ] || last=0
    [ "$((now - last))" -lt "$DNS_HOLD" ] && return

    [ -n "$(nvram get wg_dns_fallback_t)" ] && return
    [ "$IF_DNS" ] || return

    local d s
    d=$(wan_dns_servers)

    for s in $(echo "$IF_DNS" | tr -s ' ,' ' '); do
        ip route del $s/32 dev $IF_NAME 2>/dev/null
        ip -6 route del $s/128 dev $IF_NAME 2>/dev/null
    done

    nvram set vpnc_dns_t="$d"
    update_resolvconf
    nvram settmp wg_dns_fallback_t=1
    killall -HUP dnsmasq 2>/dev/null
    log "tunnel probe failed, DNS switched to WAN: $d"
}

dns_restore()
{
    nvram settmp wg_dns_restored_t=$(date +%s)
    [ -n "$(nvram get wg_dns_fallback_t)" ] || return

    nvram settmp wg_dns_fallback_t=
    nvram set vpnc_dns_t="$IF_DNS"
    update_resolvconf
    ng_dns_routes
    killall -HUP dnsmasq 2>/dev/null
    log "tunnel is back, DNS restored via tunnel: $IF_DNS"
}

check_connected()
{
    is_started || die

    local lh now

    lh=$(get_latest_handshakes)
    now=$(date +%s)

    if [ -z "$lh" ] || [ "$lh" -eq 0 ]; then
        return 1
    fi

    [ "$((now - lh))" -gt 15 ] && send_ping
    [ "$((now - lh))" -gt "$TIMEOUT_OFFLINE" ] && return 1

    nvram settmp wg_latest_handshakes_t=$lh

    # ng-port: awg probe v2 - в рабочем состоянии проверяем ещё и трафик
    if [ "$(get_state)" = "1" ]; then
        if ! probe_tunnel; then
            local pf
            pf=$(nvram get wg_probe_fails_t)
            [ "$pf" ] || pf=0
            pf=$((pf + 1))
            nvram settmp wg_probe_fails_t=$pf
            log "probe failed ($pf/$PROBE_TRIES)"
            [ "$pf" -ge "$DNS_FAILS" ] && dns_fallback
            if [ "$pf" -ge "$PROBE_TRIES" ]; then
                # ng-port: rotate port on probe failure
                if rotate_endpoint; then
                    log "tunnel does not pass traffic while handshake is fresh, port rotated, restart scheduled"
                else
                    log "tunnel does not pass traffic while handshake is fresh, restart scheduled"
                fi
                nvram settmp wg_need_restart_t=1
                return 1
            fi
            return 0
        fi
        nvram settmp wg_probe_fails_t=0
        dns_restore
    fi

    return 0
}

check_connection_status()
{
    local connected loop=0

    while is_started; do
        [ "$loop" -ge 15 ] && break
        check_connected && connected=1 && break
        loop=$((loop + 1))
        sleep 1
    done

    local now=$(date +%s)
    local lh_success=$(nvram get wg_latest_handshakes_t)

    if [ -n "$lh_success" ] && [ "$(( now -  $lh_success ))" -gt "$TIMEOUT_OFFLINE" ]; then
        log "unable to connect for more than 5 minutes, emergency restart"
        nvram settmp wg_need_restart_t=1
        exit
    fi

    [ -n "$connected" ]
}

start_wg()
{
    is_started && die "already started"

    (
        flock -n 200 || exit 1

        set_state 0
        check_host_available || exit 1

        nvram settmp wg_latest_handshakes_t=$(date +%s)
        nvram unset wg_need_restart_t
        nvram unset wg_log_reduce_t
        nvram settmp wg_probe_fails_t=0	# ng-port: awg probe
        nvram settmp wg_dns_fallback_t=	# ng-port: awg probe

        ipset_create
        wg_if_init
        apply_ports_list
        connect_wg
        add_route
        wg_setdns
        ng_dns_routes
        start_fw

        call_post_script start

    ) 200>$LOCK_WATCHDOG
}

watchdog()
{
    (
        flock -n 200 || exit 1

        if [ -n "$(nvram get wg_need_restart_t)" ]; then
            stop_wg
            start_wg
            exit
        fi

        is_started || return

        ng_dns_routes
        connect_wg reconnect
        call_post_script watchdog

    ) 200>$LOCK_WATCHDOG
}

reload_wg()
{
    is_started || return 1

    ipset_create
    stop_fw
    start_fw && log "access control rules successfully updated"
}

update_wg()
{
    is_started || return 1

    start_fw
}

stop_wg()
{
    set_state 0
    stop_fw

    ip route flush table $TABLE 2>/dev/null
    ip -6 route del default dev $IF_NAME 2>/dev/null

    while ip rule del pref $PREF_WG 2>/dev/null; do true; done
    while ip rule del pref $PREF_MAIN 2>/dev/null; do true; done
    while ip -6 rule del pref $PREF_MAIN 2>/dev/null; do true; done

    ip link set $IF_NAME down 2>/dev/null
    ip link del dev $IF_NAME 2>/dev/null \
        && log "client stopped"

    rm -f "$LOCK_WATCHDOG"

    call_post_script stop
    nvram unset wg_need_restart_t
}

call_post_script()
{
    [ -s "$POST_SCRIPT" ] && [ -x "$POST_SCRIPT" ] || return

    MODULE="$MODULE" \
    WG="$WG" \
    IF_NAME="$IF_NAME" \
    IF_ADDR="$IF_ADDR" \
    IF_MTU="$IF_MTU" \
    IF_DNS="$IF_DNS" \
    PEER_PORT="$PEER_PORT" \
    PEER_ENDPOINT="$PEER_ENDPOINT" \
    PEER_ALLOWEDIPS="$PEER_ALLOWEDIPS" \
    NV_CLIENTS_LIST="$NV_CLIENTS_LIST" \
    NV_REMOTE_IPSET_LIST="$NV_REMOTE_IPSET_LIST" \
    NV_EXCLUDE_IPSET_LIST="$NV_EXCLUDE_IPSET_LIST" \
    TABLE="$TABLE" \
    FWMARK="$FWMARK" \
    PREF_WG="$PREF_WG" \
    PREF_MAIN="$PREF_MAIN" \
    "$POST_SCRIPT" "$1"
}

filter_ipv4()
{
    grep -E -x '^[[:space:]]*((25[0-5]|2[0-4][0-9]|1[0-9]{2}|0?[0-9]{1,2})\.){3}(25[0-5]|2[0-4][0-9]|1[0-9]{2}|0?[0-9]{1,2})(/(3[0-2]|[12]?[0-9]))?[[:space:]]*$' \
        | sed -E 's#/32|/0##g' | sort | uniq
}

ipset_load()
{
    # $1: "list" - file list; "" - var with line break

    local mode="$1"
    local name="$2"
    local list="$3"

    [ -n "$name" ] || return
    ipset -q create $name nethash
    ipset flush $name

    if [ "$mode" = "list" ]; then
        [ -s "$list" ] || return
        filter_ipv4 < $list \
            | sed -E 's#^(.*)$#add '"$name"' \1 -exist#' \
            | ipset -! restore
    else
        [ -n "$list" ] || return
        printf '%s\n' "$list" | filter_ipv4 \
            | sed -E 's#^(.*)$#add '"$name"' \1 -exist#' \
            | ipset -! restore
    fi

    [ $? -eq 0 ] || log "ipset '$name' failed to update"
}

ipset_create()
{
    # create ipset ipv4 entrys

    [ -n "$IPSET" ] || return

    ipset_load "list" "$VPN_REMOTE_IPSET" "$REMOTE_NETWORK_LIST"
    ipset_load "list" "$VPN_EXCLUDE_IPSET" "$EXCLUDE_NETWORK_LIST"
    ipset_load "nv" "$VPN_CLIENTS_IPSET" "$NV_CLIENTS_LIST"

    local name
    for name in $NV_REMOTE_IPSET_LIST $NV_EXCLUDE_IPSET_LIST; do
        ipset -q create $name nethash -exist
    done

    for name in $(bogon_networks); do
        ipset -q add $VPN_EXCLUDE_IPSET $name -exist
    done

    echo "$PEER_ALLOWEDIPS" | grep -qv "/0" \
    && log "adding additional AllowedIPs to ipset '$VPN_REMOTE_IPSET'"

    for name in $PEER_ALLOWEDIPS; do
        ipset -q add $VPN_REMOTE_IPSET "$name" -exist
    done

    # list of allowed ipsets
    ipset -q create $VPN_REMOTE_IPSET_LIST list:set
    ipset flush $VPN_REMOTE_IPSET_LIST
    for name in $VPN_REMOTE_IPSET $NV_REMOTE_IPSET_LIST; do
        ipset -q add "$VPN_REMOTE_IPSET_LIST" "$name" -exist
    done

    # list of excluded ipsets
    ipset -q create $VPN_EXCLUDE_IPSET_LIST list:set
    ipset flush $VPN_EXCLUDE_IPSET_LIST
    for name in $VPN_EXCLUDE_IPSET $NV_EXCLUDE_IPSET_LIST; do
        ipset -q add "$VPN_EXCLUDE_IPSET_LIST" "$name" -exist
    done
}

bogon_networks()
{
    echo "0.0.0.0/8 127.0.0.0/8 169.254.0.0/16
        100.64.0.0/10 198.18.0.0/15 192.88.99.0/24
        192.0.0.0/24 192.0.2.0/24 198.51.100.0/24
        203.0.113.0/24 224.0.0.0/4 240.0.0.0/4
        $(nvram get vpns_vnet)/24
        $(nvram get lan_ipaddr_t)/24"
}

ipt_set_rules()
{
    local i

    if [ -n "$IPSET" ]; then
        if [ -n "$NV_CLIENTS_LIST" ]; then
            echo "-A vpnc_wireguard -m set ! --match-set $VPN_CLIENTS_IPSET src -j RETURN"
        fi

        echo "-A vpnc_wireguard -m set --match-set $VPN_EXCLUDE_IPSET_LIST dst -j RETURN"

        if [ -n "$DEFAULT" ]; then
            echo "-A vpnc_wireguard -j vpnc_wireguard_mark"
        else
            echo "-A vpnc_wireguard -m set --match-set $VPN_REMOTE_IPSET_LIST dst -j vpnc_wireguard_mark"
        fi
    else
        for i in $(bogon_networks) $(filter_ipv4 < "$EXCLUDE_NETWORK_LIST"); do
            echo "-A vpnc_wireguard -d $i -j RETURN"
        done

        if [ -n "$NV_CLIENTS_LIST" ]; then
            for i in $NV_CLIENTS_LIST; do
                echo "-A vpnc_wireguard -s $i -j vpnc_wireguard_remote"
            done
        else
            echo "-A vpnc_wireguard -j vpnc_wireguard_remote"
        fi

        if [ -n "$DEFAULT" ]; then
            echo "-A vpnc_wireguard_remote -j vpnc_wireguard_mark"
        else
            for i in $(filter_ipv4 < "$REMOTE_NETWORK_LIST"); do
                echo "-A vpnc_wireguard_remote -d $i -j vpnc_wireguard_mark"
            done
        fi
    fi
}

check_fw()
{
    iptables -t mangle -nL vpnc_wireguard >/dev/null 2>&1
}

stop_fw()
{
    check_fw || return

    ipt_remove_rule(){ while iptables -t $1 -C $2 2>/dev/null; do iptables -t $1 -D $2; done }
    ipt_remove_chain(){ iptables -t $1 -F $2 2>/dev/null && iptables -t $1 -X $2 2>/dev/null; }

    ipt_remove_rule "mangle" "PREROUTING -s $(nvram get lan_ipaddr_t)/24 -j vpnc_wireguard"
    ipt_remove_rule "mangle" "PREROUTING -s $(nvram get vpns_vnet)/24 -j vpnc_wireguard"

    ipt_remove_chain "mangle" "vpnc_wireguard"
    ipt_remove_chain "mangle" "vpnc_wireguard_remote"
    ipt_remove_chain "mangle" "vpnc_wireguard_mark"
}

start_fw()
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

case $1 in
    start)
        start_wg
    ;;

    stop)
        stop_wg
    ;;

    restart)
        stop_wg
        start_wg
    ;;

    update)
        update_wg
        call_post_script update
    ;;

    reload)
        reload_wg
        call_post_script reload
    ;;

    watchdog)
        watchdog
    ;;
esac
