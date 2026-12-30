#!/usr/bin/env python3
"""Verify ABI/completeness and package boot, system_dlkm, vendor_boot, and vendor_dlkm
images for Motorola Razr Fold (blanc / SM8845 / alor / canoe) on Android 17 (6.18).
"""
import argparse
import glob
import os
import shutil
import struct
import subprocess
import sys
import tempfile

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
TOP = os.environ.get("TOP", os.getcwd())
ANALYSIS = os.environ.get("STOCK_LISTS_DIR", os.path.join(SCRIPT_DIR, "stock_lists"))
STOCK_VB_UNPACKED = os.environ.get("STOCK_VB_UNPACKED", os.path.join(TOP, "stock_vendor_boot/unpacked"))
STOCK_VB_ROOT = os.environ.get("STOCK_VB_ROOT", os.path.join(TOP, "stock_vendor_boot/ramdisk_root"))
DIST_BASE = os.path.join(TOP, "out", "blanc_6.18")
IMAGES_OUT = os.path.join(DIST_BASE, "images")
MKFS_EROFS = os.path.join(
    TOP, "kernel_platform", "prebuilts", "kernel-build-tools", "linux_musl-x86", "bin", "mkfs.erofs"
)

VENDOR_CMDLINE = (
    "video=vfb:640x400,bpp=32,memsize=3072000 nosoftlockup console=ttynull "
    "qcom_geni_serial.con_enabled=0 pstore.compress=none "
    "cpufreq.default_governor=powersave sched_walt.midpoint_freq=2200000 "
    "sched_walt.qos_timeout_ms=0 printk.devkmsg=on "
    "firmware_class.path=/vendor/firmware_mnt/image bootconfig"
)

RECOVERY_TOUCH_MODS = [
    "mmi_annotate.ko",
    "mmi_info.ko",
    "mmi_relay.ko",
    "sensors_class.ko",
    "touchscreen_mmi.ko",
    "goodix_brl_thp.ko",
]


def run(cmd, **kwargs):
    print("+", " ".join(cmd), flush=True)
    return subprocess.run(cmd, check=True, **kwargs)


def load_symvers(path: str) -> dict[str, int]:
    syms: dict[str, int] = {}
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            parts = line.strip().split("\t")
            if len(parts) >= 2:
                syms[parts[1]] = int(parts[0], 16)
    return syms


def read_elf_versions(ko_path: str) -> list[tuple[str, int]]:
    out = subprocess.check_output(["readelf", "-S", "-W", ko_path], text=True)
    for line in out.splitlines():
        if "] __versions " in line:
            cols = line.split("]", 1)[1].split()
            off = int(cols[3], 16)
            size = int(cols[4], 16)
            with open(ko_path, "rb") as f:
                f.seek(off)
                data = f.read(size)
            entries = []
            for i in range(0, len(data), 64):
                if i + 64 > len(data):
                    break
                crc = struct.unpack_from("<Q", data, i)[0] & 0xFFFFFFFF
                name = data[i + 8 : i + 64].split(b"\x00", 1)[0].decode("ascii", "ignore")
                if name:
                    entries.append((name, crc))
            return entries
    return []


def read_elf_exports_and_crcs(ko_path: str) -> dict[str, int]:
    """Read exported symbols and their CRCs from __kcrctab / __kcrctab_gpl + symbol table."""
    out = subprocess.check_output(["readelf", "-s", "-W", ko_path], text=True)
    exports: dict[str, int] = {}
    for line in out.splitlines():
        parts = line.split()
        if len(parts) >= 8 and parts[6] != "UND" and parts[4] in ("GLOBAL", "WEAK"):
            name = parts[7]
            if name.startswith("__crc_"):
                # In MODVERSIONS, ABS symbol __crc_<sym> holds the exact 32-bit CRC!
                if parts[6] == "ABS":
                    exports[name[6:]] = int(parts[1], 16) & 0xFFFFFFFF
            elif not (name.startswith("__kstrtab_") or name.startswith("__ksymtab_") or name.startswith("__kcrctab_")):
                exports.setdefault(name, -1)
    return exports


