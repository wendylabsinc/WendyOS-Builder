#!/usr/bin/env python3
"""Hold the CI trust boundaries: which events and jobs may reach runners, tokens and secrets."""
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import unittest

import yaml

ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = ROOT / '.github' / 'workflows'
REPOSITORY = 'wendylabsinc/WendyOS-Builder'
SAME_REPOSITORY = 'github.event.pull_request.head.repo.full_name == github.repository'
NOT_DEPENDABOT = "github.actor != 'dependabot[bot]'"
NOT_A_PULL_REQUEST = "github.event_name != 'pull_request'"
# The only condition that lets an event into the image, publish and driver jobs.
BUILD_GATE = ("github.event_name == 'push' || github.event_name == 'workflow_dispatch' || "
              f"(github.event_name == 'pull_request' && {SAME_REPOSITORY} && {NOT_DEPENDABOT})")
# A new trigger needs a decision here first: these never run code from a fork with a token.
TRIGGERS = {'push', 'pull_request', 'workflow_dispatch', 'workflow_call', 'schedule'}
# Jobs that push tags or releases with the checkout's own credentials.
PUSHES_WITH_CHECKOUT_TOKEN = {('build.yml', 'publish'), ('promote.yml', 'promote')}
STATUS_FUNCTION = re.compile(r'\b(always|cancelled|failure|success)\(\)')
# The commits main has pointed at; an ancestor of main may be a merged branch's own commit.
MAIN_LINE = 'git rev-list --first-parent refs/remotes/origin/main'
# Digest-named and hash-checked by every reader, so a pull request may add to it but not replace.
MIRROR = 'gcloud storage cp --no-clobber "drivers/$DRIVER/build/firmware/$path" "gs://${PUBLIC_BASE##*/}/${object}"'
# The release identity writes what devices install; the GCP_PR_* one only a pull request's pr/<N>/
# and new objects of the firmware mirror.
IDENTITY_SECRET = re.compile(r'secrets\.GCP_(PR_)?(?:WORKLOAD_IDENTITY_PROVIDER|SERVICE_ACCOUNT)\b')


def load(name):
    document = yaml.safe_load((WORKFLOWS / name).read_text())
    # YAML 1.1 reads the bare key `on` as the boolean true.
    triggers = document.get('on', document.get(True))
    if not isinstance(triggers, dict):
        triggers = dict.fromkeys([triggers] if isinstance(triggers, str) else triggers)
    return document, triggers


WORKFLOW_FILES = sorted(path.name for path in WORKFLOWS.glob('*.y*ml'))
LOADED = {name: load(name) for name in WORKFLOW_FILES}
TRIGGERS_OF = {name: set(LOADED[name][1]) for name in WORKFLOW_FILES}
JOBS = [(name, job, body) for name in WORKFLOW_FILES for job, body in LOADED[name][0]['jobs'].items()]


def condition(body):
    text = ' '.join(str(body.get('if', '')).split())
    return text.removeprefix('${{').removesuffix('}}').strip()


def conjuncts(expression):
    """Terms that must all hold; none when a top-level || could bypass any of them."""
    terms, depth, start, index = [], 0, 0, 0
    while index < len(expression):
        char = expression[index]
        depth += (char == '(') - (char == ')')
        if depth == 0 and expression.startswith('||', index):
            return []
        if depth == 0 and expression.startswith('&&', index):
            terms.append(expression[start:index].strip())
            start = index + 2
            index += 1
        index += 1
    return terms + [expression[start:].strip()]


def needs(body):
    value = body.get('needs', [])
    return [value] if isinstance(value, str) else value


def must_succeed(body):
    """The needed jobs that have succeeded whenever this job runs."""
    expression = condition(body)
    if not STATUS_FUNCTION.search(expression):
        # Implicit success(): every needed job succeeded.
        return needs(body)
    named = [re.fullmatch(r"needs\.([\w-]+)\.result == 'success'", term) for term in conjuncts(expression)]
    return [match[1] for match in named if match and match[1] in needs(body)]


def github_hosted(body):
    # The exact label form: a self-hosted runner may carry any other label.
    return bool(re.fullmatch(r'(ubuntu|macos|windows)-(latest|\d+(\.\d+)?)', str(body.get('runs-on'))))


