#!/usr/bin/env python3
"""Programmatic SVG & PNG icon generator for TuxGMA.

Builds `assets/icon.svg` (and root `icon.svg` symlink/copy if requested) using pure
XML (`xml.etree.ElementTree`) and renders `assets/icon_512.png` at 512x512 via
PySide6's `QSvgRenderer` + `QImage` + `QPainter` (with Pillow fallback).

Design concept:
- Deep graphite tactical squircle chassis (`#121417`) with elevated slate bevel (`#1A1D23`)
  and industrial corner brackets.
- Precision Source-inspired 8-tooth technical gear ring in cobalt blue (`#1E88E5` -> `#42A5F5`).
- Isometric `.gma` hexagonal cargo crate at center combined with minimalist geometric
  Tux Linux crest silhouette & amber-orange (`#F59E0B`) beak/chevron lock indicator.
"""

from __future__ import annotations

import math
import os
import sys
import xml.etree.ElementTree as ET
from pathlib import Path


def _gear_path(cx: float, cy: float, r_outer: float, r_root: float, teeth: int = 8) -> str:
    """Generate a crisp geometric mechanical gear SVG path."""
    pts: list[tuple[float, float]] = []
    step = (2.0 * math.pi) / teeth
    tooth_half = step * 0.19
    root_half = step * 0.31

    for i in range(teeth):
        base = i * step - math.pi / 2.0
        angles_radii = [
            (base - root_half, r_root),
            (base - tooth_half, r_outer),
            (base + tooth_half, r_outer),
            (base + root_half, r_root),
        ]
        for ang, rad in angles_radii:
            pts.append((cx + rad * math.cos(ang), cy + rad * math.sin(ang)))

    commands = [f"M {pts[0][0]:.2f} {pts[0][1]:.2f}"]
    for x, y in pts[1:]:
        commands.append(f"L {x:.2f} {y:.2f}")
    commands.append("Z")
    return " ".join(commands)


def _hex_points(cx: float, cy: float, radius: float) -> list[tuple[float, float]]:
    """Return 6 vertices of a pointy-top hexagon."""
    out: list[tuple[float, float]] = []
    for i in range(6):
        ang = math.radians(-90 + i * 60)
        out.append((cx + radius * math.cos(ang), cy + radius * math.sin(ang)))
    return out


