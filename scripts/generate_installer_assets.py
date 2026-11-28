"""Generate uncompressed 24-bit Windows BMP artwork for NSIS Setup Wizard."""

from pathlib import Path
import struct

ICONS_DIR = Path(__file__).resolve().parents[1] / "src-tauri" / "icons"


def write_bmp_24bit(
    output_path: Path,
    width: int,
    height: int,
    pixel_fn,
) -> None:
    row_stride = (width * 3 + 3) & ~3
    padding = b"\x00" * (row_stride - width * 3)
    pixel_bytes = bytearray()

    # BMP stores rows bottom-to-top in BGR order
    for y_from_bottom in range(height):
        y = height - 1 - y_from_bottom
        for x in range(width):
            r, g, b = pixel_fn(x, y, width, height)
            pixel_bytes.extend((b, g, r))
        pixel_bytes.extend(padding)

    file_header_size = 14
    dib_header_size = 40
    offset = file_header_size + dib_header_size
    total_size = offset + len(pixel_bytes)

    file_header = struct.pack("<2sIHHI", b"BM", total_size, 0, 0, offset)
    dib_header = struct.pack(
        "<IiiHHIIiiII",
        dib_header_size,
        width,
        height,
        1,
        24,
        0,
        len(pixel_bytes),
        2835,
        2835,
        0,
        0,
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_bytes(file_header + dib_header + bytes(pixel_bytes))


def sidebar_pixel(x: int, y: int, w: int, h: int) -> tuple[int, int, int]:
    t = y / max(1, h - 1)
    # Deep #0B0F17 canvas blending softly toward indigo #312E81 accent glow at bottom-left
    glow = max(0.0, 1.0 - ((x / w) ** 2 + ((1.0 - t) * 1.2) ** 2) ** 0.5)
    r = int(11 + 65 * glow * 0.65)
    g = int(15 + 70 * glow * 0.65)
    b = int(23 + 165 * glow * 0.75)
    if x >= w - 2:
        return (49, 46, 129)
    return (min(255, r), min(255, g), min(255, b))


def header_pixel(x: int, y: int, w: int, h: int) -> tuple[int, int, int]:
    tx = x / max(1, w - 1)
    r = int(11 + 38 * tx)
    g = int(15 + 35 * tx)
    b = int(23 + 95 * tx)
    if y >= h - 2:
        return (99, 102, 241)
    return (min(255, r), min(255, g), min(255, b))


if __name__ == "__main__":
    write_bmp_24bit(ICONS_DIR / "nsis-sidebar.bmp", 164, 314, sidebar_pixel)
    write_bmp_24bit(ICONS_DIR / "nsis-header.bmp", 150, 57, header_pixel)
    print("Generated NSIS installer BMP assets in", ICONS_DIR)
