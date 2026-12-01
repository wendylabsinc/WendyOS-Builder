# Image-builder CI security

The image-builder workflow runs only for pushes, manual dispatches and
same-repository pull requests. Every other event, every fork pull request and
every Dependabot update stops at `detect-changes`, before a job allocates the
persistent runner, authenticates to cloud storage, or publishes driver images.
The image, publish and driver jobs all need `detect-changes`, so that one
condition gates them all, and a trigger added later stays out until it is
listed there. Pushes are trusted because the workflow takes them only from
`main` and from release tags.

Forks still receive the GitHub-hosted publisher, script and workflow-security
checks. `Required CI` fails on a fork pull request and says why, so a fork can
not merge without an image build. Maintainers must review external changes
before placing them on an organization branch for a full image build.

Actions are pinned to full upstream commit SHAs, each named by its exact
release. Dependabot proposes version updates once a month, for releases at
least 14 days old: minor and patch releases in one grouped pull request, each
major release in its own. Security updates are not delayed or grouped.

An update is third-party code, so it does not build on the image builder by
itself: `Required CI` fails until a maintainer acts on the pull request. Read
the diff first, then push a commit to the Dependabot branch (an empty one is
enough). The gate can not tell that push from any other maintainer action:
`Update branch` and reopening the pull request also start the build, so do
neither before reading the diff. After a maintainer's commit Dependabot stops
rebasing the pull request, and it must be kept up to date by hand.

Jobs that can publish restore no shared cache and compile nothing. One
unprivileged job per workflow run builds the publisher, without a cache, and the
publishing jobs download that binary as a run artifact. Any job of the run can
replace a run artifact, so each one runs the binary only if it matches the
SHA-256 the building job gave as its output. Jobs declare their token
permissions. Read-only checkouts do not persist Git credentials. The
release/promotion jobs retain authentication for intentional Git pushes. The
driver workflow receives only its two named OIDC configuration secrets, rather
than every caller secret.

Jobs that can publish also unpack artifacts that the image builder uploaded.
download-artifact releases before v7 write an archive entry with `..` in its
path outside the download folder, so the test requires v7 or later.

Devices trust everything in `wendyos-images-public`, so two rules keep
unreviewed code out of the part they read. First, a pull-request run
authenticates as its own cloud identity (`GCP_PR_WORKLOAD_IDENTITY_PROVIDER`,
`GCP_PR_SERVICE_ACCOUNT`); nightly and release jobs keep
`GCP_WORKLOAD_IDENTITY_PROVIDER` and `GCP_SERVICE_ACCOUNT`. A job that serves
both selects by `github.event_name`. PR cleanup uses the PR identity for every
event, because it only deletes under `pr/`. A pull request writes to the bucket
only through the publisher, which keeps it under `pr/<N>/`; the shared firmware
mirror is filled by runs on `main`. Until the two PR secrets exist, each
selection falls back to the release identity, so this rule changes nothing yet.

Second, every other run builds only a commit that is on `main`, which changes
only through approved pull requests. `detect-changes` fails a push, tag or manual run
when the checked-out commit (the `version` input, when set) or the run's own
commit is not an ancestor of `origin/main`, before any job holds an OIDC token.
`version` must be a full commit SHA: later jobs check it out again, and a branch
or tag could move in between. `promote.yml` applies the same rule before it tags.
`drivers.yml` applies the same rule when dispatched alone. To build a branch,
open a pull request: its images go to `pr/<N>/` and install with
`wendy os install --pr <N>`. A nightly that was built from a branch before this
rule can not be released.

Neither rule is a boundary. A manual run executes the workflow file of the
branch it starts from, a pushed tag the file at the tagged commit, and a
same-repository pull request its own copy, all with the repository's secrets. A
malicious branch deletes the gate and names the release secrets. The rules stop
accidents and misuse of the unmodified workflow; only the cloud and tag controls
under "Cloud identity and release tags" bind.

`Workflow security` runs on every PR. `ci_security_test.py` applies the rules
above to every workflow and job instead of to named ones: a job with its own
runner, a write token, secrets or a called workflow must sit behind the gate.
It checks the patterns it knows, and is not a proof. zizmor then reports
findings of medium severity and confidence or higher, in its default persona;
its stricter personas report more, and need review by hand. It uses the CLI
because the vendor action does not expose `--no-config` and `--no-ignores`.
These flags prevent inline exclusions from suppressing the audit. Both tools are
installed from `.github/scripts/requirements.txt`, pinned by hash. The AI
security review installs its SDK the same way, from `.github/security-review/`.
Add this check to the default-branch ruleset after its first successful run.

Two findings stay below the threshold on purpose: the release and promotion
checkouts keep their credentials because those jobs push tags. Cache poisoning
is reported below it too, so the test holds the no-cache rule.