def build_svg_bytes() -> bytes:
    """Construct the TuxGMA vector icon XML as UTF-8 SVG bytes."""
    ET.register_namespace("", "http://www.w3.org/2000/svg")
    svg = ET.Element(
        "svg",
        {
            "xmlns": "http://www.w3.org/2000/svg",
            "viewBox": "0 0 512 512",
            "width": "512",
            "height": "512",
        },
    )

    defs = ET.SubElement(svg, "defs")

    # Chassis gradient (#1A1D23 -> #121417)
    bg_grad = ET.SubElement(
        defs,
        "linearGradient",
        {"id": "chassisGrad", "x1": "0%", "y1": "0%", "x2": "100%", "y2": "100%"},
    )
    ET.SubElement(bg_grad, "stop", {"offset": "0%", "stop-color": "#1E222B"})
    ET.SubElement(bg_grad, "stop", {"offset": "55%", "stop-color": "#15181E"})
    ET.SubElement(bg_grad, "stop", {"offset": "100%", "stop-color": "#121417"})

    # Cobalt primary gradient (#42A5F5 -> #1E88E5 -> #1565C0)
    cobalt_grad = ET.SubElement(
        defs,
        "linearGradient",
        {"id": "cobaltGrad", "x1": "0%", "y1": "0%", "x2": "100%", "y2": "100%"},
    )
    ET.SubElement(cobalt_grad, "stop", {"offset": "0%", "stop-color": "#42A5F5"})
    ET.SubElement(cobalt_grad, "stop", {"offset": "50%", "stop-color": "#1E88E5"})
    ET.SubElement(cobalt_grad, "stop", {"offset": "100%", "stop-color": "#1565C0"})

    # Amber warning/action gradient (#FBBF24 -> #F59E0B -> #D97706)
    amber_grad = ET.SubElement(
        defs,
        "linearGradient",
        {"id": "amberGrad", "x1": "0%", "y1": "0%", "x2": "0%", "y2": "100%"},
    )
    ET.SubElement(amber_grad, "stop", {"offset": "0%", "stop-color": "#FBBF24"})
    ET.SubElement(amber_grad, "stop", {"offset": "100%", "stop-color": "#F59E0B"})

    # Subtle radial glow behind gear
    glow_grad = ET.SubElement(
        defs,
        "radialGradient",
        {"id": "coreGlow", "cx": "50%", "cy": "50%", "r": "48%"},
    )
    ET.SubElement(
        glow_grad, "stop", {"offset": "0%", "stop-color": "#1E88E5", "stop-opacity": "0.26"}
    )
    ET.SubElement(
        glow_grad, "stop", {"offset": "70%", "stop-color": "#1E88E5", "stop-opacity": "0.06"}
    )
    ET.SubElement(
        glow_grad, "stop", {"offset": "100%", "stop-color": "#121417", "stop-opacity": "0.0"}
    )

    # 1. Outer tactical squircle chassis
    ET.SubElement(
        svg,
        "rect",
        {
            "x": "16",
            "y": "16",
            "width": "480",
            "height": "480",
            "rx": "96",
            "ry": "96",
            "fill": "url(#chassisGrad)",
            "stroke": "#2A2F3A",
            "stroke-width": "6",
        },
    )

    # Inner recessed panel frame
    ET.SubElement(
        svg,
        "rect",
        {
            "x": "38",
            "y": "38",
            "width": "436",
            "height": "436",
            "rx": "76",
            "ry": "76",
            "fill": "none",
            "stroke": "#232834",
            "stroke-width": "2",
            "stroke-dasharray": "14 8",
        },
    )

    # Ambient core glow
    ET.SubElement(
        svg,
        "circle",
        {"cx": "256", "cy": "256", "r": "215", "fill": "url(#coreGlow)"},
    )

    # 2. Tactical HUD corner reticles (Amber #F59E0B accents)
    corner_paths = [
        "M 68 108 L 68 76 Q 68 68 76 68 L 108 68",
        "M 404 68 L 436 68 Q 444 68 444 76 L 444 108",
        "M 68 404 L 68 436 Q 68 444 76 444 L 108 444",
        "M 404 444 L 436 444 Q 444 444 444 436 L 444 404",
    ]
    for cp in corner_paths:
        ET.SubElement(
            svg,
            "path",
            {
                "d": cp,
                "fill": "none",
                "stroke": "#F59E0B",
                "stroke-width": "5",
                "stroke-linecap": "round",
                "opacity": "0.88",
            },
        )

    # 3. Source-inspired 10-tooth precision gear outer ring
    gear_d = _gear_path(256.0, 256.0, r_outer=196.0, r_root=168.0, teeth=10)
    ET.SubElement(
        svg,
        "path",
        {
            "d": gear_d,
            "fill": "url(#cobaltGrad)",
            "stroke": "#64B5F6",
            "stroke-width": "2.5",
            "stroke-linejoin": "round",
        },
    )

    # Inner cutout of the gear creating a bold industrial ring
    ET.SubElement(
        svg,
        "circle",
        {
            "cx": "256",
            "cy": "256",
            "r": "138",
            "fill": "#121417",
            "stroke": "#2A2F3A",
            "stroke-width": "5",
        },
    )

    # Technical degree ticks around inner ring
    for i in range(12):
        ang = math.radians(i * 30)
        r1 = 125.0
        r2 = 133.0
        x1, y1 = 256.0 + r1 * math.cos(ang), 256.0 + r1 * math.sin(ang)
        x2, y2 = 256.0 + r2 * math.cos(ang), 256.0 + r2 * math.sin(ang)
        ET.SubElement(
            svg,
            "line",
            {
                "x1": f"{x1:.2f}",
                "y1": f"{y1:.2f}",
                "x2": f"{x2:.2f}",
                "y2": f"{y2:.2f}",
                "stroke": "#F59E0B" if i % 3 == 0 else "#2A2F3A",
                "stroke-width": "3" if i % 3 == 0 else "2",
                "stroke-linecap": "round",
            },
        )

    # 4. Isometric .GMA Crate + Geometric Tux Linux Crest inside the core
    cx, cy = 256.0, 262.0
    hx = _hex_points(cx, cy, 102.0)
    # Top face of isometric crate (hx[5], hx[0], hx[1], center)
    top_pts = f"{hx[5][0]:.2f},{hx[5][1]:.2f} {hx[0][0]:.2f},{hx[0][1]:.2f} {hx[1][0]:.2f},{hx[1][1]:.2f} {cx:.2f},{cy:.2f}"
    # Left face of crate
    left_pts = f"{hx[5][0]:.2f},{hx[5][1]:.2f} {cx:.2f},{cy:.2f} {hx[3][0]:.2f},{hx[3][1]:.2f} {hx[4][0]:.2f},{hx[4][1]:.2f}"
    # Right face of crate
    right_pts = f"{cx:.2f},{cy:.2f} {hx[1][0]:.2f},{hx[1][1]:.2f} {hx[2][0]:.2f},{hx[2][1]:.2f} {hx[3][0]:.2f},{hx[3][1]:.2f}"

    # Crate faces
    ET.SubElement(svg, "polygon", {"points": top_pts, "fill": "#222733"})
    ET.SubElement(svg, "polygon", {"points": left_pts, "fill": "#1A1D23"})
    ET.SubElement(svg, "polygon", {"points": right_pts, "fill": "#15181E"})

    # Stylized Tux geometric hood & white/light-slate belly integrated into crate front
    # Hood dome rising cleanly above crate center
    ET.SubElement(
        svg,
        "path",
        {
            "d": "M 206 238 C 206 184, 306 184, 306 238 L 316 306 C 316 334, 288 350, 256 350 C 224 350, 196 334, 196 306 Z",
            "fill": "#121417",
            "stroke": "#1E88E5",
            "stroke-width": "4",
        },
    )

    # Tux geometric chest shield (clean crisp off-white/ice-blue tactical plate)
    ET.SubElement(
        svg,
        "path",
        {
            "d": "M 222 262 C 222 242, 290 242, 290 262 L 294 308 C 294 328, 276 338, 256 338 C 236 338, 218 328, 218 308 Z",
            "fill": "#E2E8F0",
        },
    )

    # Crisp geometric eyes (illuminated cobalt visor dots)
    ET.SubElement(svg, "circle", {"cx": "237", "cy": "224", "r": "7.5", "fill": "#42A5F5"})
    ET.SubElement(svg, "circle", {"cx": "275", "cy": "224", "r": "7.5", "fill": "#42A5F5"})
    ET.SubElement(svg, "circle", {"cx": "239", "cy": "222", "r": "2.5", "fill": "#FFFFFF"})
    ET.SubElement(svg, "circle", {"cx": "277", "cy": "222", "r": "2.5", "fill": "#FFFFFF"})

    # Geometric Tux beak / GMA lock diamond in Amber (#F59E0B)
    ET.SubElement(
        svg,
        "polygon",
        {
            "points": "256,232 278,246 256,262 234,246",
            "fill": "url(#amberGrad)",
            "stroke": "#121417",
            "stroke-width": "2.5",
            "stroke-linejoin": "round",
        },
    )

    # Tux amber feet / crate bottom clamps
    ET.SubElement(
        svg,
        "path",
        {
            "d": "M 206 344 L 238 344 L 244 358 L 200 358 Z",
            "fill": "url(#amberGrad)",
        },
    )
    ET.SubElement(
        svg,
        "path",
        {
            "d": "M 274 344 L 306 344 L 312 358 L 268 358 Z",
            "fill": "url(#amberGrad)",
        },
    )

    # Isometric outer wireframe border of the .gma hex crate
    outer_hex_str = " ".join(f"{x:.2f},{y:.2f}" for x, y in hx)
    ET.SubElement(
        svg,
        "polygon",
        {
            "points": outer_hex_str,
            "fill": "none",
            "stroke": "#1E88E5",
            "stroke-width": "5",
            "stroke-linejoin": "round",
        },
    )

    # GMA binary stripe indicator on belly shield (3 crisp bars)
    ET.SubElement(
        svg,
        "rect",
        {"x": "236", "y": "284", "width": "40", "height": "6", "rx": "3", "fill": "#1E88E5"},
    )
    ET.SubElement(
        svg,
        "rect",
        {"x": "242", "y": "297", "width": "28", "height": "6", "rx": "3", "fill": "#121417"},
    )
    ET.SubElement(
        svg,
        "rect",
        {"x": "246", "y": "310", "width": "20", "height": "6", "rx": "3", "fill": "#F59E0B"},
    )

    xml_body = ET.tostring(svg, encoding="utf-8", xml_declaration=True)
    return xml_body