def privileged(name, body):
    """A job that fork code must never reach: own runner, write token, secrets or a called workflow."""
    permissions = body.get('permissions', LOADED[name][0].get('permissions'))
    write = not isinstance(permissions, dict) or 'write' in permissions.values()
    return 'uses' in body or not github_hosted(body) or write or 'secrets.' in yaml.safe_dump(body)


def trusted(name, job, seen=()):
    """Whether a job can only run for an event the build gate would also accept."""
    jobs = LOADED[name][0]['jobs']
    body, expression = jobs[job], condition(jobs[job])
    terms = conjuncts(expression)
    if 'pull_request' not in TRIGGERS_OF[name] or expression == BUILD_GATE:
        return True
    if NOT_A_PULL_REQUEST in terms or {SAME_REPOSITORY, NOT_DEPENDABOT} <= set(terms):
        return True
    if job in seen:
        return False
    # One trusted ancestor is enough.
    return any(trusted(name, parent, seen + (job,)) for parent in must_succeed(body))


def identity_expressions(name, body):
    """Every ${{ }} of a job, or of its workflow's env, that could read a cloud identity secret."""
    text = json.dumps([body, LOADED[name][0].get('env')], default=str)
    return [found for found in re.findall(r'\$\{\{(.*?)\}\}', text) if re.search(r'GCP_|secrets(?!\.\w)', found)]


def identity(expression, event, pr_secrets=True):
    """The cloud identity an expression selects for an event: 'pr', 'release' or neither."""
    def value(term):
        secret = IDENTITY_SECRET.fullmatch(term)
        if secret:
            return ('pr' if pr_secrets else '') if secret[1] else 'release'
        compared = re.fullmatch(r"github\.event_name (==|!=) '(\w+)'", term)
        if not compared:
            raise ValueError(f'no rule for {term!r} in a cloud identity expression')
        return (compared[2] == event) == (compared[1] == '==')

    # && and || return an operand and stop early, as in GitHub's expressions.
    chosen = ''
    for alternative in expression.split('||'):
        chosen = True
        for term in alternative.split('&&'):
            chosen = chosen and value(term.strip())
        if chosen:
            break
    return chosen


def main_gate(name):
    """The job, and its step, that lets only a commit on main past it."""
    for job, body in LOADED[name][0]['jobs'].items():
        for index, step in enumerate(body.get('steps', [])):
            if MAIN_LINE in str(step.get('run', '')):
                return job, index
    return None, None


def follows(name, job, gate):
    """Whether a job runs only after the gate job succeeded."""
    parents = must_succeed(LOADED[name][0]['jobs'][job])
    return gate in parents or any(follows(name, parent, gate) for parent in parents)


def feeds_a_privileged_job(name, job):
    """Whether a privileged job waits for this one, and so may use what it built."""
    jobs = LOADED[name][0]['jobs']

    def ancestors(child):
        return {parent for direct in needs(jobs[child]) for parent in {direct} | ancestors(direct)}

    return any(privileged(name, body) and job in ancestors(other) for other, body in jobs.items())


def steps(body, action):
    return [step for step in body.get('steps', []) if str(step.get('uses', '')).startswith(action + '@')]


def evaluate(expression, event, fork=False, actor='maintainer', cancelled=False, detected='success', devices='rpi4'):
    # ref_type is 'tag', the value that opens the most jobs, whatever the event.
    values = {'github.event_name': event, 'github.actor': actor, 'github.ref_type': 'tag',
              'github.event.pull_request.head.repo.full_name': 'outside/fork' if fork else REPOSITORY,
              'github.repository': REPOSITORY, 'needs.publish.result': detected,
              'needs.promote.result': detected, 'needs.publisher.result': detected,
              'needs.detect-changes.result': detected, 'needs.detect-changes.outputs.devices': devices}
    # GitHub adds success() to a condition that names no status function.
    implicit = not STATUS_FUNCTION.search(expression)
    expression = expression or 'True'
    status = {'always()': True, 'cancelled()': cancelled, 'success()': detected == 'success',
              'failure()': detected == 'failure'}
    for key, value in list(values.items()) + list(status.items()):
        expression = expression.replace(key, repr(value))
    expression = expression.replace('&&', ' and ').replace('||', ' or ')
    expression = re.sub(r'!(?!=)', ' not ', expression)
    # The input is this repository's own workflow text, evaluated without builtins.
    return bool(eval(expression, {'__builtins__': {}})) and (not implicit or detected == 'success')


