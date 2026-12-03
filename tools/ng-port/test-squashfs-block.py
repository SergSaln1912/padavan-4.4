#!/usr/bin/env python3
"""
Самопроверка port-squashfs-block.py на копии строки из настоящего Makefile.

  python3 test-squashfs-block.py
"""
import os, shutil, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
PATCH = os.path.join(HERE, "port-squashfs-block.py")

MAKEFILE = (
    "KERNELZ\t\t= $(IMAGEDIR)/zImage\n"
    "RAMDISK\t\t= $(IMAGEDIR)/ramdisk\n"
    "IMAGE\t\t= $(IMAGEDIR)/$(CONFIG_FIRMWARE_PRODUCT_ID)_$(FIRMWARE_KERNEL_VER).$(FIRMWARE_ROOTFS_VER)-$(FIRMWARE_BUILDS_VER)$(if $(FIRMWARE_BUILDS_REV),_$(FIRMWARE_BUILDS_REV)).trx\n"
    "BOARD_DIR\t= $(ROOTDIR)/configs/boards/$(CONFIG_FIRMWARE_PRODUCT_ID)\n"
    "\n"
    "image:\n"
    "\t$(ROOTDIR)/tools/mksquashfs_xz/mksquashfs $(ROMFSDIR) $(RAMDISK) -all-root -no-exports -noappend -nopad -noI -no-xattrs -b 1M\n"
    "\t$(MKIMAGE_DIR)/mkimage -A mips -O linux -T filesystem -C lzma -a $(LOAD_ADDR) -e $(LOAD_ADDR) -n 'Linux' -d $(RAMDISK) $(KERNELZ)\n"
)

RALINK_C = "/* fixture */\nint get_wired_mac(int is_wan);\n"


def env_run(tmp, **extra):
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    env.pop("NG_SQUASHFS_BLOCK", None)
    env.update(extra)
    return subprocess.run([sys.executable, PATCH, tmp], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", env=env)


def block_of(text):
    for line in text.splitlines():
        if "mksquashfs_xz/mksquashfs" in line:
            parts = line.split()
            return parts[parts.index("-b") + 1]
    return None


def main():
    tmp = os.path.join(HERE, "_selftest_sqfs")
    shutil.rmtree(tmp, ignore_errors=True)
    fails = []

    try:
        os.makedirs(os.path.join(tmp, "trunk", "user", "rc"))
        os.makedirs(os.path.join(tmp, "trunk", "vendors", "Ralink"))
        open(os.path.join(tmp, "trunk", "user", "rc", "ralink.c"), "w", encoding="utf-8").write(RALINK_C)
        mk = os.path.join(tmp, "trunk", "vendors", "Ralink", "Makefile")
        open(mk, "w", encoding="utf-8", newline="").write(MAKEFILE)

        r = env_run(tmp)
        text = open(mk, encoding="utf-8").read()
        if r.returncode != 0 or "НЕ НАЙДЕНО" in r.stdout or "НЕТ ФАЙЛА" in r.stdout:
            fails.append("первый запуск: %s" % ((r.stdout or "") + (r.stderr or "")).strip())
        if block_of(text) != "128K":
            fails.append("после первого запуска блок %r, ожидался 128K" % block_of(text))
        if "-no-xattrs" not in text or "-noI" not in text:
            fails.append("потерялись другие ключи mksquashfs")
        if "mkimage" not in text:
            fails.append("испорчена следующая строка Makefile")

        r2 = env_run(tmp)
        if "уже есть" not in r2.stdout:
            fails.append("повторный запуск не сообщил «уже есть»: %s" % (r2.stdout or "").strip())
        if block_of(open(mk, encoding="utf-8").read()) != "128K":
            fails.append("повторный запуск изменил блок")

        r3 = env_run(tmp, NG_SQUASHFS_BLOCK="1M")
        if block_of(open(mk, encoding="utf-8").read()) != "1M":
            fails.append("возврат на 1M не сработал: %s" % (r3.stdout or "").strip())

        env_run(tmp, NG_SQUASHFS_BLOCK="256K")
        if block_of(open(mk, encoding="utf-8").read()) != "256K":
            fails.append("смена на 256K не сработала")

        r4 = env_run(tmp, NG_SQUASHFS_BLOCK="abc")
        if r4.returncode == 0:
            fails.append("неверный размер блока не отвергнут")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    if fails:
        print("FAIL")
        for f in fails:
            print("  -", f)
        return 1

    print("PASS: 1M -> 128K, повторный запуск без изменений, возврат на 1M и смена на 256K работают")
    return 0


if __name__ == "__main__":
    sys.exit(main())
