"""What is in the start list, what is left out and why, and what is only counted."""
import argparse
import hashlib
import json
import shlex

from helpers import ProjectCase, ReviewCase
from _review_common import confined, is_data, is_secret_file, tracked_files
from build_manifest import changed
from find_lines import search
from init_review import initialize, preview, scope_arguments, scope_of, scope_words


class StartListTests(ProjectCase):
    def setUp(self):
        super().setUp()
        self.put('app.py', 'value = 1\n')

    def listed(self, **scope):
        return self.build(**scope)['file_list']

    def reasons(self, **scope):
        return {row['file']: row['reason'] for row in self.build(**scope)['omitted']}

    def test_common_languages_scripts_and_settings_are_listed(self):
        names = ['a.scala', 'b.lua', 'c.dart', 'd.cs', 'e.php', 'f.rb', 'g.vue', 'h.svelte', 'i.tf', 'j.proto', 'k.ex', 'l.gradle', 'm.tsv', 'n.csv',
                 'Jenkinsfile', 'CMakeLists.txt', '.gitignore', '.editorconfig', 'NOTICE']
        for name in names:
            self.put(name, 'x\n')
        self.put('start', '#!/bin/sh\necho start\n')
        self.assertLessEqual({*names, 'start'}, set(self.listed()))

    def test_unknown_text_is_named_and_pictures_are_not(self):
        self.put('odd.zzlang', 'allow all\n')
        self.put('notes', 'plain words\n')
        (self.root / 'photo.zzbin').write_bytes(b'\x00\x01\x02')
        reasons = self.reasons()
        self.assertEqual((reasons['odd.zzlang'], reasons['photo.zzbin']), ('unlisted-text', 'extension-excluded'))
        self.assertIn('.zzlang', ' '.join(preview(self.root, 'm')['warnings']))

    def test_links_are_not_followed_and_outside_links_are_named(self):
        outside = self.base / 'outside.py'
        outside.write_text('secret = 1\n', encoding='utf-8', newline='\n')
        for name, target in (('inside.py', self.root / 'app.py'), ('away.py', outside), ('broken.py', self.root / 'missing.py')):
            (self.root / name).symlink_to(target)
        made, reasons = self.build(), self.reasons()
        self.assertEqual((made['errors'], made['file_list']), ([], ['app.py']))
        self.assertEqual((reasons['inside.py'], reasons['away.py']), ('symlink', 'symlink-outside'))
        for path in ('../outside.py', str(outside), 'inside.py'):
            with self.assertRaises(ValueError):
                confined(self.root, path)

    def test_binary_and_huge_code_files_are_errors(self):
        (self.root / 'binary.py').write_bytes(b'x\x00y')
        (self.root / 'huge.py').write_bytes(b'x' * (4 * 1024 * 1024 + 1))
        self.assertEqual({row['file'] for row in self.build()['errors']}, {'binary.py', 'huge.py'})
        self.assertIn('partial', preview(self.root, 'm')['warnings'][0])

    def test_generated_xcode_project_is_left_out(self):
        self.put('project.yml', 'name: App\n')
        self.put('App.xcodeproj/project.pbxproj', '// generated\n')
        self.assertEqual(self.reasons()['App.xcodeproj'], 'xcodegen-generated')
        self.assertIn('App.xcodeproj/project.pbxproj', self.listed(add_files=['App.xcodeproj/project.pbxproj']))

    def test_adding_and_leaving_out(self):
        for name in ('Procfile.local', 'model.foo', 'legacy/old.py', 'legacy/keep.py', 'docs/guide.md'):
            self.put(name, 'x = 1\n')
        made = self.build(add_files=['Procfile.local'], add_ext=['.FOO'], exclude_paths=['legacy/old.py', 'docs/'])
        self.assertEqual(set(made['file_list']), {'app.py', 'Procfile.local', 'model.foo', 'legacy/keep.py'})
        self.assertIn({'file': 'docs', 'reason': 'path-excluded'}, made['omitted'])
        self.assertEqual(changed(made)[0], [])  # computing it again from the saved scope gives the same list

    def test_what_git_ignores_is_left_out_but_secrets_are_still_named(self):
        self.put('.gitignore', 'out/\n*.tmp.py\n.env\n')
        self.put('keep.tmp.py', 'x = 3\n')
        self.git('init', '-q')
        self.git('add', '-f', 'keep.tmp.py')
        self.commit()
        for name in ('out/gen.py', 'scratch.tmp.py', '.env'):
            self.put(name, 'x = 2\n')
        made, reasons = self.build(), self.reasons()
        self.assertEqual(set(made['file_list']), {'.gitignore', 'app.py', 'keep.tmp.py'})  # a tracked file is never ignored
        self.assertEqual((reasons['out'], reasons['scratch.tmp.py']), ('gitignored', 'gitignored'))
        self.assertEqual(made['secret_files'], [{'file': '.env', 'tracked': False}])
        self.assertIn('out/gen.py', self.listed(gitignore=False))

    def test_tracked_code_in_a_skipped_folder_is_named(self):
        self.put('build/own.py', 'x = 1\n')
        self.git('init', '-q')
        self.git('add', '-f', '.')
        self.commit()
        seen = preview(self.root, 'm')
        self.assertEqual([g['sample'] for g in seen['left_out'] if g['kind'] == 'tracked-folder'], [['build/']])
        self.assertIn('build/', ' '.join(seen['warnings']))

    def test_files_that_look_like_secrets(self):
        for name in ('.env', '.env.production', 'prod.env', 'config/local.env', 'id_rsa', 'config/secrets.yml', 'server.pem', 'credentials.json'):
            self.assertTrue(is_secret_file(name), name)
        for name in ('src/secrets/manager.go', 'SecretManager.swift', 'tests/test_credentials.py', '.env.example', 'example.env', 'environment.py', 'prod.tfvars'):
            self.assertFalse(is_secret_file(name), name)
        self.put('sub/.env', 'name=value\n')
        self.git('init', '-q')
        self.git('add', '-f', 'sub/.env')
        self.assertEqual(tracked_files(self.root / 'sub'), {'.env'})
        self.assertIn('sub/.env (in Git!)', ' '.join(preview(self.root, 'm')['warnings']))

    def test_data_tables_are_counted_and_settings_are_read(self):
        long = {'file': 'words.json', 'lines': 700}
        self.assertTrue(is_data(long))
        for entry in ({'file': 'words.json', 'lines': 400}, {'file': 'policy.json', 'lines': 700}, {'file': 'app/Info.plist', 'lines': 900}, {'file': 'table.py', 'lines': 9_000}):
            self.assertFalse(is_data(entry), entry)

    def test_a_huge_table_is_hashed_while_reading(self):
        body = ''.join(f'단어{n:07d}\n' for n in range(400_000)).encode()  # more than the 4 MB that are read at once
        (self.root / 'words.txt').write_bytes(body)
        entry = next(e for e in self.build()['entries'] if e['file'] == 'words.txt')
        self.assertEqual((entry['large'], entry['lines'], entry['sha256']), (True, 400_000, hashlib.sha256(body).hexdigest()))

    def test_search_covers_the_project_without_showing_secrets(self):
        self.put('keys.swift', 'let apiKey = "appl_SYNTHETIC123"\nlet title = "Settings"\n')
        self.put('Localizable.xcstrings', '{"settings.title": "설정"}\n')
        self.put('.env', 'apiKey=1\n')
        everything = self.build()
        found = search(self.root, 'apiKey', everything)
        self.assertEqual([(h['file'], h['line']) for h in found['hits']], [('keys.swift', 1)])
        self.assertNotIn('SYNTHETIC123', str(found))
        self.assertEqual(search(self.root, 'SYNTHETIC', everything)['hits'], [])  # a value cannot be guessed
        self.assertEqual(search(self.root, r'settings\.title', everything)['hits'][0]['file'], 'Localizable.xcstrings')
        for pattern, line in ((r'^let title', 2), (r'"$', 1), (r'\Alet api', 1), (r'title(?!\s*let)', 2), (r'(?<!x)title', 2)):  # each line stands for itself
            self.assertEqual([h['line'] for h in search(self.root, pattern, everything)['hits'] if h['file'] == 'keys.swift'][-1:], [line if pattern != '"$' else 2], pattern)
        self.assertTrue(search(self.root, '.', everything, max_hits=1)['truncated'])
        (self.root / 'windows.cs').write_bytes(b'\xef\xbb\xbfusing System;\r\nint first\r\nint last\r\n')  # byte order mark and CRLF
        everything = self.build()
        self.assertEqual([[h['line'] for h in search(self.root, pattern, everything)['hits']] for pattern in ('^using', 'first$', 'last$')], [[1], [2], [3]])
        self.assertEqual(search(self.root, 'Settings', self.build(files=['app.py']))['outside_scope'], ['keys.swift'])
        with self.assertRaisesRegex(ValueError, 'Invalid regular expression'):
            search(self.root, '(', everything)


