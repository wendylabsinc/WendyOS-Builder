# WENDYOS_VERSION, which DISTRO_VERSION follows. CI (auto.conf) and the Makefile
# set it; a bare bitbake run gets the newest X.Y.Z tag from this layer's git.
# Set at ConfigParsed so the value lands in the config hash (a ${@...} call to
# git would not); a new tag takes effect at the next config parse.
#
# Workers parse the config again. They reuse the value the server recorded, so
# a tag fetched mid-build cannot give some tasks a different DISTRO_VERSION.

addhandler wendyos_version_eventhandler
wendyos_version_eventhandler[eventmask] = "bb.event.ConfigParsed"
python wendyos_version_eventhandler() {
    d = e.data
    if d.getVar('WENDYOS_VERSION'):
        return
    worker = bool(d.getVar('BB_WORKERCONTEXT'))
    handoff = os.path.join(d.getVar('PERSISTENT_DIR'), 'wendyos-version')
    if worker and os.path.exists(handoff):
        with open(handoff) as f:
            d.setVar('WENDYOS_VERSION', f.read().strip())
        return

    cls = bb.utils.which(d.getVar('BBPATH'), 'classes/wendyos-version.bbclass')
    layerdir = os.path.dirname(os.path.dirname(cls))
    reason = ''
    try:
        version = bb.process.run(['bash', 'scripts/release-version.sh', 'current'], cwd=layerdir)[0].strip()
    except bb.process.CmdError as err:
        version = ''
        lines = (getattr(err, 'stderr', None) or str(err)).strip().splitlines()
        reason = lines[-1] if lines else 'git failed'
    if not version:
        if not worker:
            bb.warn('No X.Y.Z release version from %s (%s); the image will report 0.0.0-dev' % (layerdir, reason))
        version = '0.0.0-dev'
    if not worker:
        bb.utils.mkdirhier(os.path.dirname(handoff))
        with open(handoff + '.tmp', 'w') as f:
            f.write(version + '\n')
        os.replace(handoff + '.tmp', handoff)
    d.setVar('WENDYOS_VERSION', version)
}