BUILD_JOBS = LOADED['build.yml'][0]['jobs']
GATED = [job for job in BUILD_JOBS if job != 'required-ci']


def runs(job, event, fork=False, actor='maintainer', **state):
    """Whether a build.yml job runs, given that every gated job needs detect-changes."""
    if not evaluate(condition(BUILD_JOBS['detect-changes']), event, fork, actor):
        return job != 'detect-changes' and evaluate(condition(BUILD_JOBS[job]), event, fork, actor, detected='skipped')
    return evaluate(condition(BUILD_JOBS[job]), event, fork, actor, **state)


class TrustBoundaryTests(unittest.TestCase):
    """Rules over every workflow and job, so a new one cannot quietly miss them."""

    def test_only_reviewed_triggers_are_used(self):
        for name in WORKFLOW_FILES:
            with self.subTest(workflow=name):
                self.assertLessEqual(TRIGGERS_OF[name], TRIGGERS)

    def test_pushes_are_trusted_only_from_main_and_release_tags(self):
        for name in WORKFLOW_FILES:
            if 'push' in TRIGGERS_OF[name]:
                with self.subTest(workflow=name):
                    push = LOADED[name][1]['push'] or {}
                    self.assertEqual(push.get('branches'), ['main'])
                    self.assertIn(push.get('tags'), [None, ['[0-9]+.[0-9]+.[0-9]+']])

    def test_every_job_declares_its_token_permissions(self):
        for name, job, body in JOBS:
            with self.subTest(workflow=name, job=job):
                # A mapping, not the write-all or read-all shorthand.
                self.assertIsInstance(body.get('permissions', LOADED[name][0].get('permissions')), dict)

    def test_privileged_jobs_never_run_for_untrusted_code(self):
        for name, job, body in JOBS:
            if privileged(name, body):
                with self.subTest(workflow=name, job=job):
                    self.assertTrue(trusted(name, job))

    def test_reusable_workflows_have_no_trigger_of_their_own(self):
        called = {name for name in WORKFLOW_FILES if 'workflow_call' in TRIGGERS_OF[name]}
        for name in called:
            with self.subTest(workflow=name):
                self.assertLessEqual(TRIGGERS_OF[name], {'workflow_call', 'workflow_dispatch'})
        for name, job, body in JOBS:
            if 'uses' in body:
                with self.subTest(workflow=name, job=job):
                    self.assertIn(body['uses'].removeprefix('./.github/workflows/'), called)
                    self.assertNotEqual(body.get('secrets'), 'inherit')

    def test_checkouts_keep_no_credentials_unless_the_job_pushes(self):
        for name, job, body in JOBS:
            for step in steps(body, 'actions/checkout'):
                with self.subTest(workflow=name, job=job):
                    kept = step.get('with', {}).get('persist-credentials') is not False
                    self.assertEqual(kept, (name, job) in PUSHES_WITH_CHECKOUT_TOKEN)

    def test_privileged_jobs_and_what_feeds_them_restore_no_shared_cache(self):
        for name, job, body in JOBS:
            if not (privileged(name, body) or feeds_a_privileged_job(name, job)):
                continue
            for step in body.get('steps', []):
                action = str(step.get('uses', '')).split('@')[0]
                with self.subTest(workflow=name, job=job, action=action):
                    self.assertFalse(action.startswith('actions/cache'))
                    # setup-go caches unless told not to; the other setup actions only when asked.
                    default = action == 'actions/setup-go'
                    self.assertFalse(step.get('with', {}).get('cache', default))

    def test_python_packages_are_installed_by_hash(self):
        for name, job, body in JOBS:
            for step in body.get('steps', []):
                if re.search(r'\bpip3? install\b', str(step.get('run', ''))):
                    with self.subTest(workflow=name, job=job):
                        self.assertIn('--require-hashes', step['run'])

    def test_artifacts_are_extracted_inside_their_folder(self):
        # Before v7, an entry such as x/../../file is written outside the download path.
        for name in WORKFLOW_FILES:
            text = (WORKFLOWS / name).read_text()
            for major in re.findall(r'uses: actions/download-artifact@[0-9a-f]{40} # v(\d+)\.', text):
                with self.subTest(workflow=name, major=major):
                    self.assertGreaterEqual(int(major), 7)

    def test_actions_are_pinned_to_a_commit_named_by_its_release(self):
        for name in WORKFLOW_FILES:
            for line in (WORKFLOWS / name).read_text().splitlines():
                if re.match(r'\s*(- )?uses: (?!\./)', line):
                    with self.subTest(workflow=name, line=line.strip()):
                        self.assertRegex(line, r'uses: [\w./-]+@[0-9a-f]{40} # v\d+\.\d+\.\d+$')

    def test_pull_requests_select_their_own_cloud_identity(self):
        for name, job, body in JOBS:
            if 'pull_request' not in TRIGGERS_OF[name] or NOT_A_PULL_REQUEST in conjuncts(condition(body)):
                continue
            # A called workflow sees only the secrets its caller selects here.
            for expression in identity_expressions(name, body):
                with self.subTest(workflow=name, job=job, expression=expression):
                    self.assertEqual(identity(expression, 'pull_request'), 'pr')
                    # Migration aid, until the GCP_PR_* secrets exist: expect only '' once the fallback is removed.
                    self.assertIn(identity(expression, 'pull_request', pr_secrets=False), ['', 'release'])

    def test_pull_requests_write_to_the_bucket_only_through_the_publisher(self):
        # The publisher keeps a pull request under pr/<N>/; a hand-written copy has no such prefix.
        for name, job, body in JOBS:
            for step in body.get('steps', []):
                script = str(step.get('run', ''))
                if MIRROR in script:
                    self.assertIn('object="driver-firmware/sha256/${digest}"', script)
                    script = script.replace(MIRROR, '')
                if re.search(r'\b(gcloud storage|gsutil)\b.* (cp|mv|rsync) ', script):
                    with self.subTest(workflow=name, job=job, step=step.get('name')):
                        self.assertEqual(condition(step), NOT_A_PULL_REQUEST)

    def test_pull_requests_fill_the_firmware_mirror(self):
        # Some runners can not reach the upstream host, so each new file must be fetched only once.
        [step] = [step for step in LOADED['drivers.yml'][0]['jobs']['build']['steps']
                  if MIRROR in str(step.get('run', ''))]
        self.assertEqual(condition(step), '')

    def test_jobs_build_the_commit_the_main_gate_checked(self):
        for name in ['build.yml', 'drivers.yml']:
            for job, body in LOADED[name][0]['jobs'].items():
                for step in steps(body, 'actions/checkout'):
                    with self.subTest(workflow=name, job=job):
                        self.assertNotIn('ref', step.get('with', {}))

    def test_main_is_never_named_by_the_short_name_a_tag_can_take(self):
        scripts = [path for path in (ROOT / 'scripts').glob('*.sh') if not path.name.endswith('.test.sh')]
        for path in [WORKFLOWS / name for name in WORKFLOW_FILES] + scripts:
            code = re.sub(r'^\s*#.*$', '', path.read_text(), flags=re.M)
            with self.subTest(file=path.name):
                self.assertNotRegex(code, r'(?<!refs/remotes/)\borigin/main\b')

    def test_the_release_identity_is_selected_only_behind_the_main_gate(self):
        for name, job, body in JOBS:
            if any(identity(expression, 'workflow_dispatch') == 'release'
                   for expression in identity_expressions(name, body)):
                with self.subTest(workflow=name, job=job):
                    gate, _ = main_gate(name)
                    self.assertTrue(gate and follows(name, job, gate))

    def test_the_main_gate_runs_before_anything_else_outside_a_pull_request(self):
        script = BUILD_JOBS['detect-changes']['steps'][1].get('run')
        for name in ['build.yml', 'drivers.yml']:
            with self.subTest(workflow=name):
                job, index = main_gate(name)
                self.assertIsNotNone(job)
                body = LOADED[name][0]['jobs'][job]
                checkout, gate = body['steps'][:2]
                # All of main is fetched, no step runs before the gate, and its job cannot publish.
                self.assertEqual((steps(body, 'actions/checkout')[0], index), (checkout, 1))
                self.assertEqual(checkout['with'].get('fetch-depth'), 0)
                self.assertEqual(condition(gate), NOT_A_PULL_REQUEST)
                self.assertEqual(gate['run'], script)
                self.assertFalse(privileged(name, body))


