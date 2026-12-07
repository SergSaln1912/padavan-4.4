#!/usr/bin/env python3
"""
Самопроверка fix-wgc.py: берём слипшийся участок (как в коммите b5c87e9),
ремонтируем и проверяем, что конструкции shell сбалансированы.

Настоящий `sh -n` в песочнице Windows не запускается (MSYS не может создать
pipe), поэтому здесь используется разбор ключевых слов: if/fi, case/esac,
do/done, {/}, (/). Поломка «fi без if» ловится, полный sh -n — на ВМ.

  python3 test-fix-wgc.py
"""
import os, re, shutil, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
PATCH = os.path.join(HERE, "fix-wgc.py")

BROKEN = '''#!/bin/sh

LOCK_WATCHDOG="/var/lock/wgc_watchdog.lock"

die()
{
    [ -n "$*" ] && echo "$@" >&2
    exit 1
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

    [ -n "$connected" ]
}

start_wg()
{
    is_started && die "already started"

    (
        flock -n 200 || exit 1

        set_state 0
        check_host_available || exit 1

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
    ip link del dev $IF_NAME 2>/dev/null \\
        && log "client stopped"

    rm -f "$LOCK_WATCHDOG"
    nvram unset wg_need_restart_t
}
'''

KEYWORDS = ("if", "fi", "case", "esac", "do", "done")


def balance(text):
    """Грубый разбор: считаем ключевые слова вне строк и комментариев."""
    cnt = dict((k, 0) for k in KEYWORDS)
    for k in ("{", "}", "(", ")"):
        cnt[k] = 0

    for line in text.splitlines():
        s = re.sub(r'(?<!\S)#.*$', '', line)
        s = re.sub(r'"[^"]*"', '""', s)
        s = re.sub(r"'[^']*'", "''", s)
        # определения функций вида name() не считаем скобками
        s = re.sub(r'(?<![\w])[A-Za-z_]\w*\(\)', 'FUNC', s)
        for kw in KEYWORDS:
            cnt[kw] += len(re.findall(r'(?<![\w-])%s(?![\w-])' % kw, s))
        cnt["{"] += len(re.findall(r'(?<![\w{]){(?![\w{])', s))
        cnt["}"] += len(re.findall(r'(?<![\w}])}(?![\w}])', s))
        cnt["("] += len(re.findall(r'(?<![\w(])\((?![\w(])', s))
        cnt[")"] += len(re.findall(r'(?<![\w)])\)(?![\w)])', s))
    return cnt


def problems(text):
    c = balance(text)
    out = []
    if c["if"] != c["fi"]:
        out.append("if=%d, fi=%d" % (c["if"], c["fi"]))
    if c["case"] != c["esac"]:
        out.append("case=%d, esac=%d" % (c["case"], c["esac"]))
    if c["do"] != c["done"]:
        out.append("do=%d, done=%d" % (c["do"], c["done"]))
    if c["{"] != c["}"]:
        out.append("{=%d, }=%d" % (c["{"], c["}"]))
    if c["("] != c[")"]:
        out.append("(=%d, )=%d" % (c["("], c[")"]))
    return out


def make_tree(root):
    d = os.path.join(root, "trunk", "user", "wireguard")
    os.makedirs(d)
    p = os.path.join(d, "wgc.sh")
    open(p, "w", encoding="utf-8", newline="").write(BROKEN)
    return p


def run(root):
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    return subprocess.run([sys.executable, PATCH, root], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", env=env)


def main():
    tmp = os.path.join(HERE, "_selftest_fixwgc")
    shutil.rmtree(tmp, ignore_errors=True)
    fails = []

    try:
        bp = problems(BROKEN)
        if not bp:
            fails.append("фикстура не воспроизводит поломку: конструкции сбалансированы")
        elif not any("fi" in x for x in bp):
            fails.append("фикстура ломается не на fi: %s" % bp)

        p = make_tree(tmp)
        r = run(tmp)
        if r.returncode != 0 or "НЕ НАЙДЕНЫ" in r.stdout:
            fails.append("ремонт не применился: %s" % ((r.stdout or "") + (r.stderr or "")).strip())

        text = open(p, encoding="utf-8").read()

        if text.count("start_wg()") != 1:
            fails.append("start_wg() встречается %d раз" % text.count("start_wg()"))
        if text.count("watchdog()") != 1:
            fails.append("watchdog() встречается %d раз" % text.count("watchdog()"))
        for needle, why in (
            ("nvram settmp wg_probe_fails_t=0", "сброс счётчика неудач в start_wg"),
            ("nvram settmp wg_dns_fallback_t=", "сброс признака DNS-fallback"),
            ("connect_wg reconnect", "тело watchdog"),
            ("call_post_script start", "тело start_wg"),
            ("ipset_create", "инициализация ipset в start_wg"),
            ("start_fw", "создание правил в start_wg"),
        ):
            if needle not in text:
                fails.append("потеряно: %s" % why)

        after = problems(text)
        if after:
            fails.append("после ремонта остались несбалансированные конструкции: %s" % after)

        before = open(p, encoding="utf-8").read()
        r3 = run(tmp)
        if "сделано" in r3.stdout:
            fails.append("повторный запуск что-то изменил")
        if open(p, encoding="utf-8").read() != before:
            fails.append("файл изменился при повторном запуске")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    if fails:
        print("FAIL")
        for f in fails:
            print("  -", f)
        return 1

    print("PASS: слипшийся участок восстановлен, конструкции сбалансированы, "
          "повторный запуск без изменений")
    return 0


if __name__ == "__main__":
    sys.exit(main())
