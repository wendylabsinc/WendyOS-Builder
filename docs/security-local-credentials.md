# Local credentials

New WendyOS images create `wendy` with a locked password. There is no shared
password. The one exception is an image built locally with `bootstrap.sh
--debug`, which has the password `wendy` (see "Debug builds"). Enabling a
console or SSH listener does not unlock the account. Root remains locked for
direct login.

## Provision an individual device

Before depending on local password access, enroll the device and verify that
an authorized operator can open its authenticated Agent host shell. Use a CLI
and Go Agent release that support `wendy device shell`. From a terminal:

```sh
wendy device shell -- passwd wendy
```

Select the intended device using the CLI's device selection options. Enter a
unique password at the prompts, never as a command argument, environment
variable, image build variable, or committed file. The Agent's host shell runs
as root and requires authenticated mTLS operator access; this procedure does
not depend on the locked local password or sudo.

The password-changing PAM stack requires at least 15 characters and at least
one uppercase letter, lowercase letter, digit, and other character. These
checks also apply when root runs `passwd`. `pam_unix` consumes the password
already checked by `pam_pwquality`. The image includes Shadow's PAM-enabled
`passwd`, rather than relying on the BusyBox implementation.

Verify password login on the enabled console or SSH path before ending the
administrative session. SSH key authentication is a separate policy; a key
does not supply the password required by authenticated sudo. The sudo policy
must be assessed separately.

To disable local password authentication again, use the authenticated host
shell to run `passwd -l wendy`. Check the account with `passwd -S wendy`.
This locks the password only: console login and sudo are refused, but an SSH
key for `wendy` keeps working, as it does with the shipped `*` field. To refuse
SSH as well, remove `/home/wendy/.ssh/authorized_keys`. Neither replaces
authorization of Agent certificates.

Do not disable `wendy` with an expiry date (`usermod --expiredate`) on a device
that runs apps. `wendy` also runs the user session that provides audio to apps,
and an expired account cannot start it, so app audio stops from the next boot.
`usermod --expiredate '' wendy` enables the account again.

Every login program uses the same PAM stack: `login`, `su`, `sshd` and `sudo`
check the account through `common-auth` and `common-account`, and `passwd`
through `common-password`.

## Updates and recovery

On every board with A/B updates, `/etc` is a writable overlay, and every change
to it is kept on `/data`, in `/data/etc-overlay/etc`. Both slots use the same
folder. A password set with `passwd`, a lock set with `passwd -l`, and an
account expiry therefore survive updates, rollbacks and slot switches. The
device keeps its whole `wendy` entry, so password aging limits that a later
image sets for `wendy` do not reach the device.

When `/data` is not mounted, no overlay is laid and the slot uses the image's
own `/etc`. `wendy` then has no password, or the password `wendy` on a local
debug image. This is a recovery case: a CI pull-request image still opens a
root shell on its console (see "Debug builds"), and a release image is
reflashed. A password set during such a boot goes into the
slot's own `/etc` and is hidden again once `/data` is mounted. The same holds
for a boot after a conversion to an encrypted `/data` that did not finish,
when the saved `/data` content could not be unpacked: that boot lays no
overlay, although `/data` is mounted. The next boot tries again.

The conversion to an encrypted `/data` carries the overlay's folder across, so
the password is kept. Any other wipe of `/data` removes it, and the device must
be provisioned again. A reinstall that keeps `/data` keeps the password. Agent
enrollment is stored under `/var/lib/wendy`, which is mounted from
`/data/wendy` for A/B updates. Verify authenticated Agent access before and
after the update.

This change does not rewrite credentials on a running device. An image from
before it has no overlay and uses its own `/etc`. The slot that holds the
previous image keeps the legacy shared password until it is overwritten, and a
rollback boots it again. After the first update to a locked image, apply one
more update to overwrite that slot, and validate the recovery process. Systems
with a downstream persistent `/etc/shadow` must remove the legacy shared
credential separately while preserving unique provisioned credentials.

If an unenrolled device has no approved administrative access path, use the
deployment's authorized enrollment or recovery procedure. Do not restore a
shared password to make an image accessible. Operators using an older Agent
without host-shell support must establish a supported provisioning path
before installing this image.

## Debug builds

Images built locally with `bootstrap.sh --debug` (`WENDYOS_BUILD_KIND` is
"local" and `WENDYOS_DEBUG = "1"`) give `wendy` the password `wendy`. Login
does not ask to change it. These images open no root shell on the console:
log in as `wendy`. Never deploy such an image.

CI pull-request images set `WENDYOS_CONSOLE_AUTOLOGIN = "1"`. On these images
the serial console and the screen open a root shell without a login, so a
board can still be debugged when the Agent or the network is down. This adds
no credential: `wendy` has no password, root stays locked, and SSH still needs
a key or a provisioned password. The build fails if the setting is used
without `WENDYOS_DEBUG = "1"` and an enabled console login, or on any build
that CI does not stamp as a pull-request build (`WENDYOS_BUILD_KIND` "pr"),
local builds included. Never deploy an image built with it. CI nightly images
also set `WENDYOS_DEBUG = "1"`, but get neither the password nor the root
shell.

A device keeps the `wendy` entry it got on its first boot with `/data` (see
"Updates and recovery"). So a device that first ran a local debug image keeps
the password `wendy` after an update to any other image, release images
included. Before using such a device as a real device, reflash `/data`, or
empty `/data/etc-overlay/etc` while the `/etc` overlay is not mounted. Emptying
it also removes every other change the device made to `/etc`, such as its SSH
host keys. The reverse also holds: a local debug image installed as an update
on a device that already has its own entry does not set the password `wendy`.

## Assessment evidence

This addresses the shared source credential associated with GPOS
V-203625, V-203627, V-203634, and V-203676. Password quality is enforced on
PAM password changes; privileged raw hash writes such as `usermod -p` or
`chpasswd -e` bypass PAM and are not approved provisioning paths.

Record the exact image and Agent release, resolved packages and PAM files,
locked initial account state, rejected weak passwords, accepted unique
credential, login behavior, and A/B update and recovery results. Password
history, aging, MFA, account lifecycle and deployment authorization remain
separate requirements. The included Linux integration test exercises the
password-changing stack; it does not establish compliance of a built device.
