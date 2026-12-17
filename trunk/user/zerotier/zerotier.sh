#!/bin/sh
#20200426 chongshengB
#20210410 xumng123
PROG=/usr/bin/zerotier-one
PROGCLI=/usr/bin/zerotier-cli
PROGIDT=/usr/bin/zerotier-idtool
config_path="/etc/storage/zerotier-one"
PLANET="/etc/storage/planet"
start_instance() {
	cfg="$1"
	echo $cfg
	port=""
	args=""
	moonid="$(nvram get zerotier_moonid)"
	secret="$(nvram get zerotier_secret)"
	enablemoonserv="$(nvram get zerotiermoon_enable)"
	planet="$(nvram get zerotier_planet)"
	
	if [ ! -d "$config_path" ]; then
		mkdir -p $config_path
	fi
	mkdir -p $config_path/networks.d
	if [ -n "$port" ]; then
		[ -n "$port" ] && args="$args -p$port"
	fi
	if [ -z "$secret" ]; then
		logger -t "zerotier" "identity is empty, generating a new one, please wait..."
		sf="$config_path/identity.secret"
		pf="$config_path/identity.public"
		$PROGIDT generate "$sf" "$pf"  >/dev/null
		[ $? -ne 0 ] && return 1
		secret="$(cat $sf)"
		#rm "$sf"
		nvram set zerotier_secret="$secret"
		nvram commit
	fi
	if [ -n "$secret" ]; then
		logger -t "zerotier" "identity found, writing to file, please wait..."
		echo "$secret" >$config_path/identity.secret
		$PROGIDT getpublic $config_path/identity.secret >$config_path/identity.public
		#rm -f $config_path/identity.public
	fi
	
	if [ -n "$planet" ]; then
		logger -t "zerotier" "planet found, writing to file, please wait..."
		echo "$planet" >$config_path/planet.tmp
		base64 -d $config_path/planet.tmp >$config_path/planet
	fi
	
	if [ -f "$PLANET" ]; then
		if [ ! -s "$PLANET" ]; then
			logger -t "zerotier" "custom planet is empty, removing..."
			rm -f $config_path/planet
			rm -f $PLANET
			nvram set zerotier_planet=""
			nvram commit
		else
			logger -t "zerotier" "custom planet is not empty, creating..."
			planet="$(base64 $PLANET)"
			cp -f $PLANET $config_path/planet
			rm -f $PLANET
			nvram set zerotier_planet="$planet"
			nvram commit
		fi
	fi

	add_join $(nvram get zerotier_id)

	$PROG $args $config_path >/dev/null 2>&1 &
	nvram set zerotier_enable=1
		
	rules
	
	if [ -n "$moonid" ]; then
		$PROGCLI -D$config_path orbit $moonid $moonid
		logger -t "zerotier" "orbit moonid $moonid ok!"
	fi


	if [ -n "$enablemoonserv" ]; then
		if [ "$enablemoonserv" -eq "1" ]; then
			logger -t "zerotier" "creat moon start"
			creat_moon
		else
			logger -t "zerotier" "remove moon start"
			remove_moon
		fi
	fi
}

add_join() {
	# ng-port: zerotier fix - keep only networks listed in zerotier_id
	ids="$*"
	[ -n "$ids" ] || ids="$(nvram get zerotier_id)"
	ids=$(echo "$ids" | tr -s ' ,' ' ')

	for f in "$config_path"/networks.d/*.conf; do
		[ -e "$f" ] || continue
		id="${f##*/}"
		id="${id%.conf}"
		case " $ids " in
			*" $id "*) ;;
			*) rm -f "$f" ;;
		esac
	done

	for id in $ids; do
		[ -n "$id" ] && touch "$config_path/networks.d/$id.conf"
	done
}


