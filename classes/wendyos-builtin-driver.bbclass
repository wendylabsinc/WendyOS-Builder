# Builds ${WENDYOS_DRIVERS_DIR}/${WENDYOS_BUILTIN_DRIVER} as the driver pipeline does and
# installs it dormant: the boot script links it only when a card in its sidecar is present.

inherit module

WENDYOS_BUILTIN_DRIVER ?= ""
WENDYOS_DRIVERS_DIR ?= ""
WENDYOS_BUILTIN_DRIVERS ??= ""
WENDYOS_MODULE_SIGN_KEY ??= ""
WENDYOS_DRIVER_DEVKIT_MODULES ??= ""
WENDYOS_DRIVER_DEVKIT_FIRMWARE ??= ""

# Keep the checkout path out of the task hashes, so sstate built in one checkout serves
# another; file-checksums hash these files by content.
WENDYOS_BUILTIN_SRC = "${WENDYOS_DRIVERS_DIR}/${WENDYOS_BUILTIN_DRIVER}"
WENDYOS_BUILTIN_SRC[vardepsexclude] = "WENDYOS_DRIVERS_DIR"
WENDYOS_BUILTIN_SCRIPTS = "${@os.path.dirname(bb.utils.which(d.getVar('BBPATH'), 'scripts/driver_inputs.py'))}"
WENDYOS_BUILTIN_DIR = "/opt/wendyos/builtin-drivers"
WENDYOS_BUILTIN_RULES = "${nonarch_base_libdir}/udev/rules.d/85-wendyos-builtin-${WENDYOS_BUILTIN_DRIVER}.rules"
# The native kind's firmware, staged by the linux-firmware bbappend.
WENDYOS_BUILTIN_NATIVE_FIRMWARE = "${RECIPE_SYSROOT}/sysroot-only/wendyos-driver-firmware"

PACKAGE_ARCH = "${MACHINE_ARCH}"
DEPENDS += "squashfs-tools-native"
RDEPENDS:${PN} += "wendyos-sysext-apply"

# Tried before each firmware URL, as build-driver.sh does: some CI runners are refused
# by the upstream hosts. Empty disables it; sha256sum= still checks what it serves.
WENDYOS_FIRMWARE_MIRROR ??= "https://storage.googleapis.com/wendyos-images-public/driver-firmware"

# Nothing here is a packaged module: the hook would run modules_sign on the source tree.
PACKAGESPLITFUNCS:remove = "post_strip_kernel_modules_signing"

FILESEXTRAPATHS:prepend = "${WENDYOS_BUILTIN_SRC}/patches:"

# A fresh tree per compile: patches are applied there, and a rerun must not apply
# them twice.
B = "${WORKDIR}/build"
do_compile[cleandirs] = "${B}"

# module.bbclass ships nothing in ${PN}; the add-on is not a kernel-module-* package.
FILES:${PN} = " \
    ${WENDYOS_BUILTIN_DIR}/${WENDYOS_BUILTIN_DRIVER}.raw \
    ${WENDYOS_BUILTIN_DIR}/${WENDYOS_BUILTIN_DRIVER}.conf \
    ${WENDYOS_BUILTIN_RULES} \
    "

