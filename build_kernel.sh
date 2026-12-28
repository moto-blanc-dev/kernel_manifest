#!/usr/bin/env bash
set -euo pipefail

# Build stamped Android 16 GKI 6.12 (KMI_GENERATION=5) kernel for Motorola Razr Fold (blanc)
# and optionally export Image + 103 system_dlkm .ko modules into device/motorola/blanc-kernel.
#
# Run this from the root of the Kleaf workspace synced with moto-blanc-dev/kernel_manifest.

TARGET_KERNEL_REPO="${1:-}"
DIST_DIR="${DIST_DIR:-$PWD/out/dist}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if [ ! -x "tools/bazel" ]; then
  echo "ERROR: Run this script from the root of the Kleaf workspace (tools/bazel not found)." >&2
  exit 1
fi

echo "==> Building stamped GKI 6.12 (KMI_GENERATION=5) via Kleaf..."
mkdir -p "$DIST_DIR"
tools/bazel run --config=stamp //common:kernel_aarch64_dist -- --destdir="$DIST_DIR"

IMAGE="$DIST_DIR/Image"
SYMVERS="$DIST_DIR/kernel_aarch64_Module.symvers"
MODS_LOAD="$DIST_DIR/system_dlkm.flatten.modules.load"

if [ ! -f "$IMAGE" ]; then
  echo "ERROR: Missing built kernel Image: $IMAGE" >&2
  exit 1
fi

UNAME="$(strings "$IMAGE" | grep 'Linux version 6\.12' | head -n1 || true)"
echo "==> Built kernel: ${UNAME:-UNKNOWN}"
if ! printf '%s\n' "$UNAME" | grep -q 'android16-5'; then
  echo "ERROR: Kernel version does not match KMI_GENERATION=5 (android16-5)!" >&2
  exit 1
fi

if [ -n "$TARGET_KERNEL_REPO" ]; then
  echo "==> Exporting Image and system_dlkm modules to $TARGET_KERNEL_REPO..."
  mkdir -p "$TARGET_KERNEL_REPO/system_dlkm"
  cp -f "$IMAGE" "$TARGET_KERNEL_REPO/Image"
  rm -f "$TARGET_KERNEL_REPO/system_dlkm/"*.ko
  cp -f "$DIST_DIR/"*.ko "$TARGET_KERNEL_REPO/system_dlkm/"
  cp -f "$MODS_LOAD" "$TARGET_KERNEL_REPO/system_dlkm/modules.load"

  if [ -f "$SCRIPT_DIR/check_kmi.py" ] && [ -f "$SYMVERS" ]; then
    ARGS=(--symvers "$SYMVERS")
    [ -n "${VENDOR_RAMDISK_KO_DIR:-}" ] && ARGS+=(--ko-dir "$VENDOR_RAMDISK_KO_DIR")
    [ -n "${VENDOR_DLKM_IMG:-}" ] && ARGS+=(--erofs "$VENDOR_DLKM_IMG")
    [ -n "${FSCK_EROFS:-}" ] && ARGS+=(--fsck-erofs "$FSCK_EROFS")
    if [ "${#ARGS[@]}" -gt 2 ]; then
      echo "==> Running KMI-5 ABI check..."
      python3 "$SCRIPT_DIR/check_kmi.py" "${ARGS[@]}"
    fi
  fi
fi

echo "==> Done! Artifacts are in $DIST_DIR"
