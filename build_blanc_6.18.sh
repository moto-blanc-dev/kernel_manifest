#!/usr/bin/env bash
set -euo pipefail

# Build complete Android 17 (6.18.21) GKI kernel + all Qualcomm/Motorola vendor
# kernel modules for Motorola Razr Fold (blanc / SM8845 / alor / canoe).
#
# Run from the workspace root synced with:
#   repo init -u https://github.com/moto-blanc-dev/kernel_manifest -b android17-6.18
#   repo sync -c --no-clone-bundle --no-tags -j$(nproc)

TOP="${TOP:-$PWD}"
ROOT_DIR="$TOP/kernel_platform"
DIST_BASE="${DIST_BASE:-$TOP/out/blanc_6.18}"
GKI_DIST="$DIST_BASE/gki"
SOC_DIST="$DIST_BASE/soc"
TECHPACK_DIST="$DIST_BASE/techpack"
CAMERA_DIST="$DIST_BASE/camera"
MOTO_DIST="$DIST_BASE/moto"

if [ ! -d "$ROOT_DIR/common" ] || [ ! -d "$ROOT_DIR/soc-repo" ]; then
  echo "ERROR: Run this script from the repo workspace root (missing kernel_platform/{common,soc-repo})." >&2
  exit 1
fi

export TARGET_PRODUCT="${TARGET_PRODUCT:-blanc}"
export PRODUCT_TYPE="${PRODUCT_TYPE:-g}"
export TARGET_BOARD_PLATFORM="${TARGET_BOARD_PLATFORM:-canoe}"
export BOARD_KERNEL_VARIANT="${BOARD_KERNEL_VARIANT:-perf}"

mkdir -p "$GKI_DIST" "$SOC_DIST" "$TECHPACK_DIST" "$CAMERA_DIST" "$MOTO_DIST"

# Ensure workspace glue symlinks exist inside kernel_platform/
ln -sfn ../vendor "$ROOT_DIR/vendor"
ln -sfn ../motorola "$ROOT_DIR/motorola"
ln -sfn common "$ROOT_DIR/.source_date_epoch_dir"
mkdir -p "$ROOT_DIR/qcom/opensource"
ln -sfn ../../soc-repo/arch/arm64/boot/dts/vendor "$ROOT_DIR/qcom/opensource/devicetree"

# 1. Regenerate Motorola product & defconfig fragments
cd "$TOP"
bash "$ROOT_DIR/build/kernel/build_defconfig.sh" "$TARGET_BOARD_PLATFORM" "$BOARD_KERNEL_VARIANT" "${TARGET_PRODUCT}_${PRODUCT_TYPE}"
bash "$ROOT_DIR/build/kernel/build_kernel_product.sh" "${TARGET_PRODUCT}_${PRODUCT_TYPE}" "$TARGET_BOARD_PLATFORM" "$BOARD_KERNEL_VARIANT"

cd "$ROOT_DIR"

BUILD_FLAGS=(
  "--config=stamp"
  "--noincompatible_disallow_empty_glob"
  "--//soc-repo:skip_abl=true"
  "--//soc-repo:skip_abi=true"
  "--//vendor/qcom/opensource/camera-kernel:project_name=canoe"
)

BAZEL_ARGS=("--output_user_root=${BAZEL_CACHE:-${TOP}/bazel-cache}")

echo "=== [1/5] Building stamped Android 17 GKI 6.18 kernel + system_dlkm ==="
tools/bazel "${BAZEL_ARGS[@]}" run "${BUILD_FLAGS[@]}" \
  //common:kernel_aarch64_dist -- --destdir="$GKI_DIST"

echo "=== [2/5] Building Qualcomm canoe/alor soc-repo platform modules ==="
tools/bazel "${BAZEL_ARGS[@]}" run "${BUILD_FLAGS[@]}" \
  //soc-repo:canoe_perf_dist -- --destdir="$SOC_DIST"

echo "=== [3/5] Building Qualcomm + ST + NXP techpack modules ==="
tools/bazel "${BAZEL_ARGS[@]}" run "${BUILD_FLAGS[@]}" \
  //soc-repo:canoe_perf_all_vendor_module_dist -- --destdir="$TECHPACK_DIST"

echo "=== [4/5] Building Qualcomm camera-kernel (blanc/canoe) ==="
tools/bazel "${BAZEL_ARGS[@]}" run "${BUILD_FLAGS[@]}" \
  //vendor/qcom/opensource/camera-kernel:canoe_perf_camera_dist -- --destdir="$CAMERA_DIST"

