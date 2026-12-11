#!/usr/bin/env python3
"""
RM2100: обновление zapret2 до актуальной версии (правило 42).

  python3 port-zapret2.py [--ver 1.0.8] [--no-net] [путь_к_padavan-4.4]

Что делает:
  1. В trunk/user/zapret/zapret2/Makefile меняет SRC_VER на нужную версию
     (по умолчанию 1.0.8).
  2. Удаляет устаревшие артефакты прошлой версии (zapret2-<старая> и её tar.gz),
     они не под контролем git и только мешают.
  3. Если есть сеть и не указан --no-net: скачивает новый архив, распаковывает
     и проверяет, что patches/*.patch накладываются (--dry-run). Патчи не
     применяются — только проверка.

Повторный запуск безопасен.
"""
import argparse, os, glob, re, subprocess, sys

MARK = os.path.join("trunk", "user", "zapret", "zapret2")
DEFAULT_VER = "1.0.8"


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
        if os.path.exists(os.path.join(c, MARK, "Makefile")):
            return c
    return None


def run(cmd, cwd=None, capture=True):
    return subprocess.run(cmd, cwd=cwd, shell=isinstance(cmd, str),
                          capture_output=capture, text=True, errors="replace")


def main():
    ap = argparse.ArgumentParser(add_help=True)
    ap.add_argument("repo", nargs="?", default=os.getcwd())
    ap.add_argument("--ver", default=DEFAULT_VER)
    ap.add_argument("--no-net", action="store_true")
    a = ap.parse_args()

    repo = find_repo(a.repo)
    if not repo:
        print("дерево padavan-4.4 не найдено (искали %s)." % os.path.join(MARK, "Makefile"))
        print("Укажите путь: python3 %s ~/prometeus/update/padavan-4.4" % os.path.basename(__file__))
        return 1

    d = os.path.join(repo, MARK)
    mf = os.path.join(d, "Makefile")
    print("дерево: %s" % repo)

    text = open(mf, encoding="utf-8", errors="surrogateescape", newline="").read()
    nl = "\r\n" if "\r\n" in text else "\n"

    m = re.search(r'(?m)^SRC_VER\s*=\s*(\S+)\s*$', text)
    if not m:
        print("НЕ НАЙДЕНО   Makefile: строка SRC_VER")
        return 1
    old = m.group(1)

    if old == a.ver:
        print("уже есть     Makefile: SRC_VER = %s" % old)
    else:
        text = text[:m.start()] + "SRC_VER = %s" % a.ver + text[m.end():]
        open(mf, "w", encoding="utf-8", errors="surrogateescape", newline="").write(text)
        print("сделано      Makefile: SRC_VER %s -> %s" % (old, a.ver))

    # устаревшие артефакты
    for pat in ("zapret2-*",):
        for p in glob.glob(os.path.join(d, pat)):
            base = os.path.basename(p)
            if base in ("Makefile", "patches"):
                continue
            if a.ver and base.startswith("zapret2-%s" % a.ver):
                continue
            r = run(["git", "-C", repo, "ls-files", "--error-unmatch", os.path.relpath(p, repo)])
            if r.returncode == 0:
                print("оставлено    %s (под контролем git)" % base)
                continue
            if os.path.isdir(p):
                import shutil
                shutil.rmtree(p, ignore_errors=True)
            else:
                os.remove(p)
            print("удалено      %s (артефакт прошлой версии)" % base)

    src = "zapret2-%s" % a.ver
    if a.no_net:
        print("""
Дальше (нужна сеть, вручную):

  cd %s
  make download_test extract_test
  cat patches/*.patch | patch --dry-run -d %s -N -p1 && echo "патчи ок"

или повторите скрипт без --no-net — он скачает архив и проверит патчи сам.
""" % (d, src))
        return 0

    # скачивание и проверка патчей
    tgz = os.path.join(d, "%s.tar.gz" % src)
    if not os.path.exists(os.path.join(d, src)):
        if not os.path.exists(tgz):
            url = "https://github.com/bol-van/zapret2/archive/refs/tags/v%s.tar.gz" % a.ver
            print("качаю        %s" % url)
            r = run(["wget", "-q", "-t3", "-T30", "--no-check-certificate", "-O", tgz, url])
            if r.returncode != 0 or not os.path.exists(tgz):
                print("НЕ СКАЧАЛОСЬ  архив (%s)" % (r.stderr or "").strip()[:200])
                os.path.exists(tgz) and os.remove(tgz)
                return 1
        print("распаковка   %s" % os.path.basename(tgz))
        r = run(["tar", "zxf", os.path.basename(tgz)], cwd=d)
        if r.returncode != 0:
            print("НЕ РАСПАКОВАЛОСЬ: %s" % (r.stderr or "").strip()[:200])
            return 1

    if not os.path.isdir(os.path.join(d, src)):
        print("НЕТ КАТАЛОГА %s — проверьте имя внутри архива" % src)
        return 1

    patches = sorted(glob.glob(os.path.join(d, "patches", "*.patch")))
    if not patches:
        print("патчей нет — накладывать нечего")
        return 0

    print("проверка патчей на %s (--dry-run, ничего не меняется):" % src)
    body = ""
    for p in patches:
        body += open(p, encoding="utf-8", errors="surrogateescape").read()
        if not body.endswith("\n"):
            body += "\n"
    r = subprocess.run(["patch", "--dry-run", "-N", "-p1"], cwd=os.path.join(d, src),
                       input=body, capture_output=True, text=True, errors="replace")
    out = ((r.stdout or "") + (r.stderr or "")).strip()
    if r.returncode == 0:
        print("  ок: все патчи накладываются")
    else:
        print("  ВНИМАНИЕ: патчи не накладываются на %s" % a.ver)
        for line in out.splitlines():
            print("    " + line)
        print("  нужно пересобрать patches/*.patch под новый исходник")

    print("""
Дальше:

  cd %s/..
  sh -n ../../zapret/zapret.sh && echo "zapret.sh ок"
  git add trunk/user/zapret/zapret2/Makefile tools/ng-port/port-zapret2.py tools/ng-port/test-zapret2.py
  git commit -m "zapret2: bump to %s (rule 42)"
  unset STAGEDIR
  make RM2100 2>&1 | tee build.log
""" % (d, a.ver))
    return 0


if __name__ == "__main__":
    sys.exit(main())
