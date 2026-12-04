#!/usr/bin/env python3
"""Comprehensive verification suite for TuxGMA (GMAD v3, LZMA, Whitelist, VDF, Icons, and Offscreen Qt6 UI)."""

from __future__ import annotations

import json
import lzma
import os
import struct
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from PIL import Image

from main import parse_args
from tuxgma.core.config import AppConfig
from tuxgma.core.desktop import clean_host_env
from tuxgma.core.gma import (
    GMAError,
    GMAWhitelistError,
    extract_gma,
    inspect_gma,
    pack_gma,
    verify_gma_crc,
)
from tuxgma.core.icon_utils import process_workshop_icon
from tuxgma.core.steam_paths import (
    parse_library_folders_vdf,
    parse_steam_login_user,
    resolve_gmod_binaries,
    scan_subscribed_addons,
)
from tuxgma.core.vdf import build_workshop_item_vdf, parse_vdf
from tuxgma.core.whitelist import is_whitelisted, scan_addon_directory


class TuxGMACoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self._xdg_tmp = tempfile.TemporaryDirectory(prefix="tuxgma_test_xdg_")
        self._prev_xdg = os.environ.get("XDG_CONFIG_HOME")
        os.environ["XDG_CONFIG_HOME"] = self._xdg_tmp.name

    def tearDown(self) -> None:
        if self._prev_xdg is None:
            os.environ.pop("XDG_CONFIG_HOME", None)
        else:
            os.environ["XDG_CONFIG_HOME"] = self._prev_xdg
        self._xdg_tmp.cleanup()

    def test_whitelist_rules_and_ignored_files(self) -> None:
        self.assertTrue(is_whitelisted("lua/autorun/server/sv_init.lua"))
        self.assertTrue(is_whitelisted("materials/models/weapons/v_rifle.vmt"))
        self.assertTrue(is_whitelisted("models/weapons/w_rifle.dx90.vtx"))
        self.assertTrue(is_whitelisted("maps/gm_construct_tux.bsp"))
        self.assertTrue(is_whitelisted("maps/thumb/gm_construct_tux.png"))
        self.assertTrue(is_whitelisted("sound/weapons/laser_fire.ogg"))
        self.assertTrue(is_whitelisted("gamemodes/tuxrp/tuxrp.txt"))
        self.assertTrue(is_whitelisted("gamemodes/tuxrp/gamemode/init.lua"))

        # Blocked files
        self.assertFalse(is_whitelisted("lua/exploit.dll"))
        self.assertFalse(is_whitelisted("README.txt"))
        self.assertFalse(is_whitelisted("sounds/wrong_plural.wav"))
        self.assertFalse(is_whitelisted("../etc/passwd"))

    def test_pack_inspect_verify_and_extract_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            addon_src = tmp_path / "tux_laser_swep"
            (addon_src / "lua" / "weapons").mkdir(parents=True)
            (addon_src / "materials" / "vgui" / "entities").mkdir(parents=True)
            (addon_src / ".git").mkdir(parents=True)

            lua_code = b'SWEP.PrintName = "Tux Cobalt Laser"\nSWEP.Author = "TuxGMA"\n'
            vmt_code = b'"UnlitGeneric"\n{\n\t"$basetexture" "vgui/entities/tux_laser"\n}\n'

            (addon_src / "lua" / "weapons" / "weapon_tux_laser.lua").write_bytes(lua_code)
            (addon_src / "materials" / "vgui" / "entities" / "tux_laser.vmt").write_bytes(vmt_code)
            # Ignored dev clutter that must be auto-filtered cleanly
            (addon_src / ".git" / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
            (addon_src / "source_art.psd").write_bytes(b"PSD_DUMMY")
            (addon_src / "Thumbs.db").write_bytes(b"THUMBS")

            scan = scan_addon_directory(addon_src)
            self.assertEqual(len(scan.valid_files), 2)
            self.assertGreaterEqual(len(scan.ignored_files), 2)
            self.assertEqual(len(scan.invalid_files), 0)

            out_gma = tmp_path / "tux_laser_swep.gma"
            packed_info = pack_gma(
                addon_src,
                out_gma,
                title="Tux Cobalt Laser SWEP",
                description="Pure Python GMAD v3 test addon",
                addon_type="weapon",
                tags=["fun", "realism"],
                author="LinuxCreator",
            )
            self.assertTrue(out_gma.is_file())
            self.assertEqual(packed_info.file_count, 2)

            # Inspect & Verify CRC32
            inspected = inspect_gma(out_gma)
            self.assertEqual(inspected.title, "Tux Cobalt Laser SWEP")
            self.assertEqual(inspected.addon_type, "weapon")
            self.assertEqual(inspected.tags, ["fun", "realism"])
            self.assertEqual(inspected.author, "LinuxCreator")

            crc_ok, crc_errs = verify_gma_crc(out_gma)
            self.assertTrue(crc_ok, crc_errs)

            # Extract & compare byte-for-byte
            extract_dir = tmp_path / "extracted"
            extracted_files = extract_gma(out_gma, extract_dir, write_addon_json=True)
            self.assertEqual(len(extracted_files), 3)  # 2 payload files + synthesized addon.json
            self.assertEqual(
                (extract_dir / "lua" / "weapons" / "weapon_tux_laser.lua").read_bytes(),
                lua_code,
            )
            self.assertEqual(
                (extract_dir / "materials" / "vgui" / "entities" / "tux_laser.vmt").read_bytes(),
                vmt_code,
            )
            synth_aj = json.loads((extract_dir / "addon.json").read_text(encoding="utf-8"))
            self.assertEqual(synth_aj["type"], "weapon")

    def test_whitelist_rejection_when_strict(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            bad_addon = tmp_path / "bad_addon"
            (bad_addon / "lua").mkdir(parents=True)
            (bad_addon / "lua" / "ok.lua").write_text("print('ok')\n", encoding="utf-8")
            (bad_addon / "malware.exe").write_bytes(b"MZ_BLOCKED")

            with self.assertRaises(GMAWhitelistError):
                pack_gma(bad_addon, tmp_path / "out.gma")

    def test_valve_lzma_workshop_bin_decompression(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            src = tmp_path / "mini_addon"
            (src / "lua").mkdir(parents=True)
            (src / "lua" / "init.lua").write_text("MsgN('Hello LZMA')\n", encoding="utf-8")
            raw_gma = tmp_path / "raw.gma"
            pack_gma(src, raw_gma, title="LZMA Wrapped Workshop GMA", addon_type="tool", tags=["build"])

            raw_bytes = raw_gma.read_bytes()
            alone = lzma.compress(raw_bytes, format=lzma.FORMAT_ALONE)
            props = alone[:5]
            comp_stream = alone[13:]
            valve_lzma_bytes = (
                b"LZMA" + struct.pack("<II", len(raw_bytes), len(comp_stream)) + props + comp_stream
            )

            ws_bin = tmp_path / "4000" / "2987654321" / "2987654321_legacy.bin"
            ws_bin.parent.mkdir(parents=True)
            ws_bin.write_bytes(valve_lzma_bytes)

            info = inspect_gma(ws_bin)
            self.assertTrue(info.is_valve_lzma)
            self.assertEqual(info.title, "LZMA Wrapped Workshop GMA")

            out_dir = tmp_path / "unpacked_lzma"
            extract_gma(ws_bin, out_dir)
            self.assertEqual((out_dir / "lua" / "init.lua").read_text(encoding="utf-8"), "MsgN('Hello LZMA')\n")

    def test_path_traversal_blocked_on_extract(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            malicious_gma = tmp_path / "evil.gma"
            buf = bytearray()
            buf.extend(b"GMAD")
            buf.extend(struct.pack("<BQQ", 3, 0, 1700000000))
            buf.extend(b"\x00")
            buf.extend(b"Evil\x00{}\x00Anon\x00")
            buf.extend(struct.pack("<i", 1))
            buf.extend(struct.pack("<I", 1))
            buf.extend(b"../../escape.lua\x00")
            payload = b"evil()"
            buf.extend(struct.pack("<qI", len(payload), 0))
            buf.extend(struct.pack("<I", 0))
            buf.extend(payload)
            buf.extend(struct.pack("<I", 0))
            malicious_gma.write_bytes(bytes(buf))

            with self.assertRaises(GMAError):
                extract_gma(malicious_gma, tmp_path / "safe_out")

    def test_vdf_parser_and_workshop_builder(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            lib1 = tmp_path / "SteamMain"
            lib2 = tmp_path / "ExternalNVMe"
            (lib1 / "steamapps" / "workshop" / "content" / "4000" / "111222333").mkdir(parents=True)
            lib2.mkdir(parents=True)

            vdf_sample = f'''
            "libraryfolders"
            {{
                "0"
                {{
                    "path"      "{lib1}"
                    "label"     ""
                    "apps"
                    {{
                        "4000"      "412398123"
                    }}
                }}
                "1"
                {{
                    "path"      "{lib2}"
                }}
            }}
            '''
            vdf_file = tmp_path / "libraryfolders.vdf"
            vdf_file.write_text(vdf_sample, encoding="utf-8")

            libs = parse_library_folders_vdf(vdf_file)
            self.assertEqual(len(libs), 2)
            self.assertEqual(libs[0], lib1.resolve())
            self.assertEqual(libs[1], lib2.resolve())

            # Put a real GMA in lib1 workshop/content/4000/111222333/
            src_addon = tmp_path / "sample"
            (src_addon / "lua").mkdir(parents=True)
            (src_addon / "lua" / "autorun.lua").write_text("print(1)\n", encoding="utf-8")
            pack_gma(
                src_addon,
                lib1 / "steamapps" / "workshop" / "content" / "4000" / "111222333" / "addon.gma",
                title="Subscribed Test Addon",
                addon_type="effects",
                tags=["scenic"],
            )

            subscribed = scan_subscribed_addons(libs)
            self.assertEqual(len(subscribed), 1)
            self.assertEqual(subscribed[0].workshop_id, "111222333")
            self.assertEqual(subscribed[0].title, "Subscribed Test Addon")

            built_vdf = build_workshop_item_vdf(
                content_folder=tmp_path,
                preview_file=tmp_path / "icon.jpg",
                title='Test "Quoted" Addon',
                description="Line 1\nLine 2",
                changenote="Initial",
                published_file_id="111222333",
            )
            reparsed = parse_vdf(built_vdf)
            self.assertEqual(reparsed["workshopitem"]["appid"], "4000")
            self.assertEqual(reparsed["workshopitem"]["publishedfileid"], "111222333")
            self.assertEqual(reparsed["workshopitem"]["title"], 'Test "Quoted" Addon')

            # Test automatic Steam loginusers.vdf detection
            (lib1 / "config").mkdir(parents=True, exist_ok=True)
            (lib1 / "config" / "loginusers.vdf").write_text(
                '"users"\n{\n\t"76561198000000001"\n\t{\n\t\t"AccountName"\t"gordon_freeman"\n\t\t"PersonaName"\t"Gordon"\n\t\t"MostRecent"\t"1"\n\t\t"Timestamp"\t"1730000000"\n\t}\n}\n',
                encoding="utf-8",
            )
            acc, persona = parse_steam_login_user(lib1)
            self.assertEqual(acc, "gordon_freeman")
            self.assertEqual(persona, "Gordon")

    def test_icon_resizer_and_config_persistence(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            raw_img = tmp_path / "wide_banner.png"
            Image.new("RGBA", (1280, 720), (30, 136, 229, 255)).save(raw_img)

            out_jpg = tmp_path / "icon_512.jpg"
            _, size_bytes, orig = process_workshop_icon(raw_img, out_jpg, mode="crop", output_format="JPEG")
            self.assertEqual(orig, (1280, 720))
            self.assertLessEqual(size_bytes, 1024 * 1024)
            with Image.open(out_jpg) as verify_im:
                self.assertEqual(verify_im.size, (512, 512))

            cfg_file = tmp_path / "config.json"
            # Simulate stale v1 config with uploader_backend="steamcmd"
            cfg_file.write_text('{"packer_backend": "python", "uploader_backend": "steamcmd"}', encoding="utf-8")
            migrated = AppConfig.load(cfg_file)
            self.assertEqual(migrated.uploader_backend, "gmpublish_linux")
            migrated.default_author = "tux_dev"
            migrated.save(cfg_file)
            loaded = AppConfig.load(cfg_file)
            self.assertEqual(loaded.default_author, "tux_dev")

            # Test binary detection for both `bin/linux64/gmad` + `gmpublish` and `bin/gmad_linux`
            gmod_x64 = tmp_path / "GarrysMod64"
            (gmod_x64 / "bin" / "linux64").mkdir(parents=True)
            (gmod_x64 / "bin" / "linux64" / "gmad").write_bytes(b"ELF")
            (gmod_x64 / "bin" / "linux64" / "gmpublish").write_bytes(b"ELF")
            (gmod_x64 / "bin" / "linux64" / "libsteam_api.so").write_bytes(b"SO")
            gmad_b, gmpub_b, api_b = resolve_gmod_binaries(gmod_x64)
            self.assertIsNotNone(gmad_b)
            self.assertIsNotNone(gmpub_b)
            self.assertIsNotNone(api_b)
            self.assertEqual(gmpub_b.name, "gmpublish")

            # Test AppImage LD_LIBRARY_PATH sanitization & positional CLI arg
            prev_ld = os.environ.get("LD_LIBRARY_PATH")
            prev_host_ld = os.environ.get("TUXGMA_HOST_LD_LIBRARY_PATH")
            try:
                os.environ["LD_LIBRARY_PATH"] = "/tmp/.mount_TuxGMA1234/usr/lib:/custom/lib"
                os.environ["TUXGMA_HOST_LD_LIBRARY_PATH"] = "/custom/host/lib"
                sanitized = clean_host_env()
                self.assertEqual(sanitized.get("LD_LIBRARY_PATH"), "/custom/host/lib")
            finally:
                if prev_ld is None:
                    os.environ.pop("LD_LIBRARY_PATH", None)
                else:
                    os.environ["LD_LIBRARY_PATH"] = prev_ld
                if prev_host_ld is None:
                    os.environ.pop("TUXGMA_HOST_LD_LIBRARY_PATH", None)
                else:
                    os.environ["TUXGMA_HOST_LD_LIBRARY_PATH"] = prev_host_ld

            parsed_cli = parse_args(["/tmp/example.gma"])
            self.assertEqual(parsed_cli.target_path, "/tmp/example.gma")

    def test_gui_instantiation_and_all_tabs(self) -> None:
        from PySide6.QtWidgets import QApplication
        from tuxgma.ui.main_window import MainWindow
        from tuxgma.ui.theme import (
            build_stylesheet,
            resolve_mono_font_family,
            resolve_sans_font_family,
        )

        app = QApplication.instance() or QApplication(sys.argv[:1])
        sans = resolve_sans_font_family()
        mono = resolve_mono_font_family()
        app.setStyleSheet(build_stylesheet(sans, mono))

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            addon_dir = tmp_path / "combine_tactical_hud"
            (addon_dir / "lua" / "autorun" / "client").mkdir(parents=True)
            (addon_dir / "materials" / "hud").mkdir(parents=True)
            (addon_dir / "lua" / "autorun" / "client" / "cl_hud.lua").write_text(
                "hook.Add('HUDPaint', 'TuxHUD', function() end)\n", encoding="utf-8"
            )
            (addon_dir / "materials" / "hud" / "reticle.vmt").write_text(
                '"UnlitGeneric" {}\n', encoding="utf-8"
            )
            (addon_dir / "concept.psd").write_bytes(b"IGNORED_PSD")
            (addon_dir / "notes.txt").write_text("blocked root txt", encoding="utf-8")

            gma_out = tmp_path / "combine_tactical_hud.gma"
            pack_gma(
                addon_dir,
                gma_out,
                title="Combine Tactical HUD",
                addon_type="effects",
                tags=["realism", "scenic"],
                author="Gordon_Linux",
                warn_invalid=True,
            )

            win = MainWindow(project_root=PROJECT_ROOT, mono_family=mono)
            win.resize(1100, 740)
            win.show()

            # Load sample addon & icon in Tab 0
            win.publish_tab.load_addon_folder(addon_dir)
            win.publish_tab.set_selected_tags(["realism", "scenic"])
            win.publish_tab.set_icon_file(PROJECT_ROOT / "assets" / "icon_512.png")
            app.processEvents()

            # Load sample GMA & folder in Tab 1, leaving Extract .gma active for screenshot
            win.switch_tab(1)
            win.packer_tab.load_folder_for_packing(addon_dir)
            win.packer_tab.load_gma_archive(gma_out)
            app.processEvents()

            # Populate Workshop cards in Tab 2
            win.switch_tab(2)
            from tuxgma.core.steam_paths import SubscribedAddonItem

            win.workshop_tab._on_scan_done(
                [
                    SubscribedAddonItem(
                        workshop_id="3141592653",
                        gma_path=gma_out,
                        library_path=tmp_path,
                        title="Combine Tactical HUD v2",
                        author="Gordon_Linux",
                        description="Tactical HUD",
                        addon_type="effects",
                        tags=["realism", "scenic"],
                        file_size=gma_out.stat().st_size,
                        unpacked_size=4096,
                        file_count=3,
                        timestamp=1730000000,
                        thumbnail_path=PROJECT_ROOT / "assets" / "icon_512.png",
                    ),
                    SubscribedAddonItem(
                        workshop_id="2718281828",
                        gma_path=gma_out,
                        library_path=tmp_path,
                        title="Source 2 Physics Soundscape Overhaul",
                        author="ValveTux",
                        description="Audio pack",
                        addon_type="servercontent",
                        tags=["realism"],
                        file_size=48 * 1024 * 1024,
                        unpacked_size=62 * 1024 * 1024,
                        file_count=142,
                        timestamp=1731000000,
                        thumbnail_path=None,
                        is_compressed=True,
                    ),
                ]
            )
            app.processEvents()

            # Save screenshots of tabs to scratch artifact dir if requested via env
            shot_dir = os.environ.get("TUXGMA_SCREENSHOT_DIR", "").strip()
            if shot_dir:
                sdir = Path(shot_dir)
                sdir.mkdir(parents=True, exist_ok=True)
                for tab_idx, name in enumerate(["01_publish", "02_packer", "03_workshop", "04_settings"]):
                    win.switch_tab(tab_idx)
                    app.processEvents()
                    win.grab().save(str(sdir / f"{name}.png"), "PNG")

            win.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