class ScopeOptionTests(ProjectCase):
    def setUp(self):
        super().setUp()
        for number, name in enumerate(('src/pay.py', 'src/cart.py', 'web/page.js', 'tests/test_pay.py', 'README.md')):
            self.put(name, f'def item_{number}():\n    pass\n' * 10)

    def test_preview_writes_nothing(self):
        before = sorted(self.base.rglob('*'))
        seen = preview(self.root, 'm')
        self.assertEqual((seen['to_read']['files'], seen['set_aside']), (3, {'test': 1, 'text': 1}))
        self.assertEqual(sorted(self.base.rglob('*')), before)

    def test_only_some_folders(self):
        self.assertEqual(preview(self.root, 'm', only=['web'])['to_read']['files'], 1)
        self.assertEqual(preview(self.root, 'm', only=['tests'])['to_read']['files'], 1)  # whoever names the tests wants them read
        snapshot = initialize(self.root, 'm', 's', self.out, only=['src'])
        self.assertIn('Only src', snapshot.read_text(encoding='utf-8'))

    def test_paths_may_be_given_in_full(self):
        self.put('notes.zzlang', 'x\n')
        ap = argparse.ArgumentParser()
        scope_arguments(ap)
        args = ap.parse_args([str(self.root), '--model', 'm', '--language', 'en', '--only', f'{self.root}/src/', './web', '--add-file', f'{self.root}/notes.zzlang', '--exclude', f'{self.root}/src/cart.py', './web/none', 'nothing'])
        scope = scope_of(args)
        self.assertEqual((scope['only'], scope['add_files'], scope['exclude_paths'], scope['excludes']), (['src', 'web'], ['notes.zzlang'], ['src/cart.py', 'web/none'], ['nothing']))
        seen = preview(self.root, 'm', **scope)
        self.assertEqual(seen['to_read']['files'], 2)
        self.assertEqual([w for w in seen['warnings'] if 'nothing here' in w], ['--exclude nothing: nothing here has this name', '--exclude web/none: nothing here has this name'])
        words = shlex.split(shlex.join(scope_words(args)))
        self.assertEqual(scope_of(ap.parse_args(words)), scope)  # the line for the next command means the same

    def test_only_keeps_what_the_whole_project_would_have_named(self):
        self.put('src/odd.zzlang', 'x\n')
        self.put('odd.zzlang', 'x\n')
        self.put('src/.env', 'a=1\n')
        (self.root / 'src/bad.py').write_bytes(b'\xff\xfe')
        path = initialize(self.root, 'm', 's', self.out, only=['src'])
        snapshot = json.loads(path.with_suffix('.manifest.json').read_text(encoding='utf-8'))
        self.assertEqual(([r['file'] for r in snapshot['omitted'] if r['reason'] == 'unlisted-text'], [r['file'] for r in snapshot['secret_files']], [r['file'] for r in snapshot['errors']]),
                         (['src/odd.zzlang'], ['src/.env'], ['src/bad.py']))

    def test_everything(self):
        self.assertEqual(preview(self.root, 'm', read_all=True)['to_read']['files'], 5)

    def test_wrong_use_says_what_to_fix_and_creates_nothing(self):
        for scope, words in ((dict(base='HEAD', only=['src']), 'without --only'), (dict(language='xx'), 'ko'), (dict(only=['nothing.py']), 'nothing.py'), (dict(after='nothing.md'), 'nothing.md'), (dict(base='HEAD', after='x.md'), 'without --only and --after')):
            with self.assertRaisesRegex(ValueError, words):
                initialize(self.root, 'm', 's', self.out, **scope)
        with self.assertRaisesRegex(ValueError, 'lowercase'):
            initialize(self.root, 'claude-opus-5[1m]', 's', self.out)
        with self.assertRaisesRegex(ValueError, 'outside the review target'):
            initialize(self.root, 'm', 's', self.root / 'reports')
        empty = self.base / 'empty'
        empty.mkdir()
        with self.assertRaisesRegex(ValueError, 'no code'):
            preview(empty, 'm')
        self.assertFalse(self.out.exists())
        self.assertFalse((self.root / 'reports').exists())


