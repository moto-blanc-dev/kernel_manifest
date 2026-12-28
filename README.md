# Kernel Manifest for Motorola Razr Fold (`blanc`)

Pinned AOSP Kleaf manifest for building the stamped **Android 16 GKI 6.12 (`KMI_GENERATION=5`)** kernel used by **Motorola Razr Fold (`blanc` / `SM8845` / `canoe`)**.

## Pinned Baseline

- **Superproject / Branch**: `common-android16-6.12-2025-09` (`KMI_GENERATION=5`)
- **`kernel/common`**: `b059e02d4f1b0c8858aa54810e778feb252d306b` (2026-12-14, +191 commits ahead of stock `1d46253471dd`)
- **`kernel/build`**: `72896261a1612d43fc2fa4c7788fd3ecddbed8d3`
- **Built Kernel Banner**: `Linux version 6.12.38-android16-5-gb059e02d4f1b-4k`
- **KMI Gate**: `modules=660 matched=31952 vendor_internal=4286 missing=0 crc_mismatch=0`

## Usage

```bash
mkdir -p blanc-kernel-src && cd blanc-kernel-src
repo init -u https://github.com/moto-blanc-dev/kernel_manifest -b android16-6.12-kmi5
repo sync -c --no-clone-bundle --no-tags -j$(nproc)

# Optional: point to extracted stock vendor_boot ramdisk modules & vendor_dlkm.img to run the 660-module KMI gate
export VENDOR_RAMDISK_KO_DIR=/path/to/vendor_boot_modules
export VENDOR_DLKM_IMG=/path/to/vendor_dlkm.img

# Build and export Image + 103 system_dlkm .ko modules to device/motorola/blanc-kernel
.repo/manifests/build_kernel.sh /path/to/pixelos/device/motorola/blanc-kernel
```