rules() {
	# ng-port: zerotier fix - rules for every zt interface
	[ -n "$(nvram get zerotier_id)" ] || return 0

	zt_wait=0
	while [ -z "$(ifconfig | awk '$1 ~ /^zt/ {print $1}')" ]; do
		zt_wait=$((zt_wait + 1))
		[ "$zt_wait" -ge 20 ] && { logger -t "zerotier" "zt interface not found, skip rules"; return 0; }
		sleep 1
	done

	nat_enable=$(nvram get zerotier_nat)
	for zt0 in $(ifconfig | awk '$1 ~ /^zt/ {print $1}'); do
		logger -t "zerotier" "zt interface $zt0 is started!"
		del_rules_if "$zt0"
		iptables -A INPUT -i "$zt0" -j ACCEPT
		iptables -A FORWARD -i "$zt0" -o "$zt0" -j ACCEPT
		iptables -A FORWARD -i "$zt0" -j ACCEPT
		if [ "$nat_enable" = "1" ]; then
			iptables -t nat -A POSTROUTING -o "$zt0" -j MASQUERADE
			rt_wait=0
			ip_segment=""
			while [ -z "$ip_segment" ]; do
				ip_segment=$(ip route | awk -v d="$zt0" '$2=="dev" && $3==d && $4=="proto" && $5=="kernel" {print $1; exit}')
				[ -n "$ip_segment" ] && break
				rt_wait=$((rt_wait + 1))
				[ "$rt_wait" -ge 15 ] && break
				sleep 1
			done
			if [ -n "$ip_segment" ]; then
				iptables -t nat -A POSTROUTING -s "$ip_segment" -j MASQUERADE
				zero_route "add"
			else
				logger -t "zerotier" "no route on $zt0, skip NAT rules"
			fi
		fi
	done
}


del_rules_if() {
	# ng-port: zerotier fix - remove rules for one zt interface
	iface="$1"
	[ -n "$iface" ] || return 0
	ip_segment=$(ip route | awk -v d="$iface" '$2=="dev" && $3==d && $4=="proto" && $5=="kernel" {print $1; exit}')
	iptables -D INPUT -i "$iface" -j ACCEPT 2>/dev/null
	iptables -D FORWARD -i "$iface" -o "$iface" -j ACCEPT 2>/dev/null
	iptables -D FORWARD -i "$iface" -j ACCEPT 2>/dev/null
	iptables -t nat -D POSTROUTING -o "$iface" -j MASQUERADE 2>/dev/null
	[ -n "$ip_segment" ] && iptables -t nat -D POSTROUTING -s "$ip_segment" -j MASQUERADE 2>/dev/null
	return 0
}

del_rules() {
	# ng-port: zerotier fix - all zt interfaces
	for iface in $(ifconfig | awk '$1 ~ /^zt/ {print $1}'); do
		del_rules_if "$iface"
	done
}

zero_route() {
	[ -n "$zt0" ] || return 0
	rulesnum=`nvram get zero_staticnum_x`
	[ -n "$rulesnum" ] || return 0
	for i in $(seq 1 $rulesnum)
	do
		j=`expr $i - 1`
		route_enable=`nvram get zero_enable_x$j`
		zero_ip=`nvram get zero_ip_x$j`
		zero_route=`nvram get zero_route_x$j`
		if [ "$1" = "add" ]; then
			if [ $route_enable -ne 0 ]; then
				ip route add $zero_ip via $zero_route dev $zt0
				echo "$zt0"
			fi
		else
			ip route del $zero_ip via $zero_route dev $zt0
		fi
	done
}

start_zero() {
	logger -t "zerotier" "starting zerotier"
	kill_z
	start_instance 'zerotier'

}
kill_z() {
	zerotier_process=$(pidof zerotier-one)
	if [ -n "$zerotier_process" ]; then
		nvram set zerotier_enable=0
	logger -t "zerotier" "stopping process..."
		killall zerotier-one >/dev/null 2>&1
		w=0
		while [ -n "$(pidof zerotier-one)" ] && [ "$w" -lt 10 ]; do
			w=$((w + 1)); sleep 1
		done
		[ -n "$(pidof zerotier-one)" ] && kill -9 "$zerotier_process" >/dev/null 2>&1
	fi
}
stop_zero() {
	del_rules
	for zt0 in $(ifconfig | awk '$1 ~ /^zt/ {print $1}'); do
		zero_route "del"
	done
	kill_z
	# keep identity and networks: otherwise the node gets a new ID
}

