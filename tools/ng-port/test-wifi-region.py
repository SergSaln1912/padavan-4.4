#!/usr/bin/env python3
"""
Самопроверка port-wifi-region.py на копиях настоящей разметки и wireless.js.

  python3 test-wifi-region.py
"""
import os, re, shutil, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
PATCH = os.path.join(HERE, "port-wifi-region.py")

PAGE_5G = (
    "<html><body><form>\n"
    "                                                    <td>\n"
    "                                                        <select name=\"wl_country_code\" class=\"input\"\n"
    "                                                            onChange=\"return change_common_wl(this, 'WLANConfig11a', 'wl_country_code')\">\n"
    "                                                            <option value=\"US\" <% nvram_match_x(\"\", \"wl_country_code\"\n"
    "                                                                , \"US\" ,\"selected\"); %>>USA (channels\n"
    "                                                                36,40,44,48,149,153,157,161,165)</option>\n"
    "                                                            <option value=\"JP\" <% nvram_match_x(\"\", \"wl_country_code\"\n"
    "                                                                , \"JP\" ,\"selected\"); %>>Japan (channels 36,40,44,48)</option>\n"
    "                                                            <option value=\"DB\" <% nvram_match_x(\"\", \"wl_country_code\"\n"
    "                                                                , \"DB\" ,\"selected\"); %>>Debug (all channels)</option>\n"
    "                                                        </select>\n"
    "                                                    </td>\n"
    "</form></body></html>\n"
)

PAGE_2G = (
    "<html><body><form>\n"
    "                                                    <td>\n"
    "                                                        <select name=\"rt_country_code\" class=\"input\"\n"
    "                                                            onChange=\"return change_common_rt(this, 'WLANConfig11b', 'rt_country_code')\">\n"
    "                                                            <option value=\"US\" <% nvram_match_x(\"\", \"rt_country_code\"\n"
    "                                                                , \"US\" ,\"selected\"); %>>USA (channels 1-11)</option>\n"
    "                                                            <option value=\"RU\" <% nvram_match_x(\"\", \"rt_country_code\"\n"
    "                                                                , \"RU\" ,\"selected\"); %>>Russia (channels 1-13)</option>\n"
    "                                                            <option value=\"DB\" <% nvram_match_x(\"\", \"rt_country_code\"\n"
    "                                                                , \"DB\" ,\"selected\"); %>>Debug (all channels)</option>\n"
    "                                                        </select>\n"
    "                                                    </td>\n"
    "</form></body></html>\n"
)

JS = (
    "function insertChannelOption() {\n"
    "    var channels;\n"
    "    var country = document.form.wl_country_code.value;\n"
    "    var orig = document.form.wl_channel.value;\n"
    "    free_options(document.form.wl_channel);\n"
    "\n"
    "    if (country == \"AL\" ||\n"
    "        country == \"DZ\" ||\n"
    "        country == \"RO\" ||\n"
    "        country == \"RU\" ||\n"
    "        country == \"US\")\n"
    "        channels = new Array(0, 36, 40, 44, 48, 149, 153, 157, 161, 165); //Region 0\n"
    "\n"
    "    else if (country == \"JP\")\n"
    "        channels = new Array(0, 36, 40, 44, 48); //Region 9\n"
    "\n"
    "    add_options_x2(document.form.wl_channel, channels, channels, orig);\n"
    "}\n"
)


def make_tree(root):
    rc = os.path.join(root, "trunk", "user", "rc")
    www = os.path.join(root, "trunk", "user", "www", "n56u_ribbon_fixed")
    os.makedirs(rc)
    os.makedirs(www)
    open(os.path.join(rc, "ralink.c"), "w", encoding="utf-8").write("/* fixture */\n")
    open(os.path.join(www, "Advanced_Wireless_Content.asp"), "w", encoding="utf-8", newline="").write(PAGE_5G)
    open(os.path.join(www, "Advanced_Wireless2g_Content.asp"), "w", encoding="utf-8", newline="").write(PAGE_2G)
    open(os.path.join(www, "wireless.js"), "w", encoding="utf-8", newline="").write(JS)
    return www