class BuildGateTests(unittest.TestCase):
    """The gate's behaviour, event by event."""

    def test_forks_never_reach_image_or_publishing_jobs(self):
        for name in GATED:
            with self.subTest(job=name):
                self.assertFalse(runs(name, 'pull_request', fork=True))

    def test_dependabot_updates_build_only_after_a_maintainer_pushes(self):
        for name in GATED:
            with self.subTest(job=name):
                self.assertFalse(runs(name, 'pull_request', actor='dependabot[bot]'))
        self.assertTrue(runs('build', 'pull_request', actor='maintainer'))

    def test_unlisted_events_never_reach_image_or_publishing_jobs(self):
        for event in ['pull_request_target', 'workflow_run', 'issue_comment', 'pull_request_review', 'schedule']:
            for fork in [False, True]:
                for name in GATED:
                    with self.subTest(event=event, fork=fork, job=name):
                        self.assertFalse(runs(name, event, fork=fork))

    def test_same_repository_prs_keep_image_and_driver_coverage(self):
        for name in ['detect-changes', 'build', 'publish-pr', 'drivers']:
            with self.subTest(job=name):
                self.assertTrue(runs(name, 'pull_request'))
        self.assertFalse(runs('publish', 'pull_request'))

    def test_push_and_manual_builds_still_run(self):
        for event in ['push', 'workflow_dispatch']:
            for name in ['detect-changes', 'build', 'publish', 'drivers']:
                self.assertTrue(runs(name, event))
            self.assertFalse(runs('publish-pr', event))

    def test_no_publishing_after_failed_or_skipped_detection(self):
        for result in ['failure', 'cancelled', 'skipped']:
            for name, event in [('build', 'pull_request'), ('drivers', 'pull_request'),
                                ('publish-pr', 'pull_request'), ('publish', 'push'),
                                ('publisher', 'push'), ('promote', 'push')]:
                self.assertFalse(evaluate(condition(BUILD_JOBS[name]), event, detected=result))
        self.assertFalse(evaluate(condition(BUILD_JOBS['drivers']), 'pull_request', cancelled=True))

    def test_driver_only_pr_still_runs_drivers_without_os_build(self):
        self.assertFalse(runs('build', 'pull_request', devices=''))
        self.assertTrue(runs('drivers', 'pull_request', devices=''))

    def test_required_check_explains_a_skipped_build_and_still_fails(self):
        job = BUILD_JOBS['required-ci']
        self.assertEqual(condition(job), 'always()')
        self.assertFalse(privileged('build.yml', job))
        script = job['steps'][0]['run']

        def check(detect, build, devices, publisher='success'):
            env = {'PATH': os.environ['PATH'], 'DETECT_RESULT': detect, 'BUILD_RESULT': build, 'DEVICES': devices,
                   'PUBLISHER_RESULT': publisher}
            return subprocess.run(['bash', '-e', '-c', script], env=env, capture_output=True, text=True)

        skipped = check('skipped', 'skipped', '')
        self.assertNotEqual(skipped.returncode, 0)
        self.assertIn('::error::', skipped.stdout)
        self.assertEqual(check('success', 'success', 'rpi4').returncode, 0)
        self.assertEqual(check('success', 'skipped', '').returncode, 0)
        self.assertNotEqual(check('success', 'skipped', '', publisher='failure').returncode, 0)
        for detect, build, devices in [('failure', 'skipped', ''), ('success', 'failure', 'rpi4'),
                                       ('success', 'skipped', 'rpi4'), ('success', 'cancelled', 'rpi4')]:
            self.assertNotEqual(check(detect, build, devices).returncode, 0)

    def test_publishing_jobs_compile_nothing_themselves(self):
        for name, job, body in JOBS:
            if privileged(name, body):
                with self.subTest(workflow=name, job=job):
                    self.assertEqual(steps(body, 'actions/setup-go'), [])
                    self.assertNotIn('go build', yaml.safe_dump(body))

    def test_jobs_run_the_publisher_only_if_it_matches_the_built_hash(self):
        # Any job of the run, a self-hosted build among them, can replace the artifact.
        for name, job, body in JOBS:
            if any(str(step.get('with', {}).get('name', '')).startswith('publisher')
                   for step in steps(body, 'actions/download-artifact')):
                with self.subTest(workflow=name, job=job):
                    self.assertIn('publisher', needs(body))
                    install = next(step for step in body['steps'] if step.get('name') == 'Install the publisher')
                    self.assertEqual(install['env']['PUBLISHER_SHA256'], '${{ needs.publisher.outputs.sha256 }}')
                    self.assertIn('sha256sum --check --strict', install['run'])

    def test_reusable_workflow_receives_only_named_cloud_secrets(self):
        self.assertEqual(set(BUILD_JOBS['drivers']['secrets']),
                         {'GCP_WORKLOAD_IDENTITY_PROVIDER', 'GCP_SERVICE_ACCOUNT'})

    def test_pushes_and_manual_builds_keep_the_release_identity(self):
        for job in ['build', 'publish', 'drivers', 'promote']:
            expressions = identity_expressions('build.yml', BUILD_JOBS[job])
            self.assertEqual(len(expressions), 2)
            for event in ['push', 'workflow_dispatch']:
                for expression in expressions:
                    self.assertEqual(identity(expression, event), 'release')

    def test_only_commits_on_main_pass_the_main_gate(self):
        script = BUILD_JOBS['detect-changes']['steps'][1].get('run', 'false')
        with tempfile.TemporaryDirectory() as repo:
            def git(*arguments):
                command = ['git', '-C', repo, '-c', 'user.name=t', '-c', 'user.email=t@test.invalid',
                           '-c', 'commit.gpgsign=false', *arguments]
                return subprocess.run(command, check=True, capture_output=True, text=True).stdout.strip()

            def gate(run_commit):
                """Run the gate in a run started for `run_commit`."""
                git('checkout', '-q', '--detach', run_commit)
                env = {'PATH': os.environ['PATH'], 'GITHUB_SHA': run_commit}
                return subprocess.run(['bash', '-e', '-c', script], cwd=repo, env=env, capture_output=True, text=True)

            git('init', '-q')
            commits = []
            for message in ['released nightly', 'main', 'unreviewed']:
                git('commit', '-q', '--allow-empty', '-m', message)
                commits.append(git('rev-parse', 'HEAD'))
            nightly, reviewed, branch = commits
            # A branch merged with a merge commit: an ancestor of main that main never pointed at.
            git('checkout', '-q', '--detach', reviewed)
            git('commit', '-q', '--allow-empty', '-m', 'merged feature')
            merged = git('rev-parse', 'HEAD')
            git('checkout', '-q', '--detach', reviewed)
            git('merge', '-q', '--no-ff', '-m', 'merge', merged)
            main = git('rev-parse', 'HEAD')
            git('update-ref', 'refs/remotes/origin/main', main)

            # A push or dispatch on main, and the older nightly commit that promote.yml tags.
            for commit in [main, reviewed, nightly]:
                self.assertEqual(gate(commit).returncode, 0)
            # A dispatch from an unreviewed branch or tag, or from a branch that was merged.
            for commit in [branch, merged]:
                refused = gate(commit)
                self.assertNotEqual(refused.returncode, 0)
                self.assertIn('::error::', refused.stdout)
                self.assertIn('wendy os install --pr', refused.stdout)
            # Anyone who can push a tag can name it origin/main; it must not stand in for main.
            git('tag', 'origin/main', branch)
            self.assertNotEqual(gate(branch).returncode, 0)
            git('tag', '-d', 'origin/main')
            # Fail closed when main was not fetched.
            git('update-ref', '-d', 'refs/remotes/origin/main')
            self.assertNotEqual(gate(main).returncode, 0)


if __name__ == '__main__':
    unittest.main()
