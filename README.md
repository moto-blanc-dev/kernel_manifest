# Android 17 (6.18) Kernel Manifest for Motorola Razr Fold (`blanc`)

Reproducible Kleaf manifest, build scripts, and ABI/vermagic packaging gate for building **Android 17 GKI 6.18 (`6.18.21-android17-5-gfbfffc24e1d0-4k`, 4K page size)** and all Qualcomm (`SM8845` / `alor` / `canoe`) + ST/NXP + Motorola vendor kernel modules for **Motorola Razr Fold (`blanc`)**.

## Baseline & Modified Repositories (`android17-6.18` branch)

- **GKI Kernel**: `MotorolaMobilityLLC/kernel-common` @ `MMI-A172CW.36-19-4` (`fbfffc24e1d0`, `6.18.21-android17-5-gfbfffc24e1d0-4k`, Clang 22.0.1 `r584948c`)
- **Modified Source Forks under `moto-blanc-dev` (all on `android17-6.18`)**:
  - [`moto-blanc-dev/kernel-msm`](https://github.com/moto-blanc-dev/kernel-msm/tree/android17-6.18) — `canoe`/`blanc` configs, Kconfigs, dual-panel FPS notifier, `gh_rm_heap_manager` fix, `synx-core` & techpack dist rules
  - [`moto-blanc-dev/motorola-kernel-modules`](https://github.com/moto-blanc-dev/motorola-kernel-modules/tree/android17-6.18) — Linux 6.18 ports (`aw95016`, `goodix_fod_mmi`, `mmi_stow`, `moto_sched`, `moto_swap`/`zram-6.12`/`hybridswap`, `wonder`)
  - [`moto-blanc-dev/vendor-qcom-opensource-audio-kernel`](https://github.com/moto-blanc-dev/vendor-qcom-opensource-audio-kernel/tree/android17-6.18) — `tfa98xx_dlkm` 6.18 port, `sen_mi2s_{rx,tx}_tfa98xx`, `dmic-micbias-en-gpio`, optional `dmic-vdd`
  - [`moto-blanc-dev/vendor-qcom-opensource-camera-kernel`](https://github.com/moto-blanc-dev/vendor-qcom-opensource-camera-kernel/tree/android17-6.18) — Android 16 camera HAL blob compat, `cam_ois_sem1218s` & `cam_flash_core` 6.18 fixes
  - [`moto-blanc-dev/vendor-qcom-opensource-graphics-kernel`](https://github.com/moto-blanc-dev/vendor-qcom-opensource-graphics-kernel/tree/android17-6.18) — `canoe` `sched-walt` dependency for `msm_kgsl`
  - [`moto-blanc-dev/kernel_platform-build-bazel_common_rules`](https://github.com/moto-blanc-dev/kernel_platform-build-bazel_common_rules/tree/android17-6.18) — Bazel 8 `@rules_python` `py_binary` load
  - [`moto-blanc-dev/kernel_platform-build-kernel`](https://github.com/moto-blanc-dev/kernel_platform-build-kernel/tree/android17-6.18) — `socrepo` Bazel flags + Motorola defconfig/product scripts
- **Prebuilt Kernel & Modules**: [`moto-blanc-dev/android_device_motorola_blanc-kernel` (`android17-6.18`)](https://github.com/moto-blanc-dev/android_device_motorola_blanc-kernel/tree/android17-6.18)

## Verification Gates

```text
VERMAGIC GATE: checked=535 expected_prefix='6.18.21-android17-5-gfbfffc24e1d0-4k' mismatches=0
ABI GATE:      checked_kos=535 kernel_matched=29374 mod_matched=3291 missing=0 crc_mismatch=0
Full image set (recovery touch + vendor_boot + system_dlkm + vendor_dlkm):
  modules=789 matched=41970 vendor_internal=4628 missing=0 crc_mismatch=0
```

## Usage

```bash
mkdir -p blanc-kernel-6.18 && cd blanc-kernel-6.18
repo init -u https://github.com/moto-blanc-dev/kernel_manifest -b android17-6.18
repo sync -c --no-clone-bundle --no-tags -j$(nproc)

# Build GKI Image + soc-repo + techpacks + camera-kernel + 28 Motorola modules
.repo/manifests/build_blanc_6.18.sh

# Package boot.img, system_dlkm.img, vendor_boot.img, vendor_dlkm.img, recovery_touch_modules/
# (point STOCK_VB_UNPACKED & STOCK_VB_ROOT to unpacked stock vendor_boot.img matching device vendor)
export STOCK_VB_UNPACKED=/path/to/unpacked_stock_vendor_boot
export STOCK_VB_ROOT=/path/to/unpacked_stock_vendor_ramdisk_root
python3 .repo/manifests/package_blanc_6.18.py
```
