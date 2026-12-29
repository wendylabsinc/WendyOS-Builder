# NVIDIA's EGL loads its Wayland library only when a JSON file names it. The
# file gets the name Debian and Ubuntu use, so it replaces an app image's copy.
do_install:append() {
    install -D -m 0644 ${S}/full/usr/share/egl/egl_external_platform.d/nvidia_wayland.json \
        ${D}${PASSTHRU_ROOT}/usr/share/egl/egl_external_platform.d/10_nvidia_wayland.json
}