def collect_built_kos() -> dict[str, str]:
    """Map basename.ko -> absolute path across soc, techpack, camera, moto dist dirs."""
    kos: dict[str, str] = {}
    # Order matters if duplicates exist: moto > camera > techpack > soc
    for sub in ["soc", "techpack", "camera", "moto"]:
        d = os.path.join(DIST_BASE, sub)
        if not os.path.isdir(d):
            continue
        for p in sorted(glob.glob(os.path.join(d, "**", "*.ko"), recursive=True)):
            kos[os.path.basename(p)] = p
    return kos


def get_kernel_release(image_path: str) -> str:
    out = subprocess.check_output(["strings", image_path], text=True, errors="ignore")
    for line in out.splitlines():
        if line.startswith("Linux version 6.18"):
            return line.split()[2]
    raise RuntimeError(f"Could not find 'Linux version 6.18...' string in {image_path}")


def run_depmod(mod_dir: str, krel: str, system_map: str | None = None) -> None:
    """Run depmod on a staging lib/modules directory and flatten paths to /lib/modules/."""
    with tempfile.TemporaryDirectory(prefix="depmod_") as tmp:
        fake_lib = os.path.join(tmp, "lib", "modules", krel)
        os.makedirs(fake_lib, exist_ok=True)
        for ko in glob.glob(os.path.join(mod_dir, "*.ko")):
            os.symlink(os.path.abspath(ko), os.path.join(fake_lib, os.path.basename(ko)))
        cmd = ["depmod", "-b", tmp, "-a"]
        if system_map and os.path.isfile(system_map):
            cmd += ["-F", system_map]
        cmd.append(krel)
        run(cmd)
        for meta in ["modules.dep", "modules.alias", "modules.softdep"]:
            src = os.path.join(fake_lib, meta)
            dst = os.path.join(mod_dir, meta)
            if os.path.isfile(src):
                txt = open(src, "r", encoding="utf-8").read()
                if meta == "modules.dep":
                    # Android first-stage / vendor_dlkm init expects /lib/modules/<name>.ko paths
                    new_lines = []
                    for line in txt.splitlines():
                        if ":" not in line:
                            continue
                        left, right = line.split(":", 1)
                        left = "/lib/modules/" + os.path.basename(left.strip())
                        deps = ["/lib/modules/" + os.path.basename(d) for d in right.split() if d.strip()]
                        new_lines.append(f"{left}: {' '.join(deps)}".rstrip())
                    txt = "\n".join(new_lines) + "\n"
                with open(dst, "w", encoding="utf-8") as f:
                    f.write(txt)


def topo_sort_modules(mod_dir: str, mod_names: list[str], blocklist: set[str]) -> list[str]:
    """Order modules according to modules.dep so dependencies load first."""
    dep_file = os.path.join(mod_dir, "modules.dep")
    deps: dict[str, list[str]] = {}
    if os.path.isfile(dep_file):
        for line in open(dep_file, "r", encoding="utf-8"):
            if ":" not in line:
                continue
            l, r = line.split(":", 1)
            k = os.path.basename(l.strip())
            deps[k] = [os.path.basename(x) for x in r.split() if x.strip()]

    present = set(mod_names)
    visited: set[str] = set()
    order: list[str] = []

    def visit(m: str):
        if m in visited or m not in present:
            return
        visited.add(m)
        for d in deps.get(m, []):
            visit(d)
        norm = m[:-3].replace("-", "_")
        if norm not in blocklist and m[:-3] not in blocklist:
            order.append(m)

    for m in mod_names:
        visit(m)
    return order


def parse_blocklist(path: str) -> set[str]:
    bl = set()
    if not os.path.isfile(path):
        return bl
    for line in open(path, "r", encoding="utf-8"):
        line = line.strip()
        if line.startswith("blocklist ") or line.startswith("blacklist "):
            name = line.split()[1]
            bl.add(name)
            bl.add(name.replace("-", "_"))
    return bl


def get_modinfo_field(ko_path: str, field: str) -> str:
    return subprocess.check_output(["modinfo", "-F", field, ko_path], text=True).strip()


def transitive_vendor_closure(seed_names: set[str], built_kos: dict[str, str]) -> set[str]:
    """Expand seed_names with every in-tree vendor dependency reported by modinfo -F depends."""
    norm_to_ko = {bn[:-3].replace("-", "_"): bn for bn in built_kos}
    result = {bn for bn in seed_names if bn in built_kos}
    queue = list(result)
    while queue:
        cur = queue.pop()
        deps = get_modinfo_field(built_kos[cur], "depends")
        for d in deps.split(","):
            d = d.strip()
            if not d:
                continue
            cand = norm_to_ko.get(d.replace("-", "_"))
            if cand and cand not in result:
                result.add(cand)
                queue.append(cand)
    return result


