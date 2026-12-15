# Layer pins

Every upstream Yocto layer is pinned to a known commit, so a build today and a
build next month use the same sources.

## Default pins

The default pins (commit hashes for `bitbake`, `openembedded-core`,
`meta-tegra`, `meta-raspberrypi` and the rest) live in
[`scripts/upstream-repos.env`](../scripts/upstream-repos.env) as `SRCREV_*`
variables. That set is the blacksail pin set: every board builds on Yocto 6.1
"blacksail" against the same layer commits.

`bootstrap.sh` (which `make setup` runs) clones the layers that the board's
`bblayers.conf` uses into `repos/<tree>/<folder>`, where `<tree>` is
`WENDYOS_LAYER_TREE` (default `blacksail`). It skips the others.

## Per-board overrides

Each board directory can hold a `repos.overrides` file
(`conf/template/boards/<board-id>/repos.overrides`). When present,
`bootstrap.sh` sources it after the defaults are set and before the repo list
is built. A board can then override one or more layers without touching the
shared defaults or the other boards.

Four kinds of override are supported:

- **Pin a different commit:**
  ```sh
  SRCREV_TEGRA="<commit-hash>"
  ```
- **Replace a source URL**, for example to use a fork:
  ```sh
  URL_TEGRA="https://github.com/my-org/meta-tegra-fork.git"
  ```
- **Add an extra clone** next to the defaults, for when a board needs a
  second copy of a layer at a different commit:
  ```sh
  SRCREV_TEGRA_THOR="<commit-hash>"
  REPOS_EXTRA+=(
      "1|https://github.com/OE4T/meta-tegra.git|meta-tegra-thor|${SRCREV_TEGRA_THOR}"
  )
  ```
  Each entry is `enabled|url|folder|commit`: `1` to clone it, the repository
  URL, the folder name under `repos/<tree>/` (empty means the URL's name), and
  the commit. Then point the board's `bblayers.conf` (or an include fragment)
  at the new folder instead of the default `meta-tegra`.
- **Use another layer tree:** set `WENDYOS_LAYER_TREE`, which picks the folder
  under `repos/` and the `sstate-cache/` subfolder. Every board uses
  `blacksail` today.

## Checking for conflicts

The shared `repos/<tree>/` directory holds one clone per folder name. If two
boards pin the same folder to different commits, they cannot both be right:
bootstrapping one moves the clone away from the other.

Run `scripts/check-repo-pins.sh` to catch that. It is a manual check, not part
of CI, so run it after you change any pin. When a board really needs its own
copy, use `REPOS_EXTRA` with a different folder name.
