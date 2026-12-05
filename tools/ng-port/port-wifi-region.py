#!/usr/bin/env python3
"""
RM2100: коды региона Wi-Fi в веб-интерфейсе, как в padavan-ng (правило 38).

  python3 port-wifi-region.py [путь_к_padavan-4.4]

Путь необязателен: дерево ищется от текущего каталога и от каталога скрипта.
Повторный запуск безопасен. Набор по умолчанию — RU, UA, BY, KZ;
другой: NG_WIFI_REGIONS="RU,UA,PA" (коды должны быть в таблице ниже).

Что не так: в 4.4 (как и в апстриме 3.4) в списках региона 10 кодов для 5 ГГц
и 8 для 2,4 ГГц. В padavan-ng к списку добавлен RU, причём для него в wireless.js
есть отдельная ветка каналов: 36-64, 132-140, 149-165 (шире обычного Region 0).

Что делает скрипт:
  1. 5 ГГц (Advanced_Wireless_Content.asp): добавляет недостающие коды; для RU
     подпись как в ng — «Russia (channels 36-64,132-140,149-165)».
  2. 2,4 ГГц (Advanced_Wireless2g_Content.asp): добавляет недостающие коды
     (RU там уже есть).
  3. wireless.js: добавляет ветку `if (country == "RU")` с набором каналов ng
     ПЕРЕД списком Region 0 и убирает RU из этого списка — иначе подпись
     обещала бы каналы, которых в списке не будет.

Существующие пункты не меняются, Debug (DB) остаётся последним.
"""
import os, re, subprocess, sys

MARK = os.path.join("trunk", "user", "rc", "ralink.c")
WWW = os.path.join("trunk", "user", "www", "n56u_ribbon_fixed")
PAGE_5G = os.path.join(WWW, "Advanced_Wireless_Content.asp")
PAGE_2G = os.path.join(WWW, "Advanced_Wireless2g_Content.asp")
JS_5G = os.path.join(WWW, "wireless.js")

START = sys.argv[1] if len(sys.argv) > 1 else os.getcwd()

CH_R0 = "36,40,44,48,149,153,157,161,165"      # Region 0 как в wireless.js
CH_RU = "36-64,132-140,149-165"                # подпись RU как в padavan-ng
CH_R1 = "36,40,44,48"
CH_R3 = "149,153,157,161"

# код: (имя, подпись каналов 5 ГГц, каналы 2,4 ГГц)
COUNTRIES = {
    "RU": ("Russia",         CH_RU, "1-13"),
    "UA": ("Ukraine",        CH_R0, "1-13"),
    "BY": ("Belarus",        CH_R0, "1-13"),
    "KZ": ("Kazakhstan",     CH_R0, "1-13"),
    "UZ": ("Uzbekistan",     CH_R1, "1-11"),
    "DE": ("Germany",        CH_R1, "1-13"),
    "FR": ("France",         CH_R1, "1-13"),
    "IT": ("Italy",          CH_R1, "1-13"),
    "ES": ("Spain",          CH_R1, "1-13"),
    "PL": ("Poland",         CH_R1, "1-13"),
    "CZ": ("Czech Republic", CH_R1, "1-13"),
    "NL": ("Netherlands",    CH_R1, "1-13"),
    "SE": ("Sweden",         CH_R1, "1-13"),
    "FI": ("Finland",        CH_R1, "1-13"),
    "DK": ("Denmark",        CH_R1, "1-13"),
    "TR": ("Turkey",         CH_R1, "1-13"),
    "IL": ("Israel",         CH_R0, "1-13"),
    "AE": ("UAE",            CH_R0, "1-13"),
    "IN": ("India",          CH_R0, "1-13"),
    "BR": ("Brazil",         CH_R1, "1-13"),
    "AR": ("Argentina",      CH_R3, "1-13"),
    "ZA": ("South Africa",   CH_R1, "1-13"),
    "MX": ("Mexico",         CH_R0, "1-11"),
    "CA": ("Canada",         CH_R0, "1-11"),
    "PA": ("Panama",         CH_R0, "1-11"),
}

# что добавляем по умолчанию; другой набор - через NG_WIFI_REGIONS
DEFAULT = ["RU", "UA", "BY", "KZ"]

WANT = [c.strip().upper() for c in os.environ.get("NG_WIFI_REGIONS", ",".join(DEFAULT)).split(",")
        if c.strip()]

# набор каналов для RU в wireless.js (те же числа, что в padavan-ng)
JS_RU_ARRAY = "new Array(0, 36, 40, 44, 48, 52, 56, 60, 64, 132, 136, 140, 149, 153, 157, 161, 165)"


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


def rd(p):
    with open(p, encoding="utf-8", errors="surrogateescape", newline="") as f:
        return f.read()


def wr(p, s):
    with open(p, "w", encoding="utf-8", errors="surrogateescape", newline="") as f:
        f.write(s)