echo "=== [5/5] Building all 28 Motorola blanc kernel modules ==="
MOTO_TARGETS=(
  "//motorola/kernel/modules/drivers/sensors:canoe_perf_sensors_class_dist"
  "//motorola/kernel/modules/drivers/mmi_info:canoe_perf_mmi_info_dist"
  "//motorola/kernel/modules/drivers/misc/utag:canoe_perf_utags_dist"
  "//motorola/kernel/modules/drivers/power/qti_glink_charger_v2:canoe_perf_qti_glink_charger_v2_dist"
  "//motorola/kernel/modules/drivers/input/touchscreen/touchscreen_mmi:canoe_perf_touchscreen_mmi_dist"
  "//motorola/kernel/modules/drivers/watchdogtest:canoe_perf_watchdogtest_dist"
  "//motorola/kernel/modules/drivers/power/bm_adsp_ulog:canoe_perf_bm_adsp_ulog_dist"
  "//motorola/kernel/modules/drivers/moto_f_usbnet:canoe_perf_moto_f_usbnet_dist"
  "//motorola/kernel/modules/drivers/power/mmi_glink_charger:canoe_perf_mmi_glink_charger_dist"
  "//motorola/kernel/modules/drivers/mmi_annotate:canoe_perf_mmi_annotate_dist"
  "//motorola/kernel/modules/drivers/misc/mmi_sys_temp:canoe_perf_mmi_sys_temp_dist"
  "//motorola/kernel/modules/drivers/misc/hall:canoe_perf_hall_phone_case_dist"
  "//motorola/kernel/modules/drivers/misc/mmi_stow:canoe_perf_mmi_stow_dist"
  "//motorola/kernel/modules/drivers/moto_sched:canoe_perf_moto_sched_dist"
  "//motorola/kernel/modules/drivers/misc/sx937x_multi:canoe_perf_sx937x_multi_dist"
  "//motorola/kernel/modules/drivers/moto_binder:canoe_perf_moto_binder_dist"
  "//motorola/kernel/modules/drivers/moto_reboot_reason:canoe_perf_moto_reboot_reason_dist"
  "//motorola/kernel/modules/drivers/power/qpnp_adaptive_charge:canoe_perf_qpnp_adaptive_charge_dist"
  "//motorola/kernel/modules/drivers/moto_mmap_fault:canoe_perf_moto_mmap_fault_dist"
  "//motorola/kernel/modules/drivers/mmi_relay:canoe_perf_mmi_relay_dist"
  "//motorola/kernel/modules/drivers/moto_swap:canoe_perf_moto_swap_dist"
  "//motorola/kernel/modules/drivers/regulator/cam_aw37004:canoe_perf_cam_aw37004_dist"
  "//motorola/kernel/modules/drivers/regulator/cam_aw37004_2nd:canoe_perf_cam_aw37004_2nd_dist"
  "//motorola/kernel/modules/drivers/input/touchscreen/goodix_thp:canoe_perf_goodix_brl_thp_dist"
  "//motorola/kernel/modules/drivers/input/misc/goodix_fod_mmi:canoe_perf_goodix_fod_mmi_dist"
  "//motorola/kernel/modules/drivers/gpio/aw95016:canoe_perf_gpio-aw95016_dist"
  "//motorola/kernel/modules/drivers/input/touchscreen/synaptics_tcm2_mmi_v2:canoe_perf_synaptics_tcm2_dist"
  "//motorola/kernel/modules/drivers/wonder:canoe_perf_wonder_dist"
)

tools/bazel "${BAZEL_ARGS[@]}" build "${BUILD_FLAGS[@]}" "${MOTO_TARGETS[@]}"
for tgt in "${MOTO_TARGETS[@]}"; do
  echo "  -> $tgt"
  tools/bazel "${BAZEL_ARGS[@]}" run "${BUILD_FLAGS[@]}" "$tgt" -- --destdir="$MOTO_DIST"
done

echo "=== BUILD COMPLETE ==="
echo "GKI Image: $(ls -lh "$GKI_DIST/Image")"
echo "Total built .ko count: $(find "$SOC_DIST" "$TECHPACK_DIST" "$CAMERA_DIST" "$MOTO_DIST" -name '*.ko' | sort -u | wc -l)"