```sh
python3 -m venv /tmp/workflow-audit
/tmp/workflow-audit/bin/pip install --require-hashes -r .github/scripts/requirements.txt
/tmp/workflow-audit/bin/python .github/scripts/ci_security_test.py
/tmp/workflow-audit/bin/zizmor --offline --no-config --no-ignores --min-severity medium --min-confidence medium .github
```

## Required infrastructure controls

The gate and its test are defense in depth. A pull request runs its own copy of
the workflow and of the test, so a malicious one can remove both; GitHub must
require approval for every external contributor. This repository and
all other non-archived public organization repositories were verified to use that
policy on 2026-11-12. Approval must cover changes to workflows and executed scripts.

Same-repository PRs still execute on the image builder and share persistent Yocto
caches with releases. A stolen collaborator account remains a risk. Runner-group
restrictions must bind access to trusted workflow refs, and unreviewed builds need
isolation from release machines and writable release caches. Cloud OIDC trust must
also distinguish PR image storage from production release storage, as set out below.

The investigation could not read organization runner groups or audit logs because
the available CLI token lacked organization permissions. These controls and
cloud-side IAM need verification before treating the release infrastructure as
fully hardened. A clean workflow scan does not establish runner or account safety.

### Cloud identity and release tags

Required, and not in place: until then any branch of this repository can obtain
the identity that rewrites production manifests. The cloud configuration could
not be read for this document, so check each step against what exists. In order:

1. **PR identity.** Create a second service account, and a second workload
   identity pool with its own GitHub provider. It must be a second pool: a
   `principalSet` names a pool, not a provider, so a PR provider added to the
   release pool would let its tokens impersonate the release account. Provider
   condition: `assertion.repository == 'wendylabsinc/WendyOS-Builder'`, for
   every event, because the orphan sweep runs on a schedule. On the bucket,
   grant the account `roles/storage.objectUser` with the IAM condition
   `resource.name.startsWith('projects/_/buckets/wendyos-images-public/objects/pr/')`,
   and `roles/storage.objectViewer` without one: object listing cannot be
   limited by `resource.name`, cleanup needs it, and the objects are public
   anyway. Bucket-level conditions need uniform bucket-level access.
2. Set `GCP_PR_WORKLOAD_IDENTITY_PROVIDER` and `GCP_PR_SERVICE_ACCOUNT`, then
   check that a pull request still builds, installs and is cleaned up.
3. **Release identity.** GitHub signs the token's claims, so workflow code can
   not forge them. Give the release provider this attribute condition:

   ```
   assertion.repository == 'wendylabsinc/WendyOS-Builder'
   && assertion.event_name != 'pull_request'
   && (assertion.ref == 'refs/heads/main'
       || assertion.ref.matches('^refs/tags/[0-9]+[.][0-9]+[.][0-9]+$'))
   ```

   The release account's `roles/iam.workloadIdentityUser` must name only that
   pool: `principalSet://iam.googleapis.com/projects/PROJECT_NUMBER/locations/global/workloadIdentityPools/POOL_ID/attribute.repository/wendylabsinc/WendyOS-Builder`,
   with `attribute.repository=assertion.repository` mapped. If other
   repositories share the provider, map the expression above to a custom
   attribute instead and bind the account to that attribute. Stricter, and
   enough for these workflows: allow only the `push` and `workflow_dispatch`
   events, which also refuses `pull_request_target`, whose ref is the default
   branch. To be verified: Google's examples for GitHub show `==`, `&&` and
   `assertion.ref`, but not `matches()`, so try the condition on a throwaway
   provider first (`1.2.3` passes; `nightly-1` and `1.2.3-rc1` do not). Google
   also recommends the numeric `assertion.repository_id` (1057365460 here) over
   the name, which can be registered again after a rename.
4. **Release tags.** A tag ref satisfies that condition, and today anyone with
   write access can create one on any commit; the repository has no tag
   ruleset (checked 2026-12-01). Add one for `*.*.*` that restricts creations,
   updates and deletions. `promote.yml` pushes the tag with the workflow token,
   which that ruleset will refuse. Do not answer that by letting the workflow
   token bypass it: every run with `contents: write` holds one, including a
   `promote.yml` dispatched from an unreviewed branch. GitHub lists roles,
   teams, GitHub Apps and Dependabot as bypass actors; whether the workflow
   token can be one is to be verified. Open question, not decided here: who
   creates release tags, a maintainer by hand or `promote.yml` with a
   credential that only a run on `main` can read.
5. Delete the fallback: the trailing `|| secrets.GCP_...` of each selection in
   `build.yml` and `pr-cleanup.yml`, and change the assertion marked "Migration
   aid" in `ci_security_test.py` to expect no identity. A pull request without
   its own identity then fails instead of borrowing the release one.
