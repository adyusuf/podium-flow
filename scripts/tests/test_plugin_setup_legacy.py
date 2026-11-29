"""scripts/plugin-setup.py — an install under the plugin's old name, adyusuf (from adyusuf/claude-code-standards), moves to
podium in its own repository (02/11/2026, rule #4). The new one is linked and installed first, in the old install's
branch and scope; then the old plugin is removed, its data kept; a disabled one stays disabled; the desktop app's
CLAUDE_CODE_PLUGIN_DIRS follows; the old marketplace link stays for sessions still running.
"""
import json
import os
import sys
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from plugin_setup_helpers import CONFIG, Case, Fake, NEW, OLD, setup  # noqa: E402

OLD_DIR = '/home/u/.claude/plugins/marketplaces/adyusuf-marketplace'


class LegacyFake(Fake):
    """The old plugin and its marketplace link are there; uninstalling or unlinking takes them away."""

    def __init__(self, home, ref='prod', scope='user', **given):
        self.legacy_market = {'name': setup.LEGACY_MARKETPLACE, 'source': 'github', 'repo': setup.REPO, 'ref': ref}
        self.legacy_installed, self.legacy_scope = True, scope
        super().__init__(home, **given)

    def write(self, sha, scope='user'):
        self.current = sha
        super().write(sha, scope)
        if getattr(self, 'legacy_installed', False):
            with open(self.record, encoding='utf-8') as handle:
                data = json.load(handle)
            data['plugins'][setup.LEGACY_ID] = [{'scope': self.legacy_scope, 'version': OLD[:12], 'gitCommitSha': OLD,
                                                 'installPath': '/old'}]
            with open(self.record, 'w', encoding='utf-8') as handle:
                json.dump(data, handle)

    def __call__(self, command):
        key = ' '.join(command[:4])
        if command[:4] == ['claude', 'plugin', 'uninstall', setup.LEGACY_ID] and not any(key.startswith(f) for f in self.fail):
            self.commands.append(command)
            self.legacy_installed = False
            self.write(self.current)           # the new plugin stays as it is
            return 0, 'ok uninstall'
        return super().__call__(command)

    def marketplace(self, action):
        if action == 'list':
            listed = ([self.market] if self.market else []) + ([self.legacy_market] if self.legacy_market else [])
            return 0, json.dumps(listed)
        if action == 'remove':
            self.legacy_market = None
        return super().marketplace(action)