def render_svg_to_png(svg_bytes: bytes, png_path: Path, size: int = 512) -> None:
    """Render SVG bytes into a high-resolution RGBA PNG using PySide6 QSvgRenderer."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QByteArray, QRectF, Qt
    from PySide6.QtGui import QGuiApplication, QImage, QPainter
    from PySide6.QtSvg import QSvgRenderer

    app = QGuiApplication.instance()
    owns_app = False
    if app is None:
        app = QGuiApplication(sys.argv[:1])
        owns_app = True

    try:
        renderer = QSvgRenderer(QByteArray(svg_bytes))
        if not renderer.isValid():
            raise RuntimeError("Generated SVG failed QSvgRenderer validation.")

        image = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(Qt.GlobalColor.transparent)

        painter = QPainter(image)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        renderer.render(painter, QRectF(0, 0, float(size), float(size)))
        painter.end()

        png_path.parent.mkdir(parents=True, exist_ok=True)
        if not image.save(str(png_path), "PNG"):
            raise RuntimeError(f"Failed to save PNG icon to {png_path}")
    finally:
        if owns_app and app is not None:
            app.quit()


def ensure_project_icons(project_root: Path | None = None) -> tuple[Path, Path]:
    """Generate `assets/icon.svg` and `assets/icon_512.png` (and root copies for GitHub/desktop convenience)."""
    if project_root is None:
        project_root = Path(__file__).resolve().parent.parent

    assets_dir = project_root / "assets"
    assets_dir.mkdir(parents=True, exist_ok=True)

    svg_path = assets_dir / "icon.svg"
    png_path = assets_dir / "icon_512.png"

    svg_bytes = build_svg_bytes()
    svg_path.write_bytes(svg_bytes)
    render_svg_to_png(svg_bytes, png_path, size=512)

    # Also write root-level icon.svg and icon_512.png so both `assets/` and project root work seamlessly
    (project_root / "icon.svg").write_bytes(svg_bytes)
    (project_root / "icon_512.png").write_bytes(png_path.read_bytes())

    return svg_path, png_path


if __name__ == "__main__":
    svg_out, png_out = ensure_project_icons()
    print(f"Generated SVG icon: {svg_out} ({svg_out.stat().st_size} bytes)")
    print(f"Generated PNG icon: {png_out} ({png_out.stat().st_size} bytes)")
