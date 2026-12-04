"""Workshop preview icon validation and 512x512 JPEG/PNG processor."""

from __future__ import annotations

import io
from pathlib import Path

from PIL import Image, ImageOps

MAX_WORKSHOP_ICON_BYTES = 1024 * 1024  # 1 MiB limit enforced by Garry's Mod / Steam UGC
TARGET_ICON_SIZE = (512, 512)


def process_workshop_icon(
    source_path: Path,
    dest_path: Path,
    *,
    mode: str = "crop",
    output_format: str = "JPEG",
    background_hex: str = "#121417",
) -> tuple[Path, int, tuple[int, int]]:
    """Resize and convert an image to a Workshop-compliant 512x512 JPEG or PNG.

    Note: `gmpublish_linux` strictly expects a baseline 512x512 JPEG <= 1 MiB,
    while `steamcmd` accepts 512x512 JPEG or PNG <= 1 MiB.

    Returns `(dest_path, byte_size, original_dimensions)`.
    """
    if not source_path.is_file():
        raise FileNotFoundError(f"Icon file not found: {source_path}")

    with Image.open(source_path) as raw_img:
        orig_size = raw_img.size
        img = ImageOps.exif_transpose(raw_img)

        if mode == "pad":
            img_rgba = img.convert("RGBA")
            img_rgba.thumbnail(TARGET_ICON_SIZE, Image.Resampling.LANCZOS)
            canvas = Image.new("RGBA", TARGET_ICON_SIZE, background_hex)
            offset = (
                (TARGET_ICON_SIZE[0] - img_rgba.width) // 2,
                (TARGET_ICON_SIZE[1] - img_rgba.height) // 2,
            )
            canvas.paste(img_rgba, offset, img_rgba)
            processed = canvas
        elif mode == "stretch":
            processed = img.convert("RGBA").resize(TARGET_ICON_SIZE, Image.Resampling.LANCZOS)
        else:
            # Default: center-crop preserving aspect ratio ("crop")
            processed = ImageOps.fit(
                img.convert("RGBA"),
                TARGET_ICON_SIZE,
                method=Image.Resampling.LANCZOS,
                centering=(0.5, 0.5),
            )

        fmt = output_format.upper()
        if fmt in ("JPG", "JPEG"):
            # Composite alpha onto deep graphite before saving baseline (non-progressive) JPEG
            rgb_bg = Image.new("RGB", TARGET_ICON_SIZE, background_hex)
            rgb_bg.paste(processed, (0, 0), processed)

            quality = 95
            payload = b""
            while quality >= 60:
                buf = io.BytesIO()
                # subsampling=2 (4:2:0 chroma) + progressive=False is strictly required by Garry's Mod's gmpublish
                rgb_bg.save(
                    buf,
                    format="JPEG",
                    quality=quality,
                    subsampling=2,
                    progressive=False,
                    optimize=True,
                )
                payload = buf.getvalue()
                if len(payload) <= MAX_WORKSHOP_ICON_BYTES:
                    break
                quality -= 5
        elif fmt == "PNG":
            buf = io.BytesIO()
            processed.save(buf, format="PNG", optimize=True)
            payload = buf.getvalue()
            if len(payload) > MAX_WORKSHOP_ICON_BYTES:
                # Automatically fall back to quantized 256-color PNG or JPEG if > 1 MiB
                quant = processed.quantize(colors=256)
                buf2 = io.BytesIO()
                quant.save(buf2, format="PNG", optimize=True)
                payload = buf2.getvalue()
        else:
            raise ValueError(f"Unsupported output icon format: {output_format}")

        dest_path.parent.mkdir(parents=True, exist_ok=True)
        dest_path.write_bytes(payload)
        return dest_path, len(payload), orig_size