class ChangeTests(ReviewCase):
    """A review of what changed since a commit."""

    def setUp(self):
        super().setUp()
        for name in ('b.py', 'gone.py', 'caller.py'):
            self.put(name, f'from app import total\n{name[0]} = total([1])\n')
        self.commit()

    def test_files_come_from_the_base_with_deletions_and_new_files(self):
        self.put('app.py', 'def total(items):\n    return sum(items or [])\n')
        self.commit('committed')
        self.put('b.py', 'b = 2\n')
        self.put('new.py', 'c = 1\n')
        (self.root / 'gone.py').unlink()
        self.begin(base='HEAD~1')
        self.assertEqual((self.data['scope_type'], sorted(c['file'] for c in self.data['coverage'])), ('change', ['app.py', 'b.py', 'new.py']))
        self.assertIn('gone.py', self.data['scope_note'])
        self.assertEqual(self.snapshot()['change']['deleted'], ['gone.py'])
        self.assertEqual(self.validate()['review_status'], 'complete')
        self.assertEqual(search(self.root, 'total', self.snapshot())['outside_scope'], ['caller.py'])  # callers outside are found

    def test_nothing_left_to_read(self):
        with self.assertRaisesRegex(ValueError, 'No files changed'):
            preview(self.root, 'm', base='HEAD')
        (self.root / 'gone.py').unlink()
        with self.assertRaisesRegex(ValueError, 'gone.py.*--only'):
            preview(self.root, 'm', base='HEAD')
        self.put('new.py', 'x = 2\n')
        with self.assertRaisesRegex(ValueError, 'removed every changed file'):
            preview(self.root, 'm', base='HEAD', exclude_paths=['new.py'])

    def test_what_is_not_text_is_named_and_does_not_keep_it_open(self):
        (self.root / 'logo.png').write_bytes(b'\x89PNG\x00\x01')
        (self.root / 'table').write_bytes(b'\x00\x01')
        (self.root / 'link.py').symlink_to('app.py')
        with self.assertRaisesRegex(ValueError, 'nothing to read as text.*link.py.*logo.png'):
            preview(self.root, 'm', base='HEAD')
        self.put('.env', 'TOKEN=abc123def\n')
        self.put('app.py', 'def total(items):\n    return sum(items or [])\n')
        self.begin(base='HEAD')
        self.assertIn('images, links, submodules): 3 (link.py, logo.png, table)', self.data['scope_note'])
        self.assertEqual((self.snapshot()['errors'], self.snapshot()['change']['files']['.env']), ([], {'lines': [], 'removed_after': []}))
        self.assertEqual(self.validate()['review_status'], 'complete')

    def test_every_changed_line_has_to_be_read(self):
        self.put('app.py', 'def total(items):\n    return sum(items or [])\n')
        self.put('new.py', 'a = 1\nb = 2\nc = 3\n')
        self.begin(base='HEAD')
        rows = {c['file']: c for c in self.data['coverage']}
        rows['app.py'].update(ranges=[[2, 2]], required_ranges=[[2, 2]])  # only the changed line is allowed
        self.assertEqual(self.validate(flows=[])['errors'], [])
        rows['app.py'].update(ranges=[[1, 1]], required_ranges=[[1, 1]])
        self.refused('leaves out changed lines', flows=[])
        rows['app.py'].update(ranges=[[1, 2]], required_ranges=[[1, 2]])
        rows['new.py'].update(ranges=[[1, 1]], required_ranges=[[1, 1]])  # a new file is one big change
        self.refused('leaves out changed lines')

    def test_the_effect_on_interfaces_settings_and_release_is_needed(self):
        self.put('app.py', 'def total(items):\n    return sum(items or [])\n')
        self.begin(base='HEAD')
        self.assertIn('Same deployment', self.pages()[1])
        for impact in (None, {'api': 'x', 'config': 'x', 'deploy': ' '}):
            self.refused('api, config and deploy', impact=impact)
        self.refused('scope_note', scope_note='')

    def test_lines_are_right_with_lone_carriage_returns(self):
        (self.root / 'mixed.py').write_bytes(b'a\rb\nc\nd\n')
        self.commit()
        (self.root / 'mixed.py').write_bytes(b'a\rb\nCHANGED\nd\n')
        self.assertEqual(preview(self.root, 'm', base='HEAD')['change']['files']['mixed.py']['lines'], [[3, 3]])