def verify_vermagic(expected_krel: str, all_kos: dict[str, str], sys_dlkm_kos: list[str]) -> bool:
    bad = []
    for ko in list(sys_dlkm_kos) + list(all_kos.values()):
        vm = get_modinfo_field(ko, "vermagic")
        if not vm.startswith(expected_krel + " "):
            bad.append((os.path.basename(ko), vm))
    print(f"VERMAGIC GATE: checked={len(sys_dlkm_kos) + len(all_kos)} expected_prefix='{expected_krel}' mismatches={len(bad)}")
    for b, vm in bad[:20]:
        print(f"  MISMATCH {b}: {vm}", file=sys.stderr)
    return not bad


def verify_abi(gki_symvers_path: str, all_kos: dict[str, str], sys_dlkm_kos: list[str]) -> bool:
    kernel_syms = load_symvers(gki_symvers_path)
    print(f"Loaded {len(kernel_syms)} symbols from {gki_symvers_path}")

    # Also collect symbols + CRCs exported by system_dlkm and all vendor modules
    mod_exports: dict[str, int] = {}
    all_check_paths = list(sys_dlkm_kos) + list(all_kos.values())
    for ko in all_check_paths:
        for sym, crc in read_elf_exports_and_crcs(ko).items():
            if sym not in mod_exports or (mod_exports[sym] == -1 and crc != -1):
                mod_exports[sym] = crc

    matched = 0
    mod_matched = 0
    missing = []
    mismatched = []

    for ko in all_check_paths:
        base = os.path.basename(ko)
        for name, crc in read_elf_versions(ko):
            if name in kernel_syms:
                if kernel_syms[name] == crc:
                    matched += 1
                else:
                    mismatched.append((base, name, crc, kernel_syms[name]))
            elif name in mod_exports:
                exp = mod_exports[name]
                if exp == -1 or exp == crc:
                    mod_matched += 1
                else:
                    mismatched.append((base, name, crc, exp))
            else:
                missing.append((base, name))

    print(
        f"ABI GATE: checked_kos={len(all_check_paths)} kernel_matched={matched} "
        f"mod_matched={mod_matched} missing={len(missing)} crc_mismatch={len(mismatched)}"
    )
    if missing:
        print("MISSING SYMBOLS (first 30):", file=sys.stderr)
        for b, n in missing[:30]:
            print(f"  {b}: {n}", file=sys.stderr)
    if mismatched:
        print("CRC MISMATCHES (first 30):", file=sys.stderr)
        for b, n, g, e in mismatched[:30]:
            print(f"  {b}: {n} (got=0x{g:08x}, exp=0x{e:08x})", file=sys.stderr)
    return not missing and not mismatched


