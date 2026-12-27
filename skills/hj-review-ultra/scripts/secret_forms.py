"""More forms of secrets and personal data to mask, on top of the ones in _review_common.py: keys of further services, passwords in commands, markup and sentences,
long random strings without a telling name, card numbers and national ID numbers.

2026-12-27: a random key in `const x = "..."`, an ID number and "my pin is 4821" in a comment were printed. Every rule here was run over real projects and the standard
  library of Python, because a rule that masks ordinary code makes the reviewer blind. What it must leave alone stands in tests/test_secrets.py.
"""
import re

# Keys that carry the name of their service. The letters in front are enough, so they are masked wherever they stand
SERVICE_KEY = re.compile(
    r'(?:(?<![A-Za-z0-9_-])|(?<=\\[nrt]))(?:GOCSPX-[A-Za-z0-9_-]{20,}|\d{8,10}:AA[A-Za-z0-9_-]{33}(?![A-Za-z0-9_-])|[MNO][A-Za-z0-9_-]{23,27}\.[A-Za-z0-9_-]{6}\.[A-Za-z0-9_-]{27,40}(?![A-Za-z0-9_-])'
    r'|SK[0-9a-f]{32}(?![A-Za-z0-9])|key-[0-9a-f]{32}(?![A-Za-z0-9])|[0-9a-f]{32}-us\d{1,2}(?![A-Za-z0-9])|sq0(?:atp|csp)-[A-Za-z0-9_-]{22,}|lin_(?:api|oauth)_[A-Za-z0-9]{32,}'
    r'|(?:ntn|secret)_[A-Za-z0-9]{40,}|fig[dorx]_[A-Za-z0-9_-]{36,}|pypi-[A-Za-z0-9_-]{32,}|dckr_(?:pat|oat)_[A-Za-z0-9_-]{20,}|dapi[0-9a-f]{32}(?![A-Za-z0-9])|sbp_[0-9a-f]{40}'
    r'|sb_secret_[A-Za-z0-9_-]{20,}|pscale_(?:tkn|pw|oauth)_[A-Za-z0-9_.-]{20,}|gsk_[A-Za-z0-9]{40,}|xai-[A-Za-z0-9]{40,}|pplx-[A-Za-z0-9]{40,}|r8_[A-Za-z0-9]{36,}'
    r'|NRAK-[A-Z0-9]{27}|ATATT3[A-Za-z0-9_=-]{40,}|gl(?:sa_[A-Za-z0-9_]{32,}|c_eyJ[A-Za-z0-9_=+/-]{32,})|sntry[su]_[A-Za-z0-9_=+/-]{40,}|hv[sbr]\.[A-Za-z0-9_-]{24,}'
    r'|[A-Za-z0-9]{14}\.atlasv1\.[A-Za-z0-9_=-]{40,}|AGE-SECRET-KEY-1[0-9A-Z]{40,}|rk_(?:live|test)_[A-Za-z0-9]{10,}|EAA[A-Za-z0-9]{80,}|shpss_[a-f0-9]{32}'
    r'|v1\.0-[a-f0-9]{24}-[a-f0-9]{100,}|dp\.(?:pt|st|ct|sa)\.[A-Za-z0-9._-]{40,})')
# The signature is what makes a link to a private file work
SIGNED_LINK = re.compile(r'(?i)(?:[?&]|&amp;)(?:X-Amz-Signature|X-Goog-Signature|sig|signature)=([A-Za-z0-9%+/_=-]{24,})')

# Passwords in commands. The part between the command and its option is bounded, so that long lines stay fast
OPTION = r'--?[\w-]{0,40}(?:password|passwd|passphrase|token|secret|api-?key)'
IN_COMMANDS = re.compile(r"""(?i)(?:\bsshpass\s+-p\s*|(?<![\w-])""" + OPTION + r"""(?:\s+|["']\s*,\s*(?=["'])))""")
CURL_USER = r"""(?:-[A-Za-z]{0,6}u|--user)[\s=]*(["']?)[^\s:"'$<{]{1,100}:(?!/)"""
CURL = re.compile(r'\bcurl\b[^\n|;]{0,300}?\s' + CURL_USER)
# The same after a line that ends with a backslash
NEXT_VALUE = re.compile(r'(?i)(?:\bsshpass\s+-p|(?<![\w-])' + OPTION + r')\s*\\\s*$')
NEXT_USER = re.compile(r'\s*' + CURL_USER)
BARE = re.compile(r"""(?![-$<{%./~@]|id=|type=|file:|env:)[^\s"'`$<>{}|;⟦]{4,}""")
AFTER_QUOTE = re.compile(r"""[A-Za-z0-9][^\s"'`$<>{}|;()+,]{3,}""")
INTERPOLATED = re.compile(r'\$[({]|\{[\w.]*\}')

