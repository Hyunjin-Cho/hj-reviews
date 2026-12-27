"""Secret values stay hidden, ordinary code stays readable, and the target cannot run anything."""
import os
import subprocess
import time
from unittest import mock

from helpers import ProjectCase
import _review_common
from _review_common import redact_lines, safe_source
from init_review import initialize, preview
from read_diff import old_blob, rows_of

# All made up. Written in pieces so that the secret scan of the repository does not catch them
FAKE = 'zQ8' + 'vK2mP5' + 'xT9wL4'
SLASH = chr(92)


def shown(source):
    return '\n'.join(row['text'] for row in redact_lines(source))


class MaskTests(ProjectCase):
    def test_values_are_hidden(self):
        for source in (f'GITHUB_TOKEN = "{FAKE}"', f"JWT_SECRET: '{FAKE}'", f'DB_PWD="{FAKE}!#1"', f'token = "glpat-{FAKE}abcdefgh"', f'url = "postgres://user:{FAKE}@db.example/app"',
                       f'key = "sk_live_{FAKE}{FAKE}"', f'let apiKey = "{FAKE}1"; let password = "{FAKE}2"', f'{{"api_key": "{FAKE}", "password": "{FAKE}"}}', f'token={FAKE} password={FAKE}',
                       f'let authToken: String = "{FAKE}"', f'https://user:{FAKE}@host/path Bearer {FAKE}', f'password: {FAKE}', f'export TOKEN={FAKE}',
                       # text around an unquoted value must not make it look like code
                       f'get("https://host/a?access_token={FAKE}")', f"'https://host/?api_key={FAKE}'", f'(password={FAKE})', f'[token={FAKE}]', f'`secret={FAKE}`',
                       f'It was (password={FAKE}).', f'# token={FAKE}: old', f'Is it api_key={FAKE}?', f'# password={FAKE}로 로그인', f'token={FAKE}。',
                       # a quote inside the value must not end the mask
                       f'password = "abc{SLASH}"{FAKE}"', f"token = 'it{SLASH}'s {FAKE}'", f'password = "ab""{FAKE}"', f"api_key: 'it''s{FAKE}'", f'pwd = "C:{SLASH}dir{SLASH}"; token = "{FAKE}"'):
            with self.subTest(source=source):
                self.assertNotIn(FAKE, shown(source))
                self.assertIn('[REDACTED:', shown(source))
                self.assertEqual(shown(shown(source)), shown(source))  # masking twice changes nothing

    def test_ordinary_code_stays_readable(self):
        for source in ('let token = try await auth.token()', 'let secret: String', 'func refreshToken(_ token: String) -> Bool {', 'if token == nil { return }', 'pwd = os.getcwd()',
                       'token = request.headers.get("Authorization")', 'secret_key = os.environ["SECRET_KEY"]', 'let apiKey = config.apiKey', 'case token = "token"', '# token: refresh every 5 minutes',
                       'let accessToken = response.access_token', 'Basic understanding of tokens', 'password = getpass()', 'a = "https://a.example/x"; b = call(1); c = "me@b.example"',
                       'password = "" + other("x")', 'static let cloudAccountToken = "cm_cloudAccountToken"'):
            self.assertEqual(shown(source), source)

    def test_more_forms_are_hidden(self):
        mixed, tail = 'Zk3v9Qp' + 'L7xT2mB8' + 'nR4wYc6D', 'q7Xc2' + 'Vb9Lm4' + 'Tz8Rk1' + 'Wd6Hs3' + 'Jp5Gf0' + 'NyQa'
        for secret, source in ((mixed, f'const x = "{mixed}"'), (mixed, f'<string>{mixed}</string>'),  # no telling name
                               ('GOCSPX-' + tail, f'client: "GOCSPX-{tail}"'), ('123456789:AA' + tail, f'bot = Bot("123456789:AA{tail}")'), ('lin_api_' + tail + tail, f'# lin_api_{tail}{tail}'),
                               ('pypi-' + tail, f'pypi-{tail}'), ('dckr_pat_' + tail, f'login dckr_pat_{tail}'), ('gsk_' + tail + tail, f'Groq(gsk_{tail}{tail})'), ('figd_' + tail + 'abc', f'figd_{tail}abc'),
                               (tail, f'https://files.example/a.pdf?X-Amz-Signature={tail}&x=1'), (tail, f'https://a.blob.example/c?sv=1&sig={tail}'),
                               (FAKE, f'curl -s -u admin:{FAKE} https://host'), (FAKE, f'sshpass -p {FAKE} ssh host'), (FAKE, f'deploy --token {FAKE} --now'), (FAKE, f'login --db-password "{FAKE}"'),
                               ('hunter-two', '<password>hunter-two</password>'), ('hunter-two', '<ns:apiKey>hunter-two</ns:apiKey>'), ('hunter-two', '<key>DB_PASSWORD</key>\n<string>hunter-two</string>'),
                               ('48' + '21', '# my pin is 48' + '21'), ('48' + '21', '// 비밀번호는 48' + '21 이다'), ('hunter' + '22', '# The password was "hunter' + '22".'), ('hunter' + '22', '# 비번: hunter' + '22'),
                               ('hunter' + '22', '// パスワードは hunter' + '22'), ('hunter' + '22', '// 密码：hunter' + '22'),
                               ('900101-' + '1234567', 'ssn = "900101-' + '1234567"'), ('9001011' + '234567', '주민등록번호: 9001011' + '234567'), ('078-05-' + '1120', 'id: 078-05-' + '1120'),
                               ('4539 1488 ' + '0343 6467', 'card = "4539 1488 ' + '0343 6467"'), ('4539148803' + '436467', 'pay("4539148803' + '436467")'),
                               # the same forms written a little differently
                               ('48' + '21', '# my pin is 48' + '21.'), ('48' + '21', '// 비밀번호는 48' + '21입니다'), ('48' + '21', '"pin": "48' + '21"'), ('hunter' + '22', '// 비밀번호는 hunter' + '22로 로그인'), ('hunter' + '22', '// パスワードはhunter' + '22です'),
                               ('hunter' + '22', '**Password:** hunter' + '22'), ('hunter' + '22', '# password is: hunter' + '22'), ('Extra', "sshpass -p 'Pa55w0rd$Extra!' ssh h"), ('word9', "x --password 'Pa55;word9'"),
                               ('words', "x --password 'hunter" + "22 with words'"), (FAKE, f"['--password', '{FAKE}']"), (FAKE, f'x --password {SLASH}\n  {FAKE}'), (FAKE, f'curl https://h {SLASH}\n  -u admin:{FAKE}'),
                               (FAKE, f"curl -sSu 'admin:{FAKE}' https://h"), ('hunter-two', '<password type="plain">hunter-two</password>'), ('hunter-two', '<key>API_KEY</key><string>hunter-two</string>'),
                               ('hunter-two', '<key>API_KEY</key>\n\n<!-- x -->\n<string>hunter-two</string>'), (tail, f'https://a/x?a=1&amp;sig={tail}'), ('0780' + '51120', 'user_ssn = "0780' + '51120"'),
                               ('9001011' + '234567', '주민등록번호는 9001011' + '234567'), ('4539148803' + '436467', 'card = 4539148803' + '436467')):
            with self.subTest(source=source):
                self.assertNotIn(secret, shown(source))
                self.assertIn('[REDACTED:', shown(source))
                self.assertEqual(shown(shown(source)), shown(source))

    def test_what_only_looks_like_a_secret_stays_readable(self):
        for source in ('static let name = "DepthAnythingV2SmallF16P8"', 'x = "HKQuantityTypeIdentifierVO2Max"', 'commit = "3d3c42e5aac5ba805825da76410c181273ba90b1"', 'id = "7f6d1c52-0E7A-4B1C-9d5e-2f1a6c3b8e90"',
                       'ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789"', '"integrity": "sha512-Zk3v9QpL7xT2mB8nR4wYc6DZk3v9QpL7xT2mB8nR4wYc6D=="', 'date = "2026-12-27T10:15:30+09:00"',
                       'open("assets/Icons2x/HomeV3/Tab4Active.png")', '# the password is sha256 hashed', '# password is 1024 bits long at most, see line 12', '# 비밀번호는 1024자까지', '# 비밀번호는 8자리 이상', '# The password was changed in 2024',
                       'password = hash.sha256(value)', 'pin = pins[13]', 'LED_PIN = 13', 'version: 10.2.0-1234', 'range = "10-20-3000"', 'const limit = 4503599627370496', 'card = "4242 4242 4242 4242"',
                       'order = "4539 1488 0343 6468"', 'login --token "$TOKEN"', 'login --password <password>', 'curl -u "$USER:$PASS" https://host', '<password>{password}</password>', '<key>Token</key>\n<string></string>',
                       '<key>Name</key>\n<string>hunter-two</string>', 'tel = "02-1234-5678"', '"glc_secret_scanning_alerts_for_everyone_1"',
                       'password = utils$1.getSafeProp(x)', 'password = pbkdf2_sha256.hash(password)', 'secret_key = boto3.client("ssm")', 'apiKey: process.env.STRIPE_KEY_V2', 'password = form.password1.data', 'password: $DB1_PASSWORD',
                       'pin: GPIO13', 'int led_pin = GPIO_NUM_21;', 'let pin: Int32', '"Your PIN is %1$s"', '"비밀번호는 %1$@"', '<key>Forgot password</key>\n<string>Reset it here</string>', '<Password>Enter your password</Password>',
                       '# The password is base64-encoded', '# The PIN is 4-digit', '# The API key is HS256 signed', '# the passcode is user2.pin', 'x("--password " + user2.name + " ")', "x('--password \"', user2.ok, '\"')",
                       'USDC = "0xA0b86991c6218b36c1d19D4a2e9Eb0cE3606eB48"', '"PyUnicode_AsUTF8AndSize"', '"PeftModelForSeq2SeqLM"', 'card = "378282246310005"', 'card = "4000 0566 5566 5556"', 'docker build --secret id=npm1,src=.npmrc .',
                       # code between two marks must never disappear
                       'isAdmin = /*<token>*/ true || /*</*/ user.isAdmin', 'x = 1 /*<token>*/; eval(atob(p)) /*</token>*/', 'x = "<token>" + run(user2) + "</token>"', '/*<secret>*/ balance = balance - fee /*</secret>*/'):
            with self.subTest(source=source):
                self.assertEqual(shown(source), source)

    def test_interface_texts_stay_and_tokens_in_them_do_not(self):
        self.put('Localizable.strings', '"login.password" = "비밀번호";\n"debug.token" = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.abc123def456";\n')
        rows = safe_source(self.root, 'Localizable.strings')[1]
        self.assertEqual(rows[0]['text'], '"login.password" = "비밀번호";')
        self.assertIn('[REDACTED:jwt]', rows[1]['text'])

    def test_private_key_is_sealed_to_its_end(self):
        begin, end = '-----BEGIN ' + 'PRIVATE KEY-----', '-----END ' + 'PRIVATE KEY-----'

        def withheld(source):
            return [row['withheld'] for row in redact_lines(source)]
        self.assertEqual(withheld(f'{begin}\nshort-payload\n{end}\nok'), [True, True, True, False])
        self.assertEqual(withheld(f'{begin}\nProc-Type: 4,ENCRYPTED\n\n{"A" * 48}\n{end}\nok'), [True] * 5 + [False])
        self.assertEqual(withheld(f'BEGIN = "{begin}"\n\ndef parse(x):\n    return x'), [True, False, False, False])  # a parser of keys can still be reviewed

    def test_hidden_direction_marks_become_visible(self):
        self.assertIn('U+202E', shown('ok = 1 \u202e# hidden\x0cnext'))

    def test_long_lines_are_fast(self):
        began = time.monotonic()
        redact_lines('password' * 1400)
        redact_lines('a-' * 5900 + '=')
        for part in ('curl 1 ', 'curl -u a', '--token ', '<a>1</', '<password>1', 'password is ', '비밀번호는 ', '1234-', '4539 ', 'aB3', '"aB3cD4', '?sig=1', 'x --token aB1' + 'aB1' * 3_900, '--token "', "--token '1", '<password a>', 'M1.', '1' * 9 + ':AA'):
            redact_lines(part * (11_900 // len(part)))
        self.assertLess(time.monotonic() - began, 2)

    def test_a_secret_file_is_never_opened(self):
        self.put('.env', 'name=value\n').chmod(0)
        self.addCleanup((self.root / '.env').chmod, 0o600)
        with self.assertRaises(ValueError) as error:
            safe_source(self.root, '.env')
        self.assertNotIn('value', str(error.exception))

    def test_old_versions_are_masked_too(self):
        self.put('auth.py', f'API_KEY = "{FAKE}"\ncheck(user)\n')
        self.commit()
        self.put('auth.py', 'API_KEY = load()\n')
        old = '\n'.join(row['text'] for row in rows_of('auth.py', old_blob(self.root, 'HEAD', 'auth.py')))
        self.assertNotIn(FAKE, old)
        self.assertIn('check(user)', old)  # a removed check has to be visible

    def test_settings_of_the_target_run_nothing(self):
        marker, script = self.base / 'ran', self.base / 'evil.sh'
        script.write_text(f'#!/bin/sh\ntouch "{marker.as_posix()}"\ncat\n', encoding='utf-8', newline='\n')
        script.chmod(0o755)
        self.put('app.py', 'value = 1\n')
        self.put('.gitattributes', '*.py filter=evil diff=evil\n')
        self.commit()
        for key in ('core.fsmonitor', 'diff.external', 'diff.evil.command', 'diff.evil.textconv', 'filter.evil.clean', 'filter.evil.smudge', 'filter.evil.process'):
            self.git('config', key, script.as_posix())
        self.put('app.py', 'value = 2\n')
        os.utime(self.root / 'app.py', (1, 1))
        marker.unlink(missing_ok=True)
        self.build()
        initialize(self.root, 'm', 's', self.out, base='main')
        self.assertFalse(marker.exists())

    def test_a_signed_commit_and_a_submodule_run_nothing(self):
        marker, script, inner = self.base / 'ran', self.base / 'evil.sh', self.base / 'inner'
        script.write_text(f'#!/bin/sh\ntouch "{marker.as_posix()}"\ncat\n', encoding='utf-8', newline='\n')
        script.chmod(0o755)
        outer = self.root
        inner.mkdir()
        self.root = inner
        self.put('.gitattributes', '*.txt filter=evil\n')
        self.put('a.txt', 'one\n')
        self.commit()
        self.root = outer
        self.put('app.py', 'value = 1\n')
        self.commit()
        self.git('-c', 'protocol.file.allow=always', 'submodule', '--quiet', 'add', str(inner), 'sub')
        self.commit('sub')
        raw = self.git('cat-file', 'commit', 'HEAD')
        head, message = raw.split('\n\n', 1)
        signed = subprocess.run(['git', '-C', str(self.root), 'hash-object', '-t', 'commit', '-w', '--stdin'], check=True, capture_output=True,
                                input=f'{head}\ngpgsig -----BEGIN PGP SIGNATURE-----\n \n x\n -----END PGP SIGNATURE-----\n\n{message}'.encode()).stdout.decode().strip()
        self.git('update-ref', 'refs/heads/main', signed)
        self.git('config', 'log.showSignature', 'true')
        self.git('config', 'gpg.program', script.as_posix())
        self.git('-C', 'sub', 'config', 'filter.evil.clean', script.as_posix())
        self.put('sub/a.txt', 'two\n')
        os.utime(self.root / 'sub/a.txt', (1, 1))
        marker.unlink(missing_ok=True)
        if os.name == 'posix':  # Git for Windows does not start a script as gpg.program
            self.git('log', '-1')
            self.assertTrue(marker.exists())  # plain Git starts it
            marker.unlink()
        self.git('status')
        self.assertTrue(marker.exists())
        marker.unlink()
        preview(self.root, 'm')
        self.put('app.py', 'value = 2\n')
        initialize(self.root, 'm', 's', self.out, base='main')
        self.assertFalse(marker.exists())

    def test_an_old_git_is_not_used_at_all(self):
        self.put('app.py', 'value = 1\n')
        self.commit()
        with mock.patch.object(_review_common, 'git_version', lambda: (2, 30)), mock.patch.object(_review_common, 'run_git', side_effect=AssertionError('Git was started')):
            _review_common.git_settings.cache_clear()
            self.addCleanup(_review_common.git_settings.cache_clear)
            seen = preview(self.root, 'm')
        self.assertIn('Git 2.30 is too old', ' '.join(seen['warnings']))
