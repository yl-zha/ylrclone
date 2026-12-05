#!/usr/bin/env python3
"""从源图生成 ylrclone 的整套图标（透明 PNG 多尺寸 + 多分辨率 ICO）。

源图是一张白底大图，直接当图标用会在深色界面/任务栏上出现一块白方块。
这里按「蓝色 logo 形状不透明，logo 内部的镂空和文字挖空」的语义重绘：
  1. 用洪水填充把「与画布边缘连通的白」判定为外部背景；
  2. 剩下的白（旋涡中间的洞、文字笔画）是 logo 内部的镂空，也挖成透明；
  3. 蓝色部分按抗锯齿边缘算 alpha，输出透明底图标；
  4. 文字在 32px 以下完全糊成一团，小尺寸自动抹掉。

用法: python3 tools/make-icons.py assets/logo-source.png src-tauri/icons
"""

import os
import struct
import sys
from collections import deque

from PIL import Image

BLUE = (0, 79, 152)


def is_near_white(c, threshold=235):
    return c[0] >= threshold and c[1] >= threshold and c[2] >= threshold


def extract_mask(src: Image.Image):
    """返回 (alpha 图, 内部镂空标记)。

    alpha: logo 蓝色形状的覆盖度（0=透明，255=实心蓝）
    hole:  logo 内部被挖空的白（旋涡洞、文字）
    """
    src = src.convert("RGB")
    w, h = src.size
    px = src.load()

    # 1. 从画布边界洪水填充白色 -> 外部背景
    outside = bytearray(w * h)
    queue = deque()
    for x in range(w):
        for y in (0, h - 1):
            i = y * w + x
            if not outside[i] and is_near_white(px[x, y]):
                outside[i] = 1
                queue.append((x, y))
    for y in range(h):
        for x in (0, w - 1):
            i = y * w + x
            if not outside[i] and is_near_white(px[x, y]):
                outside[i] = 1
                queue.append((x, y))
    while queue:
        x, y = queue.popleft()
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nx, ny = x + dx, y + dy
            if 0 <= nx < w and 0 <= ny < h:
                i = ny * w + nx
                if not outside[i] and is_near_white(px[nx, ny]):
                    outside[i] = 1
                    queue.append((nx, ny))

    # 2. 剩余的白 = 内部镂空
    hole = bytearray(w * h)
    for y in range(h):
        row = y * w
        for x in range(w):
            if not outside[row + x] and is_near_white(px[x, y]):
                hole[row + x] = 1

    # 3. 蓝色覆盖度：把像素投影到 WHITE->BLUE 轴上
    #    纯白 -> 0（透明），纯蓝 -> 1（实心），中间值就是抗锯齿边缘
    white = (254, 254, 254)
    vec = (BLUE[0] - white[0], BLUE[1] - white[1], BLUE[2] - white[2])
    denom = vec[0] ** 2 + vec[1] ** 2 + vec[2] ** 2
    alpha = Image.new("L", (w, h), 0)
    ap = alpha.load()
    for y in range(h):
        row = y * w
        for x in range(w):
            if outside[row + x] or hole[row + x]:
                continue
            c = px[x, y]
            p0 = (c[0] - white[0], c[1] - white[1], c[2] - white[2])
            t = (p0[0] * vec[0] + p0[1] * vec[1] + p0[2] * vec[2]) / denom
            ap[x, y] = max(0, min(255, int(round(t * 255))))

    return alpha, hole


def compose(src: Image.Image, alpha: Image.Image) -> Image.Image:
    """合成 RGBA：蓝色实体 + 抗锯齿边缘半透明。"""
    src = src.convert("RGB")
    out = Image.new("RGBA", src.size)
    op, ap = out.load(), alpha.load()
    for y in range(src.size[1]):
        for x in range(src.size[0]):
            a = ap[x, y]
            if a == 0:
                continue
            c = src.getpixel((x, y))
            op[x, y] = (c[0], c[1], c[2], a)
    return out


