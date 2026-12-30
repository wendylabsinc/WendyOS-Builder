# Debian and Ubuntu app images load GBM backends from this folder, not from
# ${libdir}/gbm. l4t.csv names these links, so apps get them.
do_install:append() {
    install -d ${D}${libdir}/aarch64-linux-gnu/gbm
    for backend in nvidia-drm_gbm.so tegra_gbm.so; do
        ln -sf ../../libnvidia-allocator.so ${D}${libdir}/aarch64-linux-gnu/gbm/$backend
    done
}

FILES:${PN} += "${libdir}/aarch64-linux-gnu/gbm"