# Only what stands between a name and the same name again, without spaces, quotes or comment marks: `/*<token>*/ admin = true /*</*/` must never hide the code (2026-12-27)
WHOLE = r"""((?!/\*)[^<>\s{$"'`](?:(?!\*/|/\*)[^<>\s"'`]){3,400}?)"""
IN_MARKUP = re.compile(r'(?i)<((?:[\w.-]{0,40}[:.-])?\w{0,40}(?:password|passwd|passphrase|secret|token|api[_-]?key))(?:\s[^<>]{0,200})?>\s*(?:<!\[CDATA\[)?' + WHOLE + r'(?:\]\]>)?\s*</\1>')
# <key>API_KEY</key> and <string>value</string>, as in property lists, on one line or on two
MARKUP_NAME = re.compile(r'(?i)<key>([^<\s]{0,80}(?:password|passwd|passphrase|secret|token|(?:api|client)[_-]?key))</key>\s*(?:<!--[^<>]{0,200}-->\s*)?')
MARKUP_VALUE = re.compile(r'\s*<(string|data)>\s*' + WHOLE + r'\s*</\1>')

# Words in a sentence: "my pin is 4821", "비밀번호는 abcd1234입니다". Only with a digit in it, and not the name of a method, a unit or an expression
ENGLISH = r'(?<![A-Za-z])(?:password|passwd|passphrase|passcode|api[ _-]?key|access[ _-]?key|secret[ _-]?key)'
OTHERS = r'(?:비밀\s?번호|비번|암호|인증\s?키|API\s?키|パスワード|暗証番号|密码|密碼|口令)'
SHORT = r'(?<![A-Za-z])(?:pin(?:[ _-]?(?:code|number))?|otp)'  # only numbers: `pin: GPIO13` is no secret
IS = r'["\'`*]{0,3}\s{0,3}(?:(?:is|was)(?![A-Za-z])|은|는|이|가|は|が|是|为|為)(?:\s{0,3}[:：])?\s{0,3}'
SET = r'["\'`*]{0,3}\s{0,3}[:=：]\*{0,2}\s{0,3}'
TEXT = r"""["'`“‘「]?((?![$%])(?=[^\s"'`”’」]{0,60}\d)[A-Za-z0-9!@#$%^&*_+=.~-]{4,64})(?![A-Za-z0-9!@#$%^&*_+=.~(\[-])"""
IN_WORDS = (re.compile(r'(?i)(?:' + ENGLISH + '|' + OTHERS + ')' + IS + TEXT), re.compile(r'(?i)' + OTHERS + SET + TEXT),
            # `password = x` is the work of ASSIGN. Left for here: Markdown, wide colons and names that ASSIGN does not know
            re.compile(r'(?i)' + ENGLISH + r'(?:\*\*\s{0,3}:|:\*\*|：)\s{0,3}' + TEXT), re.compile(r'(?i)(?<![A-Za-z])(?:api|access|secret) key\s{0,3}[:=]\s{0,3}' + TEXT),
            re.compile(r'(?i)(?<![A-Za-z])(?:access[_-]?key|passcode)' + SET + r"""(?=["'])""" + TEXT),
            re.compile(r'(?i)' + SHORT + '(?:' + IS + '|' + SET + r""")["'`“‘「]?(\d{4,8})(?![A-Za-z0-9_(\[-]|\.\d)"""))