# Loaded by path rather than through sys.path, which would outlive this recipe's parse.
def wendyos_builtin_import(d, name):
    import importlib.util
    import os
    path = os.path.join(d.getVar('WENDYOS_BUILTIN_SCRIPTS'), name + '.py')
    spec = importlib.util.spec_from_file_location('wendyos_builtin_' + name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

python __anonymous() {
    import json
    import os
    import re

    name = d.getVar('WENDYOS_BUILTIN_DRIVER')
    listed = name in d.getVar('WENDYOS_BUILTIN_DRIVERS').split()

    def reject(reason):
        if listed:
            bb.fatal('%s is in WENDYOS_BUILTIN_DRIVERS for %s, but %s'
                     % (name, d.getVar('MACHINE'), reason))
        raise bb.parse.SkipRecipe(reason)

    if d.getVar('WENDYOS_DRIVER_EXTENSIONS') != '1':
        # Off locally is a valid choice; failing here would also break unrelated targets.
        raise bb.parse.SkipRecipe('driver add-ons are off (WENDYOS_DRIVER_EXTENSIONS != "1")')

    scripts = d.getVar('WENDYOS_BUILTIN_SCRIPTS')
    src = d.getVar('WENDYOS_BUILTIN_SRC')
    manifest_path = os.path.join(src, 'driver.json')
    # PV and SRC_URI come from these files, so an edit must invalidate the parse cache.
    for path in (manifest_path, os.path.join(scripts, 'driver_inputs.py'),
                 os.path.join(scripts, 'resolve_driver_manifest.py')):
        bb.parse.mark_dependency(d, path)
    driver_inputs = wendyos_builtin_import(d, 'driver_inputs')
    resolve_driver_manifest = wendyos_builtin_import(d, 'resolve_driver_manifest')

    device = d.getVar('WENDYOS_BOARD_ID') or ''
    try:
        with open(manifest_path) as f:
            manifest = json.load(f)
        if device not in manifest.get('devices', []):
            reject('its driver.json does not list device %r' % device)
        # The stub devkit has no kernel .config, which pack-sysext needs to name x86 or riscv.
        if d.getVar('ARCH') not in ('arm', 'arm64'):
            reject('bundled add-ons are packed for arm and arm64 only, not %s'
                   % d.getVar('ARCH'))
        resolved = resolve_driver_manifest.resolve(manifest, device)
        uris = driver_inputs.fetch_uris(resolved)
        driver_inputs.sidecar_text(resolved, device)
        patches = [entry['file'] for entry in resolved.get('patches', [])]
    except (ValueError, TypeError, KeyError, AttributeError) as err:
        reject('its driver.json is invalid: %s' % err)

    build = resolved.get('build') or {}
    kind = build.get('kind')
    if kind == 'backport-iwlwifi':
        configure = build.get('configure') or ''
        if not re.fullmatch(r'[A-Za-z0-9._-]+', configure):
            reject('build.configure must be a plain make target, got %r' % configure)
        d.setVar('WENDYOS_BUILTIN_CONFIGURE', configure)
        d.setVar('S', '${UNPACKDIR}/driver-src')
        # kconf's conf is generated from lexer.l and parser.y.
        d.appendVar('DEPENDS', ' bison-native flex-native')
    elif kind == 'kernel-modules':
        # The kernel exports only these modules and their dependency closure.
        modules = build.get('modules')
        exported = d.getVar('WENDYOS_DRIVER_DEVKIT_MODULES').replace('-', '_').split()
        if not isinstance(modules, list) or not modules or any(
                not isinstance(m, str) or not re.fullmatch(r'[A-Za-z0-9_]+', m)
                or m not in exported for m in modules):
            reject('build.modules %r must be module names ([A-Za-z0-9_]+) out of '
                   'WENDYOS_DRIVER_DEVKIT_MODULES %r' % (modules, exported))
        # Nothing to unpack but the fetched firmware.
        d.setVar('S', '${UNPACKDIR}')
        d.appendVar('DEPENDS', ' linux-firmware')
        d.appendVarFlag('do_compile', 'depends', ' virtual/kernel:do_compile_kernelmodules')
        # The recipe picks this kind's LIC_FILES_CHKSUM with it.
        d.appendVar('OVERRIDES', ':builtin-kernel-modules')
    else:
        reject('build kind %r is not supported for bundled add-ons yet' % kind)

    d.setVar('PV', resolved['version'])
    # The git rev is pinned by rev= in the URI; SRCREV stays unset or the fetcher
    # reports conflicting revisions.
    d.appendVar('SRC_URI', ' ' + ' '.join(uris))
    for patch in patches:
        d.appendVar('SRC_URI', ' file://%s;apply=no' % patch)
    # WENDYOS_BUILTIN_LICENCE[VAR] = "<firmware path>" sets VAR to that file's download,
    # relative to S, as LIC_FILES_CHKSUM and NO_GENERIC_LICENSE read paths.
    layout = driver_inputs.firmware_layout(resolved)
    fetched = {digest for digest, _ in layout}
    for var, path in (d.getVarFlags('WENDYOS_BUILTIN_LICENCE') or {}).items():
        # A variant taking firmware from the kernel's linux-firmware may not fetch it;
        # the top-level list pins the same file.
        source = resolved if path in [p for _, p in layout] else manifest
        try:
            url, digest = driver_inputs.firmware_entry(source, path)
        except ValueError as err:
            reject('its driver.json pins no licence file %s: %s' % (path, err))
        if digest not in fetched:
            fetched.add(digest)
            d.appendVar('SRC_URI', ' ' + driver_inputs.firmware_uri(url, digest))
        d.setVar(var, os.path.relpath(os.path.join(d.getVar('UNPACKDIR'), digest),
                                      d.getVar('S')))
    mirror = d.getVar('WENDYOS_FIRMWARE_MIRROR')
    if mirror:
        # The mirror serves sha256/<digest>; bitbake appends the download name, which
        # fetch_uris() sets to the digest. Only firmware is fetched over https.
        d.prependVar('PREMIRRORS', r'https://.*/.* %s/sha256/ \n' % mirror)

    checksums = [manifest_path] + [os.path.join(scripts, f) for f in (
        'driver_inputs.py', 'resolve_driver_manifest.py', 'stage_native_driver.py',
        'pack-sysext.sh', 'driver_cdi.py')]
    # pack-sysext packs these when present; ":False" reparses if one appears later.
    checksums += [os.path.join(src, f) for f in ('udev', 'firmware')]
    key = d.getVar('WENDYOS_MODULE_SIGN_KEY')
    if key:
        # Hash the key's contents: a key rotated in place must re-sign the modules.
        checksums.append(key)
        # sign-file's RPATH points into make-mod-scripts' sysroot, which rm_work deletes.
        d.appendVar('DEPENDS', ' openssl-native')
    d.appendVarFlag('do_compile', 'file-checksums',
                    ' ' + ' '.join('%s:%s' % (p, os.path.exists(p)) for p in checksums))
}

wendyos_builtin_make_backport() {
	unset CFLAGS CPPFLAGS CXXFLAGS LDFLAGS
	# The backport's Kconfig greps headers under KLIB_BUILD, which an out-of-tree kernel
	# build keeps in its source tree. Copies, not links: kbuild may write a Makefile here.
	klib=${B}/klib
	mkdir -p $klib
	cp ${STAGING_KERNEL_BUILDDIR}/Makefile ${STAGING_KERNEL_BUILDDIR}/.config $klib/
	ln -s ${STAGING_KERNEL_DIR}/include $klib/include
	# From 6.13 kbuild builds external modules in make's working directory unless that is
	# the kernel tree; MO keeps them in the backport tree, as with the devkit.
	(
		# kconf's conf runs on the build host, not with the cross CC bitbake exports.
		export CC="${BUILD_CC}"
		oe_runmake -C ${B}/src KLIB_BUILD=$klib MO=${B}/src ${WENDYOS_BUILTIN_CONFIGURE}
	)
	oe_runmake -C ${B}/src KLIB_BUILD=$klib MO=${B}/src \
		CC="${KERNEL_CC}" LD="${KERNEL_LD}" AR="${KERNEL_AR}" \
		OBJCOPY="${KERNEL_OBJCOPY}" STRIP="${KERNEL_STRIP}" \
		modules
}

python do_compile() {
    import json
    import os
    from pathlib import Path
    import shlex
    import shutil
    import subprocess

    scripts = d.getVar('WENDYOS_BUILTIN_SCRIPTS')
    driver_inputs = wendyos_builtin_import(d, 'driver_inputs')
    resolve_driver_manifest = wendyos_builtin_import(d, 'resolve_driver_manifest')

    def run(args, **kwargs):
        bb.note(' '.join(shlex.quote(str(a)) for a in args))
        if subprocess.run([str(a) for a in args], **kwargs).returncode:
            bb.fatal('%s failed; see the log above' % Path(str(args[0])).name)

    name = d.getVar('WENDYOS_BUILTIN_DRIVER')
    device = d.getVar('WENDYOS_BOARD_ID')
    driver = Path(d.getVar('WENDYOS_BUILTIN_SRC'))
    manifest = resolve_driver_manifest.resolve(
        json.loads((driver / 'driver.json').read_text()), device)
    kbuild = Path(d.getVar('STAGING_KERNEL_BUILDDIR'))
    kver = (kbuild / 'kernel-abiversion').read_text().strip()
    if not kver:
        bb.fatal('kernel-abiversion is empty')

    b = Path(d.getVar('B'))
    unpackdir = Path(d.getVar('UNPACKDIR'))
    modules = b / 'out' / 'modules'
    stub = b / 'stub-devkit'
    stub.mkdir()
    if manifest['build']['kind'] == 'kernel-modules':
        # The devkit's layout, so CI's staging script picks the same closure. It copies
        # native-firmware/ to out/firmware/, which must not exist yet.
        (stub / 'native-modules').symlink_to(kbuild / 'wendyos-driver-modules')
        firmware = Path(d.getVar('WENDYOS_BUILTIN_NATIVE_FIRMWARE'))
        for path in d.getVar('WENDYOS_DRIVER_DEVKIT_FIRMWARE').split():
            if not (firmware / path).is_file():
                bb.fatal('%s: native driver firmware is missing: %s' % (name, path))
            dest = stub / 'native-firmware' / path
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(firmware / path, dest)
        resolved = b / 'driver.json'
        resolved.write_text(json.dumps(manifest, indent=2) + '\n')
        run(['python3', Path(scripts) / 'stage_native_driver.py', stub, resolved, modules])
        staged = sorted(modules.glob('*.ko'))
    else:
        tree = b / 'src'
        shutil.copytree(d.getVar('S'), tree, symlinks=True,
                        ignore=shutil.ignore_patterns('.git'))
        try:
            patches = driver_inputs.select_patches(manifest, kver)
        except ValueError as err:
            bb.fatal('%s: %s' % (name, err))
        for patch in patches:
            with open(unpackdir / patch, 'rb') as f:
                run(['patch', '-d', tree, '-p1'], stdin=f)
        bb.build.exec_func('wendyos_builtin_make_backport', d)

        kos = sorted(tree.rglob('*.ko'))
        names = [ko.name for ko in kos]
        if len(set(names)) != len(names):
            bb.fatal('%s: two modules share a file name: %s' % (name, ' '.join(names)))
        modules.mkdir(parents=True)
        staged = []
        for ko in kos:
            shutil.copyfile(ko, modules / ko.name)
            staged.append(modules / ko.name)
    if not staged:
        bb.fatal('%s: the build produced no .ko' % name)
    run(shlex.split(d.getVar('STRIP')) + ['--strip-debug'] + staged)
    for ko in staged:
        try:
            bb.note('%s: %s' % (ko.name, driver_inputs.check_vermagic(ko, kver)))
        except ValueError as err:
            bb.fatal('%s: %s' % (name, err))

    key = d.getVar('WENDYOS_MODULE_SIGN_KEY')
    if key:
        sign_file = kbuild / 'scripts' / 'sign-file'
        if not os.access(sign_file, os.X_OK):
            bb.fatal('WENDYOS_MODULE_SIGN_KEY is set, but the %s kernel build has no '
                     'scripts/sign-file: it does not sign modules' % d.getVar('MACHINE'))
        env = dict(os.environ, LD_LIBRARY_PATH=d.getVar('STAGING_LIBDIR_NATIVE'))
        for ko in staged:
            run([sign_file, 'sha256', key, kbuild / 'certs' / 'signing_key.x509', ko], env=env)
    else:
        bb.note('WENDYOS_MODULE_SIGN_KEY unset: modules are not signed')

    for download, path in driver_inputs.firmware_layout(manifest):
        dest = b / 'out' / 'firmware' / path
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(unpackdir / download, dest)

    (stub / 'devkit.json').write_text(json.dumps({
        'machine': d.getVar('MACHINE'),
        'device': device,
        'kernel_version': kver,
        'arch': d.getVar('ARCH'),
        'os_id': d.getVar('DISTRO'),
        'sysext_level': d.getVar('WENDYOS_SYSEXT_LEVEL'),
    }, indent=2) + '\n')
    run(['bash', Path(scripts) / 'pack-sysext.sh', '--devkit', stub, '--driver', driver,
         '--modules', modules, '--out', b / (name + '.raw'), '--device', device])

    sidecar = driver_inputs.sidecar_text(manifest, device)
    (b / 'out' / (name + '.conf')).write_text(sidecar)
    pci_ids = [line.split()[1] for line in sidecar.splitlines() if line.startswith('pci ')]
    (b / 'out' / (name + '.rules')).write_text(driver_inputs.udev_rules_text(name, pci_ids))
}

# The key's contents are in file-checksums; its path would tie sstate to one machine.
do_compile[vardepsexclude] += "WENDYOS_MODULE_SIGN_KEY"

# Nothing under /lib/modules: kernel-module-split would package it as kernel-module-*.
do_install() {
	install -d ${D}${WENDYOS_BUILTIN_DIR}
	install -m 0644 ${B}/${WENDYOS_BUILTIN_DRIVER}.raw ${B}/out/${WENDYOS_BUILTIN_DRIVER}.conf \
		${D}${WENDYOS_BUILTIN_DIR}/
	install -D -m 0644 ${B}/out/${WENDYOS_BUILTIN_DRIVER}.rules ${D}${WENDYOS_BUILTIN_RULES}
}
