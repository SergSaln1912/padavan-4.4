#!/usr/bin/env python3
"""
Показать параметры squashfs внутри собранного образа (.trx).

  python3 check-squashfs-block.py <файл.trx>

Ищет суперблок squashfs (магия "hsqs") в файле и печатает размер блока,
сжатие, версию и число inode. Нужен, чтобы убедиться, что правило 36 сработало:
блок должен стать 131072 байта (128 КБ) вместо 1048576 (1 МБ).
"""
import os, struct, sys

COMPRESSION = {1: "gzip", 2: "lzma", 3: "lzo", 4: "xz", 5: "lz4", 6: "zstd"}
# magic, inodes, mkfs_time, block_size, fragments -> 5 x u32 (20 байт)
# compression, block_log, flags, no_ids, s_major, s_minor -> 6 x u16 (12 байт)
SB_FMT = "<IIIIIHHHHHH"
SB_LEN = struct.calcsize(SB_FMT)


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return 1

    path = sys.argv[1]
    if not os.path.exists(path):
        print("НЕТ ФАЙЛА    %s" % path)
        return 1

    size = os.path.getsize(path)
    data = open(path, "rb").read()

    found = []
    pos = data.find(b"hsqs")
    while pos >= 0:
        if pos + SB_LEN <= len(data):
            magic, inodes, mtime, block, frags, comp, blog, flags, no_ids, major, minor = \
                struct.unpack(SB_FMT, data[pos:pos + SB_LEN])
            if block and (block & (block - 1)) == 0 and 4096 <= block <= 1048576:
                found.append((pos, inodes, mtime, block, frags, comp, blog, major, minor))
        pos = data.find(b"hsqs", pos + 4)

    print("файл: %s (%d байт)" % (path, size))
    if not found:
        print("суперблок squashfs не найден (образ не squashfs или упакован иначе)")
        return 1

    for (pos, inodes, mtime, block, frags, comp, blog, major, minor) in found:
        print()
        print("  смещение:    0x%X" % pos)
        print("  размер блока: %d байт (%d КБ)" % (block, block // 1024))
        print("  сжатие:      %s" % COMPRESSION.get(comp, "неизвестно (%d)" % comp))
        print("  версия:      %d.%d" % (major, minor))
        print("  inode:       %d" % inodes)
        print("  фрагментов:  %d" % frags)
        print("  лог блока:   %d" % blog)
        print("  время:       %s" % _ts(mtime))

    blocks = sorted({f[3] for f in found})
    print()
    if blocks == [131072]:
        print("ИТОГ: блок 128 КБ - правило 36 применилось")
    elif blocks == [1048576]:
        print("ИТОГ: блок 1 МБ - правило 36 не применено (или образ старый)")
    else:
        print("ИТОГ: блок(и) %s" % ", ".join("%d байт" % b for b in blocks))
    return 0


def _ts(t):
    import datetime
    try:
        return datetime.datetime.fromtimestamp(t).strftime("%Y-%m-%d %H:%M:%S")
    except Exception:
        return str(t)


if __name__ == "__main__":
    sys.exit(main())