class Legacy(Case):
    def settings(self, data):
        path = os.path.join(self.home, '.claude', 'settings.json')
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w', encoding='utf-8') as handle:
            json.dump(data, handle)
        return path

    def claude(self, fake):
        return [c[2:] for c in fake.commands if c[0] == 'claude']

    def test_the_new_one_comes_first_in_the_old_scope_and_branch_then_the_old_plugin_goes_and_its_link_stays(self):
        fake = LegacyFake(self.home, ref='test', scope='project')
        code, out, _ = self.go(fake)
        self.assertEqual(code, 0)
        self.assertEqual('adyusuf/podium-flow', setup.REPO)
        self.assertEqual(self.claude(fake)[1:], [
            ['marketplace', 'add', f'{setup.REPO}#test'],
            ['install', setup.PLUGIN_ID, '--scope', 'project'],
            ['uninstall', setup.LEGACY_ID, '--keep-data', '--scope', 'project']])
        self.assertIsNotNone(fake.legacy_market)
        self.assertIn(f'found the plugin under its old name ({setup.LEGACY_ID})', out)
        self.assertIn(f'claude plugin marketplace remove {setup.LEGACY_MARKETPLACE}', out)
        self.assertIn('✓ podium@podium-marketplace', out)

    def test_an_old_link_without_a_branch_links_the_default_branch_github_was_asked_about(self):
        fake = LegacyFake(self.home)
        del fake.legacy_market['ref']
        self.assertEqual(0, self.go(fake)[0])
        self.assertIn(['git', 'ls-remote', setup.GIT_URL, 'HEAD'], fake.commands)
        self.assertIn(['marketplace', 'add', setup.REPO], self.claude(fake))

    def test_it_asks_first_and_a_no_changes_nothing(self):
        fake = LegacyFake(self.home)
        code, out, _ = self.go(fake, answer='n')
        self.assertEqual((0, ['marketplace']), (code, [c[0] for c in self.claude(fake)]))
        self.assertIn('left as it is', out)
        self.assertEqual(2, self.go(LegacyFake(self.home), tty=False)[0])        # no terminal and no --yes

    def test_check_only_says_the_move_is_due(self):
        fake = LegacyFake(self.home)
        code, out, _ = self.go(fake, '--check')
        self.assertEqual(code, 1)
        self.assertIn('moving from the old name is due', out)
        self.assertEqual([['marketplace', 'list', '--json']], self.claude(fake))

    def test_github_not_answering_changes_nothing(self):
        fake = LegacyFake(self.home, fail=('git',))
        code, out, _ = self.go(fake)
        self.assertEqual(2, code)
        self.assertEqual([['marketplace', 'list', '--json']], self.claude(fake))
        self.assertTrue(fake.legacy_installed)

    def test_a_failing_new_link_leaves_the_old_install_and_a_failing_removal_says_both_are_there(self):
        fake = LegacyFake(self.home, fail=('claude plugin marketplace add',))
        code, out, _ = self.go(fake)
        self.assertEqual(2, code)
        self.assertTrue(fake.legacy_installed)
        self.assertIn('the old one is left as it was', out)
        self.assertIn(f'claude plugin marketplace add {setup.REPO}#prod && claude plugin install {setup.PLUGIN_ID}', out)
        fake = LegacyFake(self.home, fail=('claude plugin uninstall',))
        code, out, _ = self.go(fake)
        self.assertEqual(0, code)
        self.assertIn(f'both are installed now; remove the old one with: claude plugin uninstall {setup.LEGACY_ID}', out)

    def test_a_rerun_after_a_failed_legacy_removal_retries_it_and_the_old_link_alone_does_not_retrigger(self):
        fake = LegacyFake(self.home, fail=('claude plugin uninstall',))
        self.assertEqual(0, self.go(fake)[0])
        self.assertTrue(fake.legacy_installed)
        fake.fail, fake.commands = set(), []
        code, out, _ = self.go(fake)
        self.assertEqual(0, code)
        self.assertEqual(self.claude(fake)[1:], [['uninstall', setup.LEGACY_ID, '--keep-data', '--scope', 'user']])
        self.assertFalse(fake.legacy_installed)
        fake.commands = []
        code, out, _ = self.go(fake)                          # only the old link is left now: an ordinary run
        self.assertEqual((0, False), (code, 'old name' in out))
        self.assertIsNotNone(fake.legacy_market)
        self.assertEqual(fake.verbs(), ['claude plugin marketplace', 'git'])

    def test_a_disabled_old_install_stays_disabled_and_the_desktop_folder_follows(self):
        path = self.settings({'enabledPlugins': {setup.LEGACY_ID: False}, 'env': {'CLAUDE_CODE_PLUGIN_DIRS': OLD_DIR}})
        fake = LegacyFake(self.home)
        fake.enable = lambda: None            # the fake's install would rewrite settings.json; keep the test's own
        code, out, _ = self.go(fake)
        self.assertEqual(code, 0)
        self.assertIn(['disable', setup.PLUGIN_ID], self.claude(fake))
        with open(path, encoding='utf-8') as handle:
            self.assertEqual(OLD_DIR.replace('adyusuf-marketplace', 'podium-marketplace'),
                             json.load(handle)['env']['CLAUDE_CODE_PLUGIN_DIRS'])
        backup = os.path.join(self.home, '.claude-standards', 'backups')
        self.assertTrue(any('settings.json' in files for _, _, files in os.walk(backup)))

    def test_the_legacy_move_leaves_podium_json_byte_identical(self):
        config = '{ "mode":"C",\t"note": "Şişman — İstanbul" }'.encode('utf-8')      # odd spacing, no newline at the end
        path = os.path.join(self.home, '.claude', 'podium.json')
        self.settings({'enabledPlugins': {setup.LEGACY_ID: False}, 'env': {'CLAUDE_CODE_PLUGIN_DIRS': OLD_DIR}})
        with open(path, 'wb') as handle:
            handle.write(config)
        fake = LegacyFake(self.home)
        fake.enable = lambda: None
        self.assertEqual(0, self.go(fake)[0])
        self.assertIn(['disable', setup.PLUGIN_ID], self.claude(fake))   # the move did its whole work
        with open(path, 'rb') as handle:
            self.assertEqual(config, handle.read())

    def test_the_legacy_move_backs_up_podium_json_before_it_changes_anything(self):
        os.makedirs(os.path.join(self.home, '.claude'), exist_ok=True)
        with open(os.path.join(self.home, '.claude', 'podium.json'), 'wb') as handle:
            handle.write(CONFIG)
        fake = LegacyFake(self.home, fail=('claude plugin marketplace add',))     # the very first change fails
        code, out, _ = self.go(fake)
        self.assertEqual(2, code)
        backups = os.path.join(self.home, '.claude-standards', 'backups')
        copies = [os.path.join(root, 'podium.json') for root, _, files in os.walk(backups) if 'podium.json' in files]
        self.assertEqual(1, len(copies))
        self.assertTrue(os.path.basename(os.path.dirname(copies[0])).startswith('plugin-setup-'))
        with open(copies[0], 'rb') as handle:
            self.assertEqual(CONFIG, handle.read())
        self.assertIn(f'backup    {os.path.dirname(copies[0])}/podium.json', out)

    def test_an_unreadable_settings_file_is_said_and_left_alone_and_the_move_goes_on(self):
        path = os.path.join(self.home, '.claude', 'settings.json')
        os.makedirs(os.path.dirname(path), exist_ok=True)
        broken = ('{"enabledPlugins": {"%s": false}, "env": {"CLAUDE_CODE_PLUGIN_DIRS": "%s"' % (setup.LEGACY_ID, OLD_DIR))
        with open(path, 'w', encoding='utf-8') as handle:
            handle.write(broken)
        fake = LegacyFake(self.home)
        fake.enable = lambda: None
        code, out, _ = self.go(fake)
        self.assertEqual(0, code)
        self.assertIn(f'! {path} cannot be read or is not valid JSON — it is left as it is', out)
        self.assertIn(['install', setup.PLUGIN_ID, '--scope', 'user'], self.claude(fake))
        self.assertNotIn(['disable', setup.PLUGIN_ID], self.claude(fake))
        with open(path, encoding='utf-8') as handle:
            self.assertEqual(broken, handle.read())

    def test_the_desktop_folder_rewrite_keeps_other_keys_and_non_ascii_and_is_all_or_nothing(self):
        data = {'theme': 'İstanbul — Şişman', 'enabledPlugins': {'x@y': True},
                'env': {'CLAUDE_CODE_PLUGIN_DIRS': OLD_DIR, 'OTHER': 'ğü'}}
        path = self.settings(data)
        os.chmod(path, 0o640)                                           # not the 0600 a temp file has, and not world-readable
        with open(path, 'rb') as handle:
            original = handle.read()
        fake = LegacyFake(self.home)
        fake.enable = lambda: None
        with mock.patch.object(setup.os, 'replace', side_effect=OSError('disk full')):
            with self.assertRaises(OSError):
                self.go(fake)
        with open(path, 'rb') as handle:
            self.assertEqual(original, handle.read())                 # never half written
        self.assertEqual(['settings.json'], [n for n in os.listdir(os.path.dirname(path)) if n.endswith('.json')])
        fake = LegacyFake(self.home)                                    # the first run removed the old plugin
        fake.enable = lambda: None
        self.assertEqual(0, self.go(fake)[0])
        with open(path, encoding='utf-8') as handle:
            text = handle.read()
        self.assertIn('İstanbul — Şişman', text)                       # not escaped to İ
        data['env']['CLAUDE_CODE_PLUGIN_DIRS'] = OLD_DIR.replace('adyusuf-marketplace', 'podium-marketplace')
        self.assertEqual(data, json.loads(text))
        self.assertEqual(0o640, os.stat(path).st_mode & 0o777)

    def test_a_windows_desktop_folder_follows_too(self):
        win = 'C:\\Users\\u\\.claude\\plugins\\marketplaces\\adyusuf-marketplace;D:\\other'
        path = self.settings({'env': {'CLAUDE_CODE_PLUGIN_DIRS': win}})
        ctx = types.SimpleNamespace(home=self.home, stamp='s', say=lambda text: None)
        with mock.patch.object(setup.os, 'sep', '\\'):          # only os.sep: the paths it writes are built by os.path
            setup.repoint_plugin_dirs(ctx)
        with open(path, encoding='utf-8') as handle:
            self.assertEqual(win.replace('adyusuf-marketplace', 'podium-marketplace'),
                             json.load(handle)['env']['CLAUDE_CODE_PLUGIN_DIRS'])

    def test_without_the_old_name_nothing_extra_runs(self):
        fake = Fake(self.home, installed=NEW, market={'name': setup.MARKETPLACE, 'source': 'github', 'repo': setup.REPO, 'ref': 'prod'})
        self.assertEqual(self.go(fake)[0], 0)
        self.assertEqual(fake.verbs(), ['claude plugin marketplace', 'git'])


if __name__ == '__main__':
    unittest.main()
