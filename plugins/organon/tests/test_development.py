"""Tests use disposable Git repositories, never a vault or the real Git index."""
import contextlib
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

SPEC = importlib.util.spec_from_file_location('dev', Path(__file__).resolve().parents[1] / 'scripts/dev.py')
dev = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(dev)


class RepositoryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='organon-test-')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / 'repo'
        self.root.mkdir()
        self.original_root = dev.ROOT
        dev.ROOT = self.root
        self.addCleanup(setattr, dev, 'ROOT', self.original_root)
        self.git('init', '-q', '-b', 'main')
        self.git('config', 'user.email', 'test@example.invalid')
        self.git('config', 'user.name', 'Test')
        self.write('kepano-version.txt', 'kepano/obsidian-skills@' + 'a' * 40 + '\n')
        self.write('config/protected-references.json', json.dumps({'paths': ['protected.md'], 'exceptions': []}))
        self.write('protected.md', 'original')
        self.commit()
        self.git('switch', '-q', '-c', 'chore/test')

    def git(self, *args):
        return subprocess.check_output(['git', *args], cwd=self.root, text=True).strip()

    def write(self, name, content):
        p = self.root / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content)
        return p

    def commit(self):
        self.git('add', '.')
        self.git('-c', 'core.hooksPath=/dev/null', 'commit', '-qm', 'fixture')

    def test_protected_requires_pin_change(self):
        self.write('protected.md', 'changed')
        with self.assertRaisesRegex(ValueError, 'Protected reference'):
            dev.protected('HEAD')
        self.write('kepano-version.txt', 'kepano/obsidian-skills@' + 'b' * 40)
        dev.protected('HEAD')

    def test_protected_works_when_the_plugin_is_a_subdirectory_of_the_repository(self):
        plugin = self.root / 'plugins/organon'
        for name, content in (('kepano-version.txt', 'kepano/obsidian-skills@' + 'a' * 40 + '\n'),
                              ('config/protected-references.json', json.dumps({'paths': ['protected.md'], 'exceptions': []})),
                              ('protected.md', 'original')):
            self.write(f'plugins/organon/{name}', content)
        self.commit()
        dev.ROOT = plugin
        self.write('plugins/organon/protected.md', 'changed')
        with self.assertRaisesRegex(ValueError, 'Protected reference'):
            dev.protected('HEAD')
        self.write('plugins/organon/kepano-version.txt', 'kepano/obsidian-skills@' + 'b' * 40)
        dev.protected('HEAD')
    def test_inventory_removal_does_not_bypass_protection(self):
        self.write('config/protected-references.json', json.dumps({'paths': [], 'exceptions': []}))
        self.write('protected.md', 'changed')
        with self.assertRaises(ValueError):
            dev.protected('HEAD')

    def test_exception_matches_exact_bytes(self):
        self.write('protected.md', 'approved')
        self.write('config/protected-references.json', json.dumps({'paths': ['protected.md'], 'exceptions': [{'path': 'protected.md', 'sha256': hashlib.sha256(b'approved').hexdigest(), 'reason': 'Maintainer approved adaptation'}]}))
        dev.protected('HEAD')
        self.write('protected.md', 'different')
        with self.assertRaises(ValueError):
            dev.protected('HEAD')

    def test_resync_token_never_allows_commit(self):
        self.write('.organon-resync-token', 'protected.md')
        with self.assertRaisesRegex(ValueError, 'resync-token'):
            dev.protected('HEAD')

    def test_malformed_pin_fails(self):
        self.write('kepano-version.txt', 'kepano/obsidian-skills@garbage')
        with self.assertRaisesRegex(ValueError, 'Malformed'):
            dev.protected('HEAD')

    def test_unmanaged_hook_preserved(self):
        hook = self.write('.git/hooks/pre-commit', '#!/bin/sh\necho custom\n')
        with self.assertRaisesRegex(ValueError, 'unmanaged'):
            dev.install_hooks()
        self.assertIn('custom', hook.read_text())

    def test_worktree_hook_resolves_shared_location_and_current_root(self):
        other = Path(self.temp.name) / 'linked worktree'
        self.git('worktree', 'add', '-q', '-b', 'chore/linked', str(other))
        # Fixture command records which worktree the launcher selected.
        for root in (self.root, other):
            script = root / 'scripts/dev'
            script.parent.mkdir(exist_ok=True)
            script.write_text('#!/bin/sh\nprintf "%s" "$PWD"\n')
            script.chmod(0o755)
        dev.ROOT = other
        dev.install_hooks()
        hook = self.root / '.git/hooks/pre-commit'
        result = subprocess.check_output([str(hook)], cwd=other, text=True)
        self.assertEqual(Path(result).resolve(), other.resolve())
        self.assertIn(dev.MARKER, hook.read_text())

    def test_custom_hook_path(self):
        self.git('config', 'core.hooksPath', '.custom-hooks')
        dev.install_hooks()
        self.assertTrue((self.root / '.custom-hooks/pre-commit').exists())

    def test_staged_snapshot_ignores_working_tree_fix(self):
        # The staged checker deliberately fails on the staged fixture. The working
        # tree replacement succeeds: testing it instead would mask the failure.
        script = self.write('scripts/dev', '#!/bin/sh\nexit 17\n')
        script.chmod(0o755)
        self.git('add', 'scripts/dev')
        self.write('scripts/dev', '#!/bin/sh\nexit 0\n')
        with self.assertRaises(subprocess.CalledProcessError) as caught:
            dev.check_staged()
        self.assertEqual(caught.exception.returncode, 17)
        self.assertEqual(script.read_text(), '#!/bin/sh\nexit 0\n')
        self.assertIn('exit 17', self.git('show', ':scripts/dev'))

    def test_staged_main_refused(self):
        self.git('switch', '-q', 'main')
        with self.assertRaisesRegex(ValueError, 'main'):
            dev.check_staged()

    def test_links_parse_reference_links_skip_code(self):
        self.write('notes.md', '[ok][ref]\n\n[ref]: protected.md\n\n`[fake](missing.md)`\n\n```md\n[example](absent.md)\n```\n')
        dev.links()
        self.write('notes.md', '[bad][ref]\n\n[ref]: missing.md\n')
        with self.assertRaisesRegex(ValueError, 'missing link'):
            dev.links()

    def test_edit_adapter_normalizes_paths_and_token(self):
        with patch('sys.stdin', io.StringIO(json.dumps({'tool_input': {'file_path': './sub/../protected.md'}}))):
            with self.assertRaisesRegex(ValueError, 'Protected reference'):
                dev.hook('edit')
        self.write('.organon-resync-token', '# scoped\nprotected.md\n')
        with patch('sys.stdin', io.StringIO(json.dumps({'tool_input': {'file_path': str(self.root / 'protected.md')}}))):
            dev.hook('edit')

    def patch_payload(self, text, cwd=None):
        return {'tool_name': 'apply_patch', 'tool_input': {'command': text}, 'cwd': str(cwd or self.root)}

    def test_native_patch_multiple_paths_and_move_destination(self):
        payload = self.patch_payload('*** Begin Patch\n*** Update File: ordinary.md\n*** Move to: protected.md\n@@\n-a\n+b\n*** End Patch')
        with patch('sys.stdin', io.StringIO(json.dumps(payload))):
            with self.assertRaisesRegex(ValueError, 'Protected reference'):
                dev.hook('edit')
        self.assertEqual(len(dev.hook_paths(payload)), 2)

    def test_native_patch_subdirectory_absolute_and_delete(self):
        (self.root / 'sub').mkdir()
        for name in ('../protected.md', str(self.root / 'protected.md')):
            payload = self.patch_payload('*** Begin Patch\n*** Delete File: ' + name + '\n*** End Patch', self.root / 'sub')
            with patch('sys.stdin', io.StringIO(json.dumps(payload))):
                with self.assertRaisesRegex(ValueError, 'Protected reference'):
                    dev.hook('edit')

    def test_native_patch_scoped_token_does_not_allow_other_path(self):
        self.write('.organon-resync-token', 'ordinary.md\n')
        payload = self.patch_payload('*** Begin Patch\n*** Add File: protected.md\n+x\n*** End Patch')
        with patch('sys.stdin', io.StringIO(json.dumps(payload))):
            with self.assertRaisesRegex(ValueError, 'Protected reference'):
                dev.hook('edit')
        self.write('.organon-resync-token', 'protected.md\n')
        with patch('sys.stdin', io.StringIO(json.dumps(payload))):
            dev.hook('edit')

    def test_malformed_unsupported_and_outside_paths_fail(self):
        for payload in ([], {'tool_input': []}, {'tool_name': 'Bash', 'tool_input': {'command': 'echo x'}},
                        self.patch_payload('bad'), self.patch_payload('*** Begin Patch\n*** Add File: /tmp/outside\n+x\n*** End Patch')):
            with self.subTest(payload=payload), self.assertRaises(ValueError):
                dev.hook_paths(payload)

    def test_stop_does_not_recurse(self):
        with patch('sys.stdin', io.StringIO('{"stop_hook_active":true}')), patch.object(dev, 'source_files') as files:
            dev.hook('stop')
            files.assert_not_called()

    def test_stop_failure_without_output_is_not_reported_passed(self):
        output = io.StringIO()
        with patch('sys.stdin', io.StringIO('{}')), patch.object(dev, 'shell_files', return_value=['fixture.sh']), patch.object(dev.subprocess, 'run', return_value=subprocess.CompletedProcess([], 1, '')), contextlib.redirect_stdout(output):
            dev.hook('stop')
        self.assertIn('failed without diagnostic output', json.loads(output.getvalue())['systemMessage'])

    def test_version_outputs(self):
        for output, expected in [('git version 2.54.0 (Apple Git)', (2,54,0)), ('shfmt v3.6.0', (3,6,0)),
                                 ('ShellCheck - shell analysis\nversion: 0.9.0', (0,9,0)), ('jq-1.6', (1,6,0)),
                                 ('Copyright 1990-2008\nThis is Zip 3.0 (July)', (3,0,0))]:
            self.assertEqual(dev.parse_version(output), expected)
        with self.assertRaises(ValueError):
            dev.parse_version('unrecognized')

    def test_doctor_required_tools_missing_old_and_supported(self):
        self.write('config/toolchain.json', json.dumps({'shfmt': {'minimum': '3.6.0', 'flag': '--version'}}))
        for found, version, success in [(None, '3.6.0', False), ('/tool/shfmt', '3.5.0', False), ('/tool/shfmt', 'v3.6.0', True)]:
            with patch.object(dev.shutil, 'which', return_value=found), patch.object(dev.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0, version)), patch.object(dev, 'run', return_value='3.12.0'), patch.object(dev, 'git', return_value=str(self.root / '.git/hooks/pre-commit')):
                if success:
                    dev.doctor()
                else:
                    with self.assertRaises(ValueError):
                        dev.doctor()

    def test_session_launcher_resolves_root_from_subdirectory(self):
        import shutil
        launcher = self.root / 'scripts/dev'
        launcher.parent.mkdir(exist_ok=True)
        shutil.copy2(self.original_root / 'scripts/dev', launcher)
        fake_bin = self.root / 'fake-bin'
        fake_bin.mkdir()
        client = fake_bin / 'codex'
        client.write_text('#!/bin/sh\nprintf "%s\\n" "$PWD" "$@"\n')
        client.chmod(0o755)
        env = dict(os.environ, PATH=str(fake_bin) + os.pathsep + os.environ['PATH'])
        result = subprocess.check_output([str(launcher), 'session', 'codex', '--example', 'argument with spaces'], cwd=launcher.parent, env=env, text=True)
        lines = result.splitlines()
        self.assertEqual(Path(lines[0]).resolve(), self.root.resolve())
        self.assertEqual(lines[1:], ['--example', 'argument with spaces'])

    def _run_launcher_with_fake_uv(self, uv_body, command='specs', unset=(), **env_overrides):
        """Run the copied launcher with a fake `uv`; return (status, stdout, stderr)."""
        import shutil
        launcher = self.root / 'scripts/dev'
        launcher.parent.mkdir(exist_ok=True)
        shutil.copy2(self.original_root / 'scripts/dev', launcher)
        fake_bin = self.root / 'fake-bin'
        fake_bin.mkdir(exist_ok=True)
        uv = fake_bin / 'uv'
        # `uv cache dir` reports the path uv would use; everything else runs the test body.
        uv.write_text('#!/bin/sh\n[ "$1" = cache ] && { echo "${FAKE_UV_CACHE:-$HOME/.cache/uv}"; exit 0; }\n' + uv_body)
        uv.chmod(0o755)
        env = {k: v for k, v in os.environ.items() if not k.startswith('UV_')}
        env.update(PATH=str(fake_bin) + os.pathsep + os.environ['PATH'], **env_overrides)
        env.setdefault('ORGANON_DEV_ENV_DIR', str(self.root / 'no-prepared-env'))
        for name in unset:
            env.pop(name, None)
        result = subprocess.run([str(launcher), command], cwd=self.root, env=env, text=True,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        return result.returncode, result.stdout, result.stderr

    def test_launcher_uses_tmpdir_uv_dirs_when_default_cache_unwritable(self):
        # HOME is a regular file, so creating HOME/.cache/uv fails with ENOTDIR even
        # for root, where a mode 0500 directory would still be writable.
        blocker = self.root / 'home-is-a-file'
        blocker.write_text('')
        tmp = self.root / 'tmp'
        tmp.mkdir()
        status, out, err = self._run_launcher_with_fake_uv(
            'echo "cache=$UV_CACHE_DIR"; echo "tools=$UV_TOOL_DIR"\n',
            HOME=str(blocker), TMPDIR=str(tmp), XDG_CACHE_HOME='')
        self.assertEqual(status, 0, err)
        self.assertIn(f'cache={tmp}/organon-uv-{os.getuid()}/cache', out)
        self.assertIn(f'tools={tmp}/organon-uv-{os.getuid()}/tools', out)
        self.assertIn('using', err)

    def test_launcher_fails_clearly_when_tmpdir_fallback_is_unusable(self):
        blocker = self.root / 'home-is-a-file'
        blocker.write_text('')
        tmp = self.root / 'tmp'
        tmp.mkdir()
        (tmp / f'organon-uv-{os.getuid()}').write_text('')  # a file where the fallback directory must go
        status, _, err = self._run_launcher_with_fake_uv(
            'echo "uv must not run"\n', HOME=str(blocker), TMPDIR=str(tmp), XDG_CACHE_HOME='')
        self.assertEqual(status, 1)
        self.assertIn('set UV_CACHE_DIR to a writable directory', err)

    def test_launcher_asks_uv_for_the_cache_path_when_home_is_unset(self):
        blocker = self.root / 'passwd-home-is-a-file'
        blocker.write_text('')
        tmp = self.root / 'tmp'
        tmp.mkdir()
        # With HOME unset the launcher must trust `uv cache dir`, not a guessed path.
        status, out, err = self._run_launcher_with_fake_uv(
            'echo "cache=$UV_CACHE_DIR"\n', unset=('HOME', 'XDG_CACHE_HOME'),
            FAKE_UV_CACHE=str(blocker / '.cache/uv'), TMPDIR=str(tmp))
        self.assertEqual(status, 0, err)
        self.assertIn(f'cache={tmp}/organon-uv-{os.getuid()}/cache', out)

    def test_launcher_refuses_a_shared_fallback_directory(self):
        blocker = self.root / 'home-is-a-file'
        blocker.write_text('')
        tmp = self.root / 'tmp'
        tmp.mkdir()
        shared = tmp / f'organon-uv-{os.getuid()}'
        shared.mkdir()
        shared.chmod(0o777)  # writable by others: not private
        status, _, err = self._run_launcher_with_fake_uv(
            'echo "uv must not run"\n', HOME=str(blocker), TMPDIR=str(tmp), XDG_CACHE_HOME='')
        self.assertEqual(status, 1)
        self.assertIn('private writable directory owned by you', err)

    def test_launcher_doctor_applies_uv_fallback(self):
        blocker = self.root / 'home-is-a-file'
        blocker.write_text('')
        tmp = self.root / 'tmp'
        tmp.mkdir()
        # Stand in for dev.py: print the cache variable the doctor subprocess would see.
        (self.root / 'scripts').mkdir(exist_ok=True)
        (self.root / 'scripts/dev.py').write_text('import os; print("cache=" + os.environ.get("UV_CACHE_DIR", ""))\n')
        status, out, err = self._run_launcher_with_fake_uv(
            'exit 1\n', command='doctor', HOME=str(blocker), TMPDIR=str(tmp), XDG_CACHE_HOME='')
        self.assertEqual(status, 0, err)
        self.assertIn(f'cache={tmp}/organon-uv-{os.getuid()}/cache', out)

    def test_launcher_explicit_cache_works_without_home(self):
        status, out, err = self._run_launcher_with_fake_uv(
            'echo "cache=$UV_CACHE_DIR"\n', UV_CACHE_DIR=str(self.root / 'c'), unset=('HOME',))
        self.assertEqual(status, 0, err)
        self.assertIn('cache=', out)

    def test_launcher_keeps_explicit_uv_cache_dir(self):
        explicit = self.root / 'explicit-cache'
        status, out, _ = self._run_launcher_with_fake_uv('echo "cache=$UV_CACHE_DIR"\n', UV_CACHE_DIR=str(explicit))
        self.assertEqual(status, 0)
        self.assertIn(f'cache={explicit}', out)

    def test_launcher_reports_network_failure_as_blocked_not_skipped(self):
        status, _, err = self._run_launcher_with_fake_uv(
            'echo "error: Failed to download x" >&2; echo "cause: tunnel error: unsuccessful" >&2; exit 2\n',
            UV_CACHE_DIR=str(self.root / 'cache'))
        self.assertEqual(status, 2)
        self.assertIn('BLOCKED, not skipped', err)
        self.assertIn('tunnel error', err)

    def test_launcher_does_not_add_blocked_message_to_ordinary_failure(self):
        status, _, err = self._run_launcher_with_fake_uv('echo "validation failed" >&2; exit 1\n',
                                                         UV_CACHE_DIR=str(self.root / 'cache'))
        self.assertEqual(status, 1)
        self.assertNotIn('BLOCKED', err)

    def _lock_digest(self):
        """Digest the launcher computes: first 16 hex digits of sha256(uv.lock + pyproject.toml)."""
        data = (self.root / 'uv.lock').read_bytes() + (self.root / 'pyproject.toml').read_bytes()
        return hashlib.sha256(data).hexdigest()[:16]
    def _prepared_fixture(self, stamp=None, python_body='echo "prepared-python $*"\n'):
        """Write a lock, then a prepared environment for it; stamp=None means the matching stamp."""
        self.write('uv.lock', 'lock\n')
        self.write('pyproject.toml', 'project\n')
        base = self.root / 'prepared'
        env_dir = base / self._lock_digest()
        python = env_dir / 'venv/bin/python'
        python.parent.mkdir(parents=True)
        python.write_text('#!/bin/sh\n' + python_body)
        python.chmod(0o755)
        if stamp != '':
            (env_dir / 'stamp').write_text((self._lock_digest() if stamp is None else stamp) + '\n')
        return base, env_dir
    def test_launcher_runs_gate_in_prepared_environment_without_uv(self):
        base, env_dir = self._prepared_fixture(
            python_body='echo "python=$0 args=$*"; echo "tik=$TIKTOKEN_CACHE_DIR"; echo "venv=$VIRTUAL_ENV"; echo "path=$PATH"\n')
        status, out, err = self._run_launcher_with_fake_uv(
            'echo "uv must not run"; exit 9\n', ORGANON_DEV_ENV_DIR=str(base))
        self.assertEqual(status, 0, err)
        self.assertIn(f'python={env_dir}/venv/bin/python args={self.root}/scripts/dev.py specs', out)
        self.assertIn(f'tik={env_dir}/tiktoken', out)
        self.assertIn(f'venv={env_dir}/venv', out)
        self.assertIn(f'path={env_dir}/venv/bin:', out)
    def test_launcher_ignores_prepared_environment_for_a_changed_lock(self):
        base, _ = self._prepared_fixture()
        self.write('uv.lock', 'a newer lock\n')
        status, out, _ = self._run_launcher_with_fake_uv('echo "uv ran"\n', ORGANON_DEV_ENV_DIR=str(base),
                                                         UV_CACHE_DIR=str(self.root / 'cache'))
        self.assertEqual(status, 0)
        self.assertIn('uv ran', out)
    def _assert_prepared_environment_ignored(self, stamp):
        base, _ = self._prepared_fixture(stamp=stamp)
        status, out, _ = self._run_launcher_with_fake_uv('echo "uv ran"\n', ORGANON_DEV_ENV_DIR=str(base),
                                                         UV_CACHE_DIR=str(self.root / 'cache'))
        self.assertEqual(status, 0)
        self.assertIn('uv ran', out)
        self.assertNotIn('prepared-python', out)
    def test_launcher_ignores_a_prepared_environment_with_no_stamp(self):
        self._assert_prepared_environment_ignored('')  # an interrupted `prepare` writes no stamp
    def test_launcher_ignores_a_prepared_environment_with_a_foreign_stamp(self):
        self._assert_prepared_environment_ignored('someone-elses-digest')
    def test_launcher_doctor_exports_the_prepared_interpreter(self):
        base, env_dir = self._prepared_fixture()
        (self.root / 'scripts').mkdir(exist_ok=True)
        (self.root / 'scripts/dev.py').write_text('import os; print("prepared=" + os.environ.get("ORGANON_PREPARED_PYTHON", ""))\n')
        status, out, err = self._run_launcher_with_fake_uv(
            'exit 1\n', command='doctor', ORGANON_DEV_ENV_DIR=str(base), UV_CACHE_DIR=str(self.root / 'cache'))
        self.assertEqual(status, 0, err)
        self.assertIn(f'prepared={env_dir}/venv/bin/python', out)
    def test_launcher_doctor_with_a_prepared_environment_ignores_an_unusable_uv_cache(self):
        base, env_dir = self._prepared_fixture()
        blocker = self.root / 'home-is-a-file'
        blocker.write_text('')
        tmp = self.root / 'tmp'
        tmp.mkdir()
        (tmp / f'organon-uv-{os.getuid()}').write_text('')  # the uv cache fallback cannot be created
        (self.root / 'scripts').mkdir(exist_ok=True)
        (self.root / 'scripts/dev.py').write_text('import os; print("prepared=" + os.environ.get("ORGANON_PREPARED_PYTHON", ""))\n')
        status, out, err = self._run_launcher_with_fake_uv(
            'exit 1\n', command='doctor', ORGANON_DEV_ENV_DIR=str(base), HOME=str(blocker), TMPDIR=str(tmp), XDG_CACHE_HOME='')
        self.assertEqual(status, 0, err)
        self.assertIn(f'prepared={env_dir}/venv/bin/python', out)
    def test_blocked_message_names_the_prepare_command(self):
        status, _, err = self._run_launcher_with_fake_uv(
            'echo "error: Failed to download x" >&2; exit 2\n', UV_CACHE_DIR=str(self.root / 'cache'))
        self.assertEqual(status, 2)
        # Printed literally: it must not be executed (a backtick in the message once ran it).
        self.assertIn("Run 'scripts/dev prepare' once in a terminal", err)
        self.assertNotIn('uv.lock and pyproject.toml are unreadable', err)
    def test_prepare_builds_environment_then_stamps_it_last(self):
        self.write('uv.lock', 'lock\n')
        self.write('pyproject.toml', 'project\n')
        base = self.root / 'prepared'
        record = self.root / 'uv-args'
        # The fake `uv sync` creates the venv; the fake python (tokenizer fetch) must see the stamp absent.
        status, out, err = self._run_launcher_with_fake_uv(
            f'echo "$@" > {record}; mkdir -p "$UV_PROJECT_ENVIRONMENT/bin"\n'
            'printf \'#!/bin/sh\\ntest ! -e "$TIKTOKEN_CACHE_DIR/../stamp" || exit 7\\nexit 0\\n\' > "$UV_PROJECT_ENVIRONMENT/bin/python"\n'
            'chmod +x "$UV_PROJECT_ENVIRONMENT/bin/python"\n',
            command='prepare', ORGANON_DEV_ENV_DIR=str(base), UV_CACHE_DIR=str(self.root / 'cache'))
        self.assertEqual(status, 0, err)
        env_dir = base / self._lock_digest()
        self.assertEqual((env_dir / 'stamp').read_text().strip(), self._lock_digest())
        self.assertIn('sync --locked', record.read_text())
        self.assertIn('environment ready', out)
    def _prepare_with_fake_uv(self, base, **env):
        return self._run_launcher_with_fake_uv(
            'mkdir -p "$UV_PROJECT_ENVIRONMENT/bin"; printf "#!/bin/sh\\nexit 0\\n" > "$UV_PROJECT_ENVIRONMENT/bin/python"\n'
            'chmod +x "$UV_PROJECT_ENVIRONMENT/bin/python"\n',
            command='prepare', ORGANON_DEV_ENV_DIR=str(base), UV_CACHE_DIR=str(self.root / 'cache'), **env)
    def _dead_pid(self):
        process = subprocess.Popen(['true'])
        process.wait()
        return process.pid
    def test_prepare_refuses_while_another_prepare_holds_the_lock(self):
        base, env_dir = self._prepared_fixture()
        lock = env_dir / '.prepare-lock'
        holder = subprocess.Popen(['sleep', '30'])
        self.addCleanup(holder.kill)
        lock.symlink_to(str(holder.pid))
        status, _, err = self._run_launcher_with_fake_uv(
            'echo "uv must not run"; exit 9\n', command='prepare', ORGANON_DEV_ENV_DIR=str(base),
            UV_CACHE_DIR=str(self.root / 'cache'))
        self.assertEqual(status, 1)
        self.assertIn('another prepare', err)
        self.assertEqual(os.readlink(lock), str(holder.pid))  # the running prepare's lock is not ours to remove
    def test_prepare_takes_over_a_stale_lock_and_releases_its_own(self):
        base, env_dir = self._prepared_fixture(stamp='')
        lock = env_dir / '.prepare-lock'
        lock.symlink_to(str(self._dead_pid()))
        status, out, err = self._prepare_with_fake_uv(base)
        self.assertEqual(status, 0, err)
        self.assertIn('environment ready', out)
        self.assertFalse(os.path.lexists(lock))
        self.assertFalse(os.path.lexists(env_dir / '.prepare-lock.takeover'))
    def test_prepare_does_not_take_over_a_lock_while_another_recovery_runs(self):
        base, env_dir = self._prepared_fixture(stamp='')
        holder = subprocess.Popen(['sleep', '30'])
        self.addCleanup(holder.kill)
        (env_dir / '.prepare-lock').symlink_to(str(self._dead_pid()))
        (env_dir / '.prepare-lock.takeover').symlink_to(str(holder.pid))
        status, _, err = self._run_launcher_with_fake_uv(
            'echo "uv must not run"; exit 9\n', command='prepare', ORGANON_DEV_ENV_DIR=str(base),
            UV_CACHE_DIR=str(self.root / 'cache'))
        self.assertEqual(status, 1)
        self.assertIn('recovering a stale lock', err)
        self.assertEqual(os.readlink(env_dir / '.prepare-lock.takeover'), str(holder.pid))
    def test_prepare_clears_a_dead_recoverys_takeover_lock_and_asks_for_a_rerun(self):
        base, env_dir = self._prepared_fixture(stamp='')
        (env_dir / '.prepare-lock').symlink_to(str(self._dead_pid()))
        (env_dir / '.prepare-lock.takeover').symlink_to(str(self._dead_pid()))
        status, _, err = self._prepare_with_fake_uv(base)
        self.assertEqual(status, 1)
        self.assertIn('re-run', err)
        self.assertFalse(os.path.lexists(env_dir / '.prepare-lock.takeover'))
        status, out, err = self._prepare_with_fake_uv(base)  # the second run recovers the stale lock
        self.assertEqual(status, 0, err)
    def test_doctor_does_not_require_uv_when_an_environment_is_prepared(self):
        self.write('config/toolchain.json', json.dumps({'uv': {'minimum': '0.13.7', 'flag': '--version'}}))
        with patch.object(dev.shutil, 'which', return_value=None), patch.object(dev, 'run', return_value='3.13.18'), \
                patch.dict(os.environ, {'ORGANON_PREPARED_PYTHON': '/prepared/python'}):
            dev.doctor()
        with patch.object(dev.shutil, 'which', return_value=None), patch.object(dev, 'run', return_value='3.13.18'), \
                patch.dict(os.environ, {}, clear=False):
            os.environ.pop('ORGANON_PREPARED_PYTHON', None)
            with self.assertRaises(ValueError):
                dev.doctor()
    def test_prepare_failure_leaves_no_stamp_and_reports_blocked(self):
        base, env_dir = self._prepared_fixture()
        status, _, err = self._run_launcher_with_fake_uv(
            'echo "error: Failed to download x" >&2; exit 2\n',
            command='prepare', ORGANON_DEV_ENV_DIR=str(base), UV_CACHE_DIR=str(self.root / 'cache'))
        self.assertEqual(status, 1)
        self.assertIn('BLOCKED, not prepared', err)
        self.assertFalse((env_dir / 'stamp').exists())
    def test_prepare_fails_clearly_when_the_directory_is_not_writable(self):
        self.write('uv.lock', 'lock\n')
        self.write('pyproject.toml', 'project\n')
        blocker = self.root / 'a-file'
        blocker.write_text('')
        status, _, err = self._run_launcher_with_fake_uv(
            'echo "uv must not run"; exit 9\n', command='prepare', ORGANON_DEV_ENV_DIR=str(blocker),
            UV_CACHE_DIR=str(self.root / 'cache'))
        self.assertEqual(status, 1)
        self.assertIn('cannot write', err)
    def test_package_rejects_development_config(self):
        self.write('.codex/hooks.json', '{}')
        self.write('config/package-files.json', json.dumps(['.codex']))
        with self.assertRaisesRegex(ValueError, 'Development config'):
            dev.package_check()

    def test_package_excludes_ignored_files(self):
        self.write('.gitignore', '*.bak\n')
        self.write('skills/example/SKILL.md', 'runtime')
        self.write('skills/example/private.bak', 'local-only')
        self.write('config/package-files.json', json.dumps(['skills']))
        self.assertEqual([p.name for p in dev.package_paths()], ['SKILL.md'])

    def test_package_rejects_external_symlink(self):
        outside = Path(self.temp.name) / 'outside'
        outside.write_text('private')
        (self.root / 'leak').symlink_to(outside)
        self.write('config/package-files.json', json.dumps(['leak']))
        with self.assertRaisesRegex(ValueError, 'External symlink'):
            dev.package_check()


if __name__ == '__main__':
    unittest.main()