def build_erofs_image(src_dir: str, out_img: str, mount_point: str, file_contexts: str, fs_config: str):
    run([
        MKFS_EROFS,
        "-zlz4",
        "--mount-point", mount_point,
        "--file-contexts", file_contexts,
        "--fs-config-file", fs_config,
        "-T", "1735400000",
        out_img,
        src_dir,
    ])


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--skip-package", action="store_true", help="Only run completeness + ABI checks")
    args = parser.parse_args()

    gki_dir = os.path.join(DIST_BASE, "gki")
    image_path = os.path.join(gki_dir, "Image")
    symvers_path = os.path.join(gki_dir, "kernel_aarch64_Module.symvers")
    if not os.path.isfile(symvers_path):
        symvers_path = os.path.join(gki_dir, "vmlinux.symvers")
    sysmap_path = os.path.join(gki_dir, "System.map")

    if not os.path.isfile(image_path):
        print(f"ERROR: missing {image_path}", file=sys.stderr)
        return 2

    krel = get_kernel_release(image_path)
    print(f"Built GKI kernel release: {krel}")

    sys_dlkm_kos = sorted(glob.glob(os.path.join(gki_dir, "*.ko")))
    built_kos = collect_built_kos()
    print(f"Found {len(sys_dlkm_kos)} system_dlkm .ko and {len(built_kos)} unique vendor .ko")

    # Completeness report against blanc stock lists
    stock_vb = [l.strip() for l in open(os.path.join(ANALYSIS, "stock_vendor_boot_kos.txt")) if l.strip()]
    stock_vd = [l.strip() for l in open(os.path.join(ANALYSIS, "stock_vendor_dlkm_kos.txt")) if l.strip()]
    running = set(l.strip() for l in open(os.path.join(ANALYSIS, "running_lsmod.txt")) if l.strip())

    all_stock = sorted(set(stock_vb) | set(stock_vd))
    missing_stock = [m for m in all_stock if m not in built_kos]
    missing_loaded = [m for m in missing_stock if m[:-3].replace("-", "_") in running or m[:-3] in running]
    print(f"Stock completeness: {len(all_stock) - len(missing_stock)}/{len(all_stock)} stock modules built")
    if missing_stock:
        print(f"  Not built ({len(missing_stock)}): {', '.join(missing_stock)}")
    if missing_loaded:
        print(f"  WARNING: loaded on blanc but not built ({len(missing_loaded)}): {', '.join(missing_loaded)}")

    if not verify_vermagic(krel, built_kos, sys_dlkm_kos):
        print("FAIL: vermagic verification failed!", file=sys.stderr)
        return 1

    if not verify_abi(symvers_path, built_kos, sys_dlkm_kos):
        print("FAIL: ABI verification failed!", file=sys.stderr)
        return 1

    if args.skip_package:
        return 0

    os.makedirs(IMAGES_OUT, exist_ok=True)

    # 1. boot.img (header v4, 4k)
    boot_img = os.path.join(IMAGES_OUT, "boot.img")
    run([
        "mkbootimg",
        "--header_version", "4",
        "--kernel", image_path,
        "--output", boot_img,
    ])

    # 2. system_dlkm.img + flat export dir
    sys_export = os.path.join(IMAGES_OUT, "system_dlkm_files")
    if os.path.exists(sys_export):
        shutil.rmtree(sys_export)
    sys_mod_dir = os.path.join(sys_export, "lib", "modules")
    os.makedirs(sys_mod_dir, exist_ok=True)
    for ko in sys_dlkm_kos:
        shutil.copy2(ko, os.path.join(sys_mod_dir, os.path.basename(ko)))
    run_depmod(sys_mod_dir, krel, sysmap_path)
    sys_bl_src = os.path.join(DIST_BASE, "soc", "system_dlkm.modules.blocklist")
    sys_bl = set()
    if os.path.isfile(sys_bl_src):
        shutil.copy2(sys_bl_src, os.path.join(sys_mod_dir, "modules.blocklist"))
        sys_bl = parse_blocklist(os.path.join(sys_mod_dir, "modules.blocklist"))
    sys_load_src = os.path.join(gki_dir, "system_dlkm.flatten.modules.load")
    if os.path.isfile(sys_load_src):
        raw_load = [l.strip() for l in open(sys_load_src) if l.strip()]
        ordered = topo_sort_modules(sys_mod_dir, raw_load, sys_bl)
    else:
        ordered = topo_sort_modules(sys_mod_dir, [os.path.basename(k) for k in sys_dlkm_kos], sys_bl)
    with open(os.path.join(sys_mod_dir, "modules.load"), "w") as f:
        f.write("\n".join(ordered) + "\n")

    with tempfile.TemporaryDirectory(prefix="erofs_cfg_") as cfg_tmp:
        sys_fc = os.path.join(cfg_tmp, "sys_fc")
        sys_fsc = os.path.join(cfg_tmp, "sys_fsc")
        with open(sys_fc, "w") as f:
            f.write("/system_dlkm(/.*)? u:object_r:system_dlkm_file:s0\n")
            f.write("/system_dlkm/lib/modules/.* u:object_r:system_dlkm_file:s0\n")
        with open(sys_fsc, "w") as f:
            f.write("/ 0 0 0755\n")
            for root, dirs, files in os.walk(sys_export):
                for d in dirs:
                    rel = os.path.relpath(os.path.join(root, d), sys_export)
                    f.write(f"system_dlkm/{rel} 0 0 0755\n")
                for fn in files:
                    rel = os.path.relpath(os.path.join(root, fn), sys_export)
                    f.write(f"system_dlkm/{rel} 0 0 0644\n")
        build_erofs_image(sys_export, os.path.join(IMAGES_OUT, "system_dlkm.img"), "/system_dlkm", sys_fc, sys_fsc)

    # 3. vendor_boot.img (preserving stock first_stage_ramdisk/fstab.qcom, bootconfig, dtb, blocklist)
    with tempfile.TemporaryDirectory(prefix="vb_stage_") as vb_tmp:
        ramdisk_root = os.path.join(vb_tmp, "ramdisk")
        shutil.copytree(os.path.join(STOCK_VB_ROOT, "first_stage_ramdisk"), os.path.join(ramdisk_root, "first_stage_ramdisk"))
        vb_mod_dir = os.path.join(ramdisk_root, "lib", "modules")
        os.makedirs(vb_mod_dir, exist_ok=True)

        # Include all built stock vendor_boot modules + qcom_cpuss_sleep_stats_v4 + full transitive dep closure
        vb_seed = set(stock_vb) | {"qcom_cpuss_sleep_stats_v4.ko"}
        vb_set = transitive_vendor_closure(vb_seed, built_kos)
        vb_added_deps = sorted(vb_set - set(stock_vb))
        if vb_added_deps:
            print(f"vendor_boot 6.18 added deps ({len(vb_added_deps)}): {', '.join(vb_added_deps)}")
        vb_included = []
        for bn in sorted(vb_set):
            shutil.copy2(built_kos[bn], os.path.join(vb_mod_dir, bn))
            vb_included.append(bn)

        run_depmod(vb_mod_dir, krel, sysmap_path)
        shutil.copy2(os.path.join(STOCK_VB_ROOT, "lib", "modules", "modules.blocklist"), os.path.join(vb_mod_dir, "modules.blocklist"))
        bl = parse_blocklist(os.path.join(vb_mod_dir, "modules.blocklist"))

        # Filter stock modules.load and modules.load.recovery preserving order + adding depmod prerequisites
        vb_inc_set = set(vb_included)
        for load_name in ["modules.load", "modules.load.recovery"]:
            stock_load = [l.strip() for l in open(os.path.join(STOCK_VB_ROOT, "lib", "modules", load_name)) if l.strip()]
            keep = [m for m in stock_load if m in vb_inc_set]
            extra = [m for m in vb_added_deps if m not in keep]
            ordered = topo_sort_modules(vb_mod_dir, extra + keep, bl)
            with open(os.path.join(vb_mod_dir, load_name), "w") as f:
                f.write("\n".join(ordered) + "\n")

        # Pack LZ4 legacy cpio ramdisk
        cpio_path = os.path.join(vb_tmp, "vendor_ramdisk.cpio")
        lz4_path = os.path.join(vb_tmp, "vendor_ramdisk.cpio.lz4")
        subprocess.run(
            f"cd {ramdisk_root} && find . | LC_ALL=C sort | cpio -o -H newc -R 0:0 > {cpio_path}",
            shell=True, check=True, stderr=subprocess.DEVNULL,
        )
        run(["lz4", "-l", "-9", "-f", cpio_path, lz4_path])

        vb_img = os.path.join(IMAGES_OUT, "vendor_boot.img")
        run([
            "mkbootimg",
            "--header_version", "4",
            "--pagesize", "0x00001000",
            "--base", "0x00000000",
            "--kernel_offset", "0x00008000",
            "--ramdisk_offset", "0x01000000",
            "--tags_offset", "0x00000100",
            "--dtb_offset", "0x01f00000",
            "--vendor_cmdline", VENDOR_CMDLINE,
            "--dtb", os.path.join(STOCK_VB_UNPACKED, "dtb"),
            "--vendor_bootconfig", os.path.join(STOCK_VB_UNPACKED, "bootconfig"),
            "--ramdisk_type", "1",
            "--ramdisk_name", "",
            "--vendor_ramdisk_fragment", lz4_path,
            "--vendor_boot", vb_img,
        ])

    # 4. vendor_dlkm.img (EROFS lz4)
    vd_export = os.path.join(IMAGES_OUT, "vendor_dlkm_files")
    if os.path.exists(vd_export):
        shutil.rmtree(vd_export)
    vd_etc = os.path.join(vd_export, "etc")
    vd_mod = os.path.join(vd_export, "lib", "modules")
    os.makedirs(vd_etc, exist_ok=True)
    os.makedirs(vd_mod, exist_ok=True)

    # Copy stock vendor_dlkm build.prop + empty fs_config placeholders
    stock_bp = os.path.join(ANALYSIS, "device_stock", "vendor_dlkm_build.prop")
    if os.path.isfile(stock_bp):
        shutil.copy2(stock_bp, os.path.join(vd_etc, "build.prop"))
    open(os.path.join(vd_etc, "fs_config_dirs"), "w").close()
    open(os.path.join(vd_etc, "fs_config_files"), "w").close()

    # Copy stock vendor_dlkm modules + qcom_cpuss_sleep_stats_v4 + full transitive dep closure
    # (cleanly excluding duplicate/conflicting extra modules like video.ko / qseecom_dlkm.ko)
    vd_seed = set(stock_vd) | {"qcom_cpuss_sleep_stats_v4.ko"}
    vd_set = transitive_vendor_closure(vd_seed, built_kos)
    vd_added_deps = sorted(vd_set - set(stock_vd))
    if vd_added_deps:
        print(f"vendor_dlkm 6.18 added deps ({len(vd_added_deps)}): {', '.join(vd_added_deps)}")
    vd_included = []
    for bn in sorted(vd_set):
        shutil.copy2(built_kos[bn], os.path.join(vd_mod, bn))
        vd_included.append(bn)

    run_depmod(vd_mod, krel, sysmap_path)
    vd_bl_src = os.path.join(DIST_BASE, "soc", "vendor_dlkm.modules.blocklist")
    if not os.path.isfile(vd_bl_src):
        vd_bl_src = os.path.join(STOCK_VB_ROOT, "lib", "modules", "modules.blocklist")
    shutil.copy2(vd_bl_src, os.path.join(vd_mod, "modules.blocklist"))
    bl = parse_blocklist(os.path.join(vd_mod, "modules.blocklist"))
    vd_load = topo_sort_modules(vd_mod, vd_included, bl)
    with open(os.path.join(vd_mod, "modules.load"), "w") as f:
        f.write("\n".join(vd_load) + "\n")

    with tempfile.TemporaryDirectory(prefix="erofs_vd_") as cfg_tmp:
        vd_fc = os.path.join(cfg_tmp, "vd_fc")
        vd_fsc = os.path.join(cfg_tmp, "vd_fsc")
        with open(vd_fc, "w") as f:
            f.write("/vendor_dlkm(/.*)? u:object_r:vendor_file:s0\n")
            f.write("/vendor_dlkm/etc(/.*)? u:object_r:vendor_configs_file:s0\n")
            f.write("/vendor_dlkm/lib/modules/.* u:object_r:vendor_kernel_modules:s0\n")
        with open(vd_fsc, "w") as f:
            f.write("/ 0 0 0755\n")
            for root, dirs, files in os.walk(vd_export):
                for d in dirs:
                    rel = os.path.relpath(os.path.join(root, d), vd_export)
                    f.write(f"vendor_dlkm/{rel} 0 0 0755\n")
                for fn in files:
                    rel = os.path.relpath(os.path.join(root, fn), vd_export)
                    f.write(f"vendor_dlkm/{rel} 0 0 0644\n")
        build_erofs_image(vd_export, os.path.join(IMAGES_OUT, "vendor_dlkm.img"), "/vendor_dlkm", vd_fc, vd_fsc)

    # 5. Recovery 6.18 Goodix THP touch modules
    rec_touch = os.path.join(IMAGES_OUT, "recovery_touch_modules")
    os.makedirs(rec_touch, exist_ok=True)
    for m in RECOVERY_TOUCH_MODS:
        if m in built_kos:
            shutil.copy2(built_kos[m], os.path.join(rec_touch, m))
        else:
            print(f"WARNING: missing recovery touch module {m}", file=sys.stderr)

    print("\n=== PACKAGED IMAGES ===")
    for fn in ["boot.img", "system_dlkm.img", "vendor_boot.img", "vendor_dlkm.img"]:
        p = os.path.join(IMAGES_OUT, fn)
        print(f"  {fn:20s} {os.path.getsize(p):12d} bytes  ({p})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
