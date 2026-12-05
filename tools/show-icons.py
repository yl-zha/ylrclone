#!/usr/bin/env python3
"""把 ICO 里的各个尺寸解码出来拼成一张对比图，方便肉眼检查。

ICO 的 DIB 段是 BGRA 且行自下而上，直接按 RGBA 读会颜色错乱，这里统一转一遍。
用法: python3 tools/show-icons.py <icon.ico> <输出png>
"""

import io
import struct
import sys

from PIL import Image


def decode_ico(path):
    data = open(path, "rb").read()
    reserved, kind, count = struct.unpack("<HHH", data[:6])
    assert reserved == 0 and kind == 1, "不是 ICO 文件"
    entries = []
    off = 6
    for _ in range(count):
        w, h, _, _, _, bpp, size, offset = struct.unpack("<BBBBHHII", data[off:off + 16])
        off += 16
        entries.append((w or 256, h or 256, bpp, size, offset))

    images = {}
    for w, h, bpp, size, offset in entries:
        blob = data[offset:offset + size]
        if blob[:8] == b"\x89PNG\r\n\x1a\n":
            images[w] = Image.open(io.BytesIO(blob)).convert("RGBA")
            continue
        header = struct.unpack("<IiiHHIIiiII", blob[:40])
        assert header[0] == 40, "不是 BITMAPINFOHEADER"
        height = abs(header[2]) // 2  # biHeight 存的是高度的两倍
        raw = blob[40:40 + w * height * 4]
        img = Image.frombytes("RGBA", (w, height), raw, "raw", "BGRA")
        images[w] = img.transpose(Image.FLIP_TOP_BOTTOM)
    return images


def main():
    path = sys.argv[1]
    out = sys.argv[2]
    images = decode_ico(path)
    sizes = sorted(images)
    zoom = 6
    sheet = Image.new("RGB", (sum(s * zoom for s in sizes) + 80, 256 * zoom + 20), (238, 240, 244))
    x = 10
    for size in sizes:
        big = images[size].resize((size * zoom, size * zoom), Image.NEAREST)
        bg = Image.new("RGB", big.size, (255, 255, 255))
        bg.paste(big, (0, 0), big)
        sheet.paste(bg, (x, 10))
        x += size * zoom + 10
    sheet.save(out)
    print("sizes:", sizes, "->", out)


if __name__ == "__main__":
    main()