def fill_blue(rgba: Image.Image, box) -> Image.Image:
    """把小尺寸下糊成一团的文字区域填回蓝色。"""
    x0, y0, x1, y1 = box
    patch = Image.new("RGBA", (x1 - x0, y1 - y0), BLUE + (255,))
    rgba.paste(patch, (x0, y0))
    return rgba


def write_ico(images, path):
    """写多分辨率 ICO（BMP/DIB 格式，32bpp）。"""
    entries = []
    blobs = []
    offset = 6 + 16 * len(images)
    for size, img in images:
        img = img.convert("RGBA").resize((size, size), Image.LANCZOS)
        w = h = size
        header = struct.pack("<IiiHHIIiiII", 40, w, h * 2, 1, 32, 0, 0, 0, 0, 0, 0)
        pixels = img.tobytes()
        stride = w * 4
        rows = [pixels[y * stride:(y + 1) * stride] for y in range(h)]
        # ICO 的 DIB 存 BGRA（alpha 在最后），行自下而上
        bgra = b"".join(
            b"".join(bytes((row[i + 2], row[i + 1], row[i], row[i + 3])) for i in range(0, len(row), 4))
            for row in reversed(rows)
        )
        mask_stride = ((w + 31) // 32) * 4
        mask = b"\x00" * (mask_stride * h)
        data = header + bgra + mask
        entries.append((size, len(data), offset))
        blobs.append(data)
        offset += len(data)

    out = bytearray(struct.pack("<HHH", 0, 1, len(images)))
    for size, size_bytes, off in entries:
        out += struct.pack(
            "<BBBBHHII",
            size if size < 256 else 0,
            size if size < 256 else 0,
            0, 0, 1, 32, size_bytes, off,
        )
    for blob in blobs:
        out += blob
    with open(path, "wb") as fh:
        fh.write(bytes(out))


def main():
    src_path, out_dir = sys.argv[1], sys.argv[2]
    os.makedirs(out_dir, exist_ok=True)

    src = Image.open(src_path)
    alpha, _hole = extract_mask(src)
    rgba = compose(src, alpha)

    # 文字区域（源图 2048 坐标）：32px 以下不可读，小尺寸抹掉
    scale = src.size[0] / 2048.0
    text_box = (
        int(755 * scale), int(1560 * scale),
        int(1300 * scale), int(1700 * scale),
    )

    big = rgba.crop(rgba.getchannel("A").getbbox())

    small = fill_blue(rgba.copy(), text_box)
    small = small.crop(small.getchannel("A").getbbox())

    big_256 = big.resize((256, 256), Image.LANCZOS)
    big_256.save(os.path.join(out_dir, "icon.png"))
    big_256.save(os.path.join(out_dir, "128x128@2x.png"))
    big_128 = big.resize((128, 128), Image.LANCZOS)
    big_128.save(os.path.join(out_dir, "128x128.png"))
    big_64 = big.resize((64, 64), Image.LANCZOS)
    big_64.save(os.path.join(out_dir, "64x64.png"))
    big_32 = big.resize((32, 32), Image.LANCZOS)
    big_32.save(os.path.join(out_dir, "32x32.png"))

    ico_images = [
        (16, small.resize((16, 16), Image.LANCZOS)),
        (24, small.resize((24, 24), Image.LANCZOS)),
        (32, small.resize((32, 32), Image.LANCZOS)),
        (48, small.resize((48, 48), Image.LANCZOS)),
        (64, big_64),
        (128, big_128),
        (256, big_256),
    ]
    write_ico(ico_images, os.path.join(out_dir, "icon.ico"))

    print("written to", out_dir)
    for name in sorted(os.listdir(out_dir)):
        p = os.path.join(out_dir, name)
        print(" ", name, os.path.getsize(p))


if __name__ == "__main__":
    main()