NO_SECRET = re.compile(r'(?i)(?:(?:hmac-?)?(?:sha-?\d{1,3}(?:[-/]\d{3})?|md[245]|utf-?(?:8|16|32)(?:[lb]e)?|base(?:16|32|58|64)(?:url)?|bcrypt|argon2(?:id|i|d)?|pbkdf2|scrypt|aes-?\d{0,3}|rsa-?\d*|ed25519'
                       r'|[hrep]s\d{3}k?|p-?256|x509|pkcs-?\d+|rfc-?\d+|(?:tls|ssl)v?\d(?:\.\d)?|oauth-?2?(?:\.0)?|i18n)(?:-\w+){0,3}|v?\d+(?:\.\d+)+|v\d+(?:-\w+){0,3}|\d+(?:[-~+]\d+){0,2}(?:-?(?:chars?|characters?|digits?|bytes?|bits?|px|pt|ms|sec|min))?'
                       r'|\d+(?:-[a-z]+){1,3}|0x[0-9a-f]{1,8}|line-?\d+|[a-z_]\w*(?:\.[a-z_]\w*)+)[.,]?')
UNIT = re.compile(r'(?i)\s?(?:chars?|characters?|digits?|bytes?|bits?|ms|sec|min|times?|%|자|글자|회|번|초|분|개|일|년|文字|桁|字|位|年|日|個)')
NUMBER = re.compile(r'\d{4,8}[.,]?')

# A literal that nobody would type: 20 to 100 characters of upper case, lower case and digits in no order. Words joined together change between these far less often
RANDOM = re.compile(r"""(?<=["'`>])(?!sha\d{1,3}[-/])([A-Za-z0-9_+/-]{20,100}={0,2})(?=["'`<])""")
CHANGES = 0.4
DIGIT = re.compile(r'\d')
WORD = re.compile(r'[A-Z]?[a-z]{3,}')
NAME_PART = re.compile(r'[A-Z][a-z]+|[a-z]{3,}|[A-Z]{3,}(?![a-z])')
HEX = re.compile(r'(?:0x)?[0-9a-fA-F-]+')  # also the address of a contract, which a reviewer has to see
ALPHABET = re.compile(r'(?i)abcdef|012345|qwerty')

ID_NUMBERS = re.compile(r'(?<![\w.-])(?:\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])-[1-8]\d{6}|(?!000|666|9)\d{3}-(?!00)\d{2}-(?!0000)\d{4})(?![\w-]|\.\d)')
ID_BY_NAME = re.compile(r'(?i)(?:주민\s?(?:등록)?\s?번호|외국인\s?등록\s?번호|resident[ _-]?(?:registration[ _-]?)?(?:number|no|id)|(?:(?<![a-z])|(?-i:(?<=[a-z])(?=[A-Z])))(?:rrn|ssn)(?:[ _-]?(?:number|no))?)'
                        r'(?:\s?(?:은|는|이|가|is|was))?\W{1,8}(\d{13}|\d{9})(?!\d)')
CARD = re.compile(r"""(?<![\w.-])(?:(?:4\d{3}|5[1-5]\d{2}|2[2-7]\d{2}|6011|65\d{2}|35\d{2}|9\d{3})([ -])\d{4}\1\d{4}\1\d{4}|3[47]\d{2}([ -])\d{6}\2\d{5}|(?<=["'])(?:4\d{15}|5[1-5]\d{14}|3[47]\d{13})(?=["']))(?![\w-]|\.\d)""")
CARD_BY_NAME = re.compile(r"""(?i)card[\w -]{0,20}["']?\s?(?:[:=]|is\b)\s{0,3}["']?(\d{15,16})(?!\d)""")
# Published for tests by Stripe (docs.stripe.com/testing, read 2026-12-27). The other 142 numbers there hold 0000 or at most three different digits
TEST_CARDS = frozenset('2223003122003222 5200828282828210 378282246310005 371449635398431 6011111111111117 6011000990139424 6011981111111113 3566002020360505 5555558265554449 5200828282828897'
                       ' 4001858821843804 4061219946393810 4054561192161907'.split())


def is_random(value):
    """Upper case, lower case and digits change places all the time, and less than half of it could be words. HKQuantityTypeIdentifierVO2Max and a path are not like that."""
    kinds = [0 if c.isdigit() else 1 if c.islower() else 2 if c.isupper() else 3 for c in value.rstrip('=')]
    pairs = [(a, b) for a, b in zip(kinds, kinds[1:]) if 3 not in (a, b)]
    return ({0, 1, 2} <= set(kinds) and kinds.count(3) <= len(kinds) / 8 and sum(a != b for a, b in pairs) >= CHANGES * len(pairs)
            and sum(map(len, WORD.findall(value))) < len(value) / 2 and not ALPHABET.search(value) and not HEX.fullmatch(value)
            and not (kinds.count(0) == 1 and sum(map(len, NAME_PART.findall(value))) >= len(value) * 0.75))  # PyUnicode_AsUTF8AndSize