def run(root, **extra):
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    env.pop("NG_WIFI_REGIONS", None)
    env.update(extra)
    return subprocess.run([sys.executable, PATCH, root], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", env=env)


def codes(path):
    return re.findall(r'<option value="([A-Z]{2})"', open(path, encoding="utf-8").read())


def main():
    tmp = os.path.join(HERE, "_selftest_region")
    shutil.rmtree(tmp, ignore_errors=True)
    fails = []

    try:
        www = make_tree(tmp)
        p5 = os.path.join(www, "Advanced_Wireless_Content.asp")
        p2 = os.path.join(www, "Advanced_Wireless2g_Content.asp")
        js = os.path.join(www, "wireless.js")

        r = run(tmp)
        if r.returncode != 0 or "НЕ НАЙДЕНО" in r.stdout or "НЕТ ФАЙЛА" in r.stdout:
            fails.append("первый запуск: %s" % ((r.stdout or "") + (r.stderr or "")).strip())

        c5, c2 = codes(p5), codes(p2)
        text5 = open(p5, encoding="utf-8").read()
        text2 = open(p2, encoding="utf-8").read()
        textjs = open(js, encoding="utf-8").read()

        for code in ("RU", "UA", "BY", "KZ"):
            if code not in c5:
                fails.append("5 ГГц: нет %s" % code)
        for code in ("UA", "BY", "KZ"):
            if code not in c2:
                fails.append("2,4 ГГц: нет %s" % code)
        if c2.count("RU") != 1:
            fails.append("2,4 ГГц: RU продублирован")

        if "Russia (channels 36-64,132-140,149-165)" not in text5:
            fails.append("5 ГГц: у RU не та подпись каналов")
        if "Ukraine (channels 36,40,44,48,149,153,157,161,165)" not in text5:
            fails.append("5 ГГц: у UA не та подпись каналов")
        if "Ukraine (channels 1-13)" not in text2:
            fails.append("2,4 ГГц: у UA не та подпись каналов")
        if "USA (channels" not in text5:
            fails.append("5 ГГц: пострадал существующий пункт US")
        if "Debug (all channels)</option>" not in text5 or "Debug (all channels)</option>" not in text2:
            fails.append("пункт Debug повреждён")

        if c5[-1] != "DB" or c2[-1] != "DB":
            fails.append("DB не последний")
        if len(c5) != len(set(c5)) or len(c2) != len(set(c2)):
            fails.append("появились дубли кодов")

        # JS: ветка RU с набором каналов ng, RU больше не в Region 0
        if textjs.count('country == "RU"') != 1:
            fails.append("wireless.js: RU встречается %d раз (ожидалось 1)" % textjs.count('country == "RU"'))
        if 'if (country == "RU")' not in textjs:
            fails.append("wireless.js: нет отдельной ветки RU")
        if "0, 36, 40, 44, 48, 52, 56, 60, 64, 132, 136, 140, 149, 153, 157, 161, 165" not in textjs:
            fails.append("wireless.js: неверный набор каналов RU")
        if textjs.index('if (country == "RU")') > textjs.index('if (country == "AL" ||'):
            fails.append("wireless.js: ветка RU стоит после списка Region 0")
        if 'else if (country == "AL" ||' not in textjs:
            fails.append("wireless.js: нарушена цепочка else if")

        # идемпотентность
        before = (text5, text2, textjs)
        r2 = run(tmp)
        if "сделано" in r2.stdout:
            fails.append("повторный запуск что-то изменил:\n%s" % r2.stdout.strip())
        if (open(p5, encoding="utf-8").read(), open(p2, encoding="utf-8").read(),
                open(js, encoding="utf-8").read()) != before:
            fails.append("файлы изменились при повторном запуске")

        # набор без RU: страницы патчатся, wireless.js не трогается
        tmp2 = os.path.join(tmp, "tree2")
        www2 = make_tree(tmp2)
        run(tmp2, NG_WIFI_REGIONS="PA")
        c5b = codes(os.path.join(www2, "Advanced_Wireless_Content.asp"))
        if "PA" not in c5b or "RU" in c5b:
            fails.append("NG_WIFI_REGIONS=PA: добавлен не только PA (%s)" % c5b)
        if "ng-port: RU wide" in open(os.path.join(www2, "wireless.js"), encoding="utf-8").read():
            fails.append("NG_WIFI_REGIONS=PA: wireless.js изменён, хотя RU не выбран")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    if fails:
        print("FAIL")
        for f in fails:
            print("  -", f)
        return 1

    print("PASS: RU с каналами как в padavan-ng, UA/BY/KZ в Region 0, "
          "wireless.js согласован, повторный запуск и NG_WIFI_REGIONS работают")
    return 0


if __name__ == "__main__":
    sys.exit(main())