def edit(rel, fn):
    p = os.path.join(REPO, rel)
    if not os.path.exists(p):
        print("НЕТ ФАЙЛА    %s" % p)
        return
    raw = rd(p)
    crlf = "\r\n" in raw
    new = fn(raw.replace("\r\n", "\n"))
    if new is None:
        return
    wr(p, new.replace("\n", "\r\n") if crlf else new)


def add_options(rel, var, use_5g):
    def run(s):
        m = re.search(r'(<select name="%s"[^>]*>)(.*?)(</select>)' % re.escape(var), s, re.S)
        if not m:
            print("НЕ НАЙДЕНО   %s: select name=%s" % (os.path.basename(rel), var))
            return None

        body = m.group(2)
        have = set(re.findall(r'<option value="([A-Z]{2})"', body))
        om = re.search(r'^([ \t]*)<option value="[A-Z]{2}"', body, re.M)
        indent = om.group(1) if om else "\t" * 6

        added = []
        for code in WANT:
            if code not in COUNTRIES:
                print("ПРОПУЩЕН     %s: нет в таблице скрипта" % code)
                continue
            if code in have:
                continue
            name, ch5, ch2 = COUNTRIES[code]
            channels = ch5 if use_5g else ch2
            added.append((code,
                          '%s<option value="%s" <%% nvram_match_x("", "%s", "%s","selected"); %%>>%s (channels %s)</option>\n'
                          % (indent, code, var, code, name, channels)))

        if not added:
            print("уже есть     %s: %s" % (os.path.basename(rel), var))
            return None

        block = "".join(line for _, line in added)
        dm = re.search(r'^([ \t]*)<option value="DB".*\n', body, re.M)
        if dm:
            body = body[:dm.start()] + block + body[dm.start():]
        else:
            body = body.rstrip("\n") + "\n" + block

        print("сделано      %s: добавлено %d (%s)"
              % (os.path.basename(rel), len(added), ", ".join(c for c, _ in added)))
        return s[:m.start(2)] + body + s[m.end(2):]

    edit(rel, run)


def patch_js():
    def run(s):
        if "ng-port: RU wide" in s:
            print("уже есть     wireless.js: ветка RU")
            return None

        m = re.search(r'([ \t]*)if \(country == "AL" \|\|', s)
        if not m:
            print("НЕ НАЙДЕНО   wireless.js: начало списка Region 0 (country == \"AL\")")
            return None

        ins = ('%sif (country == "RU")\n'
               '%s\tchannels = %s; // ng-port: RU wide\n\n'
               '%selse if (country == "AL" ||'
               % (m.group(1), m.group(1), JS_RU_ARRAY, m.group(1)))
        s = s[:m.start()] + ins + s[m.end():]

        # RU больше не должен попадать в список Region 0
        s, n = re.subn(r'\n[ \t]*country == "RU" \|\|', '', s)
        if n != 1:
            print("ВНИМАНИЕ     wireless.js: RU в списке Region 0 найден %d раз" % n)

        print("сделано      wireless.js: ветка RU (%s), из Region 0 убран" % CH_RU)
        return s

    edit(JS_5G, run)


def git_reminder():
    if not os.path.isdir(os.path.join(REPO, ".git")):
        return
    files = [PAGE_5G, PAGE_2G, JS_5G]
    try:
        r = subprocess.run(["git", "-C", REPO, "status", "--porcelain", "--"] + files,
                           capture_output=True, text=True, timeout=20)
        head = subprocess.run(["git", "-C", REPO, "rev-parse", "--short=7", "HEAD"],
                              capture_output=True, text=True, timeout=20).stdout.strip()
    except Exception:
        return

    dirty = [l for l in r.stdout.splitlines() if l.strip()]
    if dirty:
        print("ВНИМАНИЕ: правка не закоммичена, версия образа возьмётся из git HEAD%s." % ((" (%s)" % head) if head else ""))
        print("           Перед сборкой: git add %s && git commit -m \"...\"" % " ".join(files))
    else:
        print("git: правка закоммичена%s" % ((" (HEAD %s)" % head) if head else ""))


add_options(PAGE_5G, "wl_country_code", True)
add_options(PAGE_2G, "rt_country_code", False)
if "RU" in WANT:
    patch_js()
else:
    print("пропущено    wireless.js: RU нет в наборе, ветка каналов не нужна")
git_reminder()

print("""
После прошивки: Wi-Fi 5 ГГц -> Region code -> Russia, в списке каналов
36,40,44,48,52,56,60,64,132,136,140,149,153,157,161,165 — как в padavan-ng.
Ukraine / Belarus / Kazakhstan -> 36,40,44,48,149,153,157,161,165.
Wi-Fi 2,4 ГГц: те же страны, каналы 1-13.

Проверить в nvram после применения настроек: wl_country_code и rt_country_code.
Другой набор кодов: NG_WIFI_REGIONS="RU,UA,PA" python3 port-wifi-region.py
""")
