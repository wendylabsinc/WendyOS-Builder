SUMMARY = "List of the driver add-ons bundled into the image"
DESCRIPTION = "Deploys wendyos-builtin-drivers.txt next to the image, one \
WENDYOS_BUILTIN_DRIVERS name per line. The publisher records it in the device \
manifest. Nothing is installed."
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://${COMMON_LICENSE_DIR}/MIT;md5=0835ade698e0bcf8506ecda2f7b4f302"

inherit deploy nopackages

# The list is set per machine.
PACKAGE_ARCH = "${MACHINE_ARCH}"
INHIBIT_DEFAULT_DEPS = "1"

do_configure[noexec] = "1"
do_compile[noexec] = "1"
do_install[noexec] = "1"

# An empty list leaves an empty file, which the publisher skips.
do_deploy() {
    : > ${DEPLOYDIR}/wendyos-builtin-drivers.txt
    for name in ${WENDYOS_BUILTIN_DRIVERS}; do
        echo "$name" >> ${DEPLOYDIR}/wendyos-builtin-drivers.txt
    done
}
do_deploy[vardeps] += "WENDYOS_BUILTIN_DRIVERS"

addtask deploy after do_install before do_build