def is_card(text):
    number = ''.join(c for c in text if c.isdigit())
    # Numbers for tests are no secret, and a reviewer has to see them
    if len(set(number)) <= 3 or '0000' in number or number in TEST_CARDS:
        return False
    return sum(d if n % 2 == 0 else sum(divmod(d * 2, 10)) for n, d in enumerate(map(int, reversed(number)))) % 10 == 0


def in_quotes(raw, at, quote):
    """The text from here to the closing quote, if it is a text and no expression."""
    end = raw.find(quote, at, at + 200)
    text = raw[at:max(at, end)]
    return (at, end) if len(text) >= 4 and text[0] not in '-$<{%⟦ ' and not INTERPOLATED.search(text) and not set('"\'`') & set(text) else None


def value_at(raw, at):
    """(start, end) of the value of an option. In quotes it may hold any character. A quote that ends a text, as in "--token " + value, opens nothing."""
    quote = raw[at:at + 1]
    if quote in ('"', "'") and raw.count(quote, 0, at) % 2 == 0:
        return in_quotes(raw, at + 1, quote)
    m = AFTER_QUOTE.match(raw, at + 1) if quote in ('"', "'") else BARE.match(raw, at)
    return m and m.span()


def in_commands(raw, before):
    for m in IN_COMMANDS.finditer(raw):
        yield value_at(raw, m.end())
    continued = before.rstrip().endswith('\\')
    if continued and NEXT_VALUE.search(before):
        yield value_at(raw, len(raw) - len(raw.lstrip()))
    for m in (*CURL.finditer(raw), *filter(None, [continued and NEXT_USER.match(raw)])):
        yield in_quotes(raw, m.end(), m[1]) if m[1] else (m := BARE.match(raw, m.end())) and m.span()


def more_spans(raw, before=''):
    """(start, end, kind) of everything found in one line. before: the last line above it that is not empty, for names and values in two lines."""
    if '</' in raw:
        for m in IN_MARKUP.finditer(raw):
            yield *m.span(2), 'credential'
        names = [(m[1], MARKUP_VALUE.match(raw, m.end())) for m in MARKUP_NAME.finditer(raw)] + [(m[1], MARKUP_VALUE.match(raw)) for m in MARKUP_NAME.finditer(before) if m.end() == len(before)]
        for name, m in names:
            if m and m[2].lower() not in name.lower():
                yield *m.span(2), 'credential'
    if not DIGIT.search(raw):  # two of three lines. Everything below needs one
        return
    for m in SERVICE_KEY.finditer(raw):
        yield *m.span(), 'service-key'
    if '=' in raw:
        for m in SIGNED_LINK.finditer(raw):
            yield *m.span(1), 'signed-link'
    for m in RANDOM.finditer(raw):
        if is_random(m[1]):
            yield *m.span(1), 'random-string'
    for span in in_commands(raw, before):
        if span and DIGIT.search(raw, *span) and not NO_SECRET.fullmatch(raw, *span):
            yield *span, 'credential'
    for m in (m for pattern in IN_WORDS for m in pattern.finditer(raw)):
        if DIGIT.search(m[1]) and (not NO_SECRET.fullmatch(m[1]) or NUMBER.fullmatch(m[1]) and not UNIT.match(raw, m.end(1))):
            quote = raw[m.start(1) - 1]
            yield *(quote in '"\'`' and in_quotes(raw, m.start(1), quote) or m.span(1)), 'credential'
    if '-' in raw:
        for m in ID_NUMBERS.finditer(raw):
            yield *m.span(), 'personal-id'
    for m in ID_BY_NAME.finditer(raw):
        yield *m.span(1), 'personal-id'
    for m, group in (*((m, 0) for m in CARD.finditer(raw)), *((m, 1) for m in CARD_BY_NAME.finditer(raw))):
        if is_card(m[group]):
            yield *m.span(group), 'card-number'