# create moon node
creat_moon() {
	moonip="$(nvram get zerotiermoon_ip)"
	logger -t "zerotier" "moonip $moonip"
	# validate IP address
	regex="\b(25[0-5]|2[0-4][0-9]|1[0-9][0-9]|[1-9][0-9]|[1-9])\.(25[0-5]|2[0-4][0-9]|1[0-9][0-9]|[1-9][0-9]|[0-9])\.(25[0-5]|2[0-4][0-9]|1[0-9][0-9]|[1-9][0-9]|[0-9])\.(25[0-5]|2[0-4][0-9]|1[0-9][0-9]|[1-9][0-9]|[1-9])\b"
	ckStep2=`echo $moonip | egrep $regex | wc -l`

	logger -t "zerotier" "setting up ZeroTier moon relay, generating moon config"
	if [ -z "$moonip" ]; then
		# auto-detect WAN IP
		ip_addr=`ifconfig -a ppp0 | grep 'inet addr:' | cut -d: -f2 | awk '{ print $1}'`
	#elif [ $ckStep2 -eq 0 ]; then
		# not an IP
	#	ip_addr = `curl $moonip`
	else
		ip_addr=$moonip
	fi
	logger -t "zerotier" "moonip $ip_addr"
	if [ -e $config_path/identity.public ]; then

		$PROGIDT initmoon $config_path/identity.public > $config_path/moon.json
		if `sed -i "s/\[\]/\[ \"$ip_addr\/9993\" \]/" $config_path/moon.json >/dev/null 2>/dev/null`; then
			logger -t "zerotier" "moon config generated"
		else
			logger -t "zerotier" "failed to generate moon config"
		fi

		logger -t "zerotier" "generating signed moon file"
		cd $config_path
		pwd
		$PROGIDT genmoon $config_path/moon.json
		[ $? -ne 0 ] && return 1
		logger -t "zerotier" "creating moons.d and moving signed file into it"
		if [ ! -d "$config_path/moons.d" ]; then
			mkdir -p $config_path/moons.d
		fi
		
		# add server as moon
		mv $config_path/*.moon $config_path/moons.d/ >/dev/null 2>&1
		logger -t "zerotier" "moon node created"

		zmoonid=`cat moon.json | awk -F "[id]" '/"id"/{print$0}'` >/dev/null 2>&1
		zmoonid=`echo $zmoonid | awk -F "[:]" '/"id"/{print$2}'` >/dev/null 2>&1
		zmoonid=`echo $zmoonid | tr -d '"|,'`

		nvram set zerotiermoon_id="$zmoonid"
		nvram commit
	else
		logger -t "zerotier" "identity.public not found"
	fi
}

remove_moon() {
	zmoonid="$(nvram get zerotiermoon_id)"
	
	if [ ! -n "$zmoonid"]; then
		rm -f $config_path/moons.d/000000$zmoonid.moon
		rm -f $config_path/moon.json
		nvram set zerotiermoon_id=""
		nvram commit
	fi
}

case $1 in
start)
	start_zero
	;;
stop)
	stop_zero
	;;
refresh)
	if [ "$(nvram get zerotier_enable)" = "1" ]; then
		if [ -n "$(pidof zerotier-one)" ]; then
			rules
		else
			start_zero
		fi
	fi
	;;
apply)
	if [ "$(nvram get zerotier_enable)" = "1" ]; then
		start_zero
	else
		stop_zero
	fi
	;;
*)
	echo "usage: $0 start|stop|refresh|apply"
	;;
esac
