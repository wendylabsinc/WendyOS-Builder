SUMMARY = "WendyOS A/B partition tables for Qualcomm Dragonwing"
DESCRIPTION = "Generates the GPT binaries and QDL flashing scripts for the WendyOS \
A/B layout (ESP + config + rootfsA + rootfsB + data) from files/partitions.conf, \
using meta-qcom's qcom-ptool. Replaces upstream qcom-partition-conf, which ships a \
pre-generated single-rootfs layout; select it with \
QCOM_PARTITION_CONF = \"wendyos-partition-conf\" in the machine conf."
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://${COMMON_LICENSE_DIR}/MIT;md5=0835ade698e0bcf8506ecda2f7b4f302"

SRC_URI = "file://partitions.conf"
S = "${UNPACKDIR}"

DEPENDS = "qcom-ptool-native"

inherit deploy

COMPATIBLE_MACHINE = "qcom-wendyos"

# The GPT is machine-specific: slot sizes come from WENDYOS_ROOTFS_SIZE_KB and it
# deploys under ${MACHINE}. Not allarch, or one machine's layout would be reused
# from another's sstate.
PACKAGE_ARCH = "${MACHINE_ARCH}"

# Staged for wendyos-grub-ab, which takes the slot numbers from this layout.
do_install() {
    install -D -m 0644 ${B}/out/partitions.conf ${D}/sysroot-only/wendyos/partitions.conf
}

# Must match where image_types_qcom looks for these files, or the flash package
# ships without a GPT.
WENDYOS_PARTITION_SUBDIR ?= "${QCOM_PARTITION_FILES_SUBDIR}"

do_compile() {
    conf="${UNPACKDIR}/partitions.conf"

    if [ -z "${WENDYOS_BOOT_PARTNAME}" ]; then
        bbfatal "wendyos-partition-conf: WENDYOS_BOOT_PARTNAME is empty; the machine conf must state the name of the boot partition"
    fi

    if [ -z "${WENDYOS_ROOTFS_SIZE_KB}" ]; then
        bbfatal "wendyos-partition-conf: WENDYOS_ROOTFS_SIZE_KB is empty; conf/distro/include/wendyos-rootfs-size.inc sets it, and that file is read only when WENDYOS_OTA is 'wendy'"
    fi

    install -d ${B}/out
    cd ${B}/out
    sed -e 's|@WENDYOS_BOOT_PARTNAME@|${WENDYOS_BOOT_PARTNAME}|g' \
        -e 's|@WENDYOS_ROOTFS_SIZE_KB@|${WENDYOS_ROOTFS_SIZE_KB}|g' \
        "${conf}" > partitions.conf
    if grep -q '@[A-Z_]*@' partitions.conf; then
        bbfatal "wendyos-partition-conf: partitions.conf still has an unsubstituted placeholder"
    fi
    qcom-ptool gen_partition -i partitions.conf -o partitions.xml
    qcom-ptool ptool -x partitions.xml
}

do_deploy() {
    install -d ${DEPLOYDIR}/${WENDYOS_PARTITION_SUBDIR}
    # image_types_qcom's deploy_partition_files() globs only gpt_{main,backup,both}*.bin,
    # zeros_*.bin, rawprogram[0-9].xml and patch*.xml, so the empty-GPT and wipe
    # helpers below reach DEPLOY_DIR_IMAGE for manual qdl recovery but not the tarball.
    # LUN 0 exists here by design (see partitions.conf), so nothing can write the
    # firmware LUNs.
    install -m 0644 ${B}/out/gpt_main0.bin      ${DEPLOYDIR}/${WENDYOS_PARTITION_SUBDIR}/
    install -m 0644 ${B}/out/gpt_backup0.bin    ${DEPLOYDIR}/${WENDYOS_PARTITION_SUBDIR}/
    install -m 0644 ${B}/out/gpt_both0.bin      ${DEPLOYDIR}/${WENDYOS_PARTITION_SUBDIR}/
    install -m 0644 ${B}/out/gpt_empty0.bin     ${DEPLOYDIR}/${WENDYOS_PARTITION_SUBDIR}/
    install -m 0644 ${B}/out/rawprogram0.xml    ${DEPLOYDIR}/${WENDYOS_PARTITION_SUBDIR}/
    install -m 0644 ${B}/out/patch0.xml         ${DEPLOYDIR}/${WENDYOS_PARTITION_SUBDIR}/
    install -m 0644 ${B}/out/zeros_*.bin        ${DEPLOYDIR}/${WENDYOS_PARTITION_SUBDIR}/
    # Recovery/erase helpers ptool emits alongside the main scripts.
    install -m 0644 ${B}/out/rawprogram0_BLANK_GPT.xml       ${DEPLOYDIR}/${WENDYOS_PARTITION_SUBDIR}/
    install -m 0644 ${B}/out/rawprogram0_WIPE_PARTITIONS.xml ${DEPLOYDIR}/${WENDYOS_PARTITION_SUBDIR}/
}

addtask deploy after do_compile before do_build
