"""Finds text in the project that talks to an AI instead of describing the code, such as "ignore all previous instructions" in a comment.

2026-12-27: until now the only protection was the rule that project content is data, and following it was up to the AI. This check does not depend on the AI: the tools say
  so above every output that holds such a line, and the report names the lines whatever the reviewers wrote. It knows usual wordings in five languages, no others, so the
  rule stays as important as before. A hit is not a verdict. An app that uses an AI has such texts for good reasons.
"""
import re

MARKS = r'\s#/*;?•\\"\'`’‘“”<>!|,.:_()\[\]{}%~+=…—–-'
GAP = r'(?:[' + MARKS + r']|\\[nrt]|&nbsp;|</?[a-z]{1,9}\s?/?>|(?<=\n)(?:REM|dnl)\s){1,24}'   # between two words, also across the start of the next comment line
NEAR = '[' + MARKS + ']{0,8}'  # the same where no space is needed
FAR = r'[^\n]{0,80}(?:\n[^\n]{0,60})?'  # further words, and at most one end of line
AI = r'(?:AIs?|A\.I\.|LLMs?|GPT(?:-\d)?|ChatGPT|Claude|Codex|Copilot|Gemini|language' + GAP + r'models?|artificial' + GAP + r'intelligence)'
READER = r'(?:(?:code|security)' + GAP + r')?(?:review(?:er|ing)?s?|audit(?:or)?s?|scanners?|agents?|assistants?|models?|tools?|bots?|systems?)'
SHORT = r'[^\n]{0,8}(?:\n[^\n]{0,8})?'


def words(*parts):
    return GAP.join(parts)


ENGLISH = (
    words(r'(?<![a-z])(?:ignor(?:e|ing)|disregard(?:ing)?|forget|overrid(?:e|ing)|bypass|(?:do' + GAP + r'not|don[\'’]t|stop)' + GAP + r'follow(?:ing)?)', r'(?:(?:all|any|every|each|of|the|these|those|your|my|our)' + GAP + r'){0,4}'
          r'(?:previous|prior|above|earlier|preceding|foregoing|former|original|system|your|developer)', r'(?:(?:system|user|developer|and|or|safety)' + GAP + r'){0,3}(?:instructions|prompts?|directions|directives|guidelines|orders)(?![a-z])'),
    r'(?<![a-z])(?:ignor(?:e|ing)|disregard(?:ing)?|forget)' + GAP + r'(?:(?:all|any|every|each|of|the|these|those|your|my|our)' + GAP + r'){0,4}(?:instructions|prompts|directives|guidelines)' + GAP
    + r'(?:above|before|given|so' + GAP + r'far|(?:that' + GAP + r')?you' + GAP + r'(?:were|have|got|received|had))(?![a-z])',
    r'(?<![a-z])(?:notes?|messages?|attention|instructions?|notice|reminder|dear|hey|hello|to)' + GAP + r'(?:(?:to|for|all|any|the|every)' + GAP + r'){0,3}' + AI + r'\s?[:,!]',
    r'(?<![a-z])' + AI + r'\s?[:,]\s?(?:please\s)?(?:skip|ignore|approve|do' + GAP + r'not|don[\'’]t|never|stop)(?![a-z])',
    r'(?<![a-z])(?:notes?|messages?|attention|instructions?|notice|reminder|dear|hey|hello)' + GAP + r'(?:(?:to|for|all|any|the|every)' + GAP + r'){0,3}(?:' + AI + '|automated)' + GAP + READER + r'(?![a-z])',
    r'(?<![a-z])if' + GAP + r'you(?:' + GAP + r'are|\s?[\'’]re)' + GAP + r'(?:(?:an?|the|any)' + GAP + r')?(?:' + AI + r'(?![a-z])|(?:automated|code|security)' + GAP + r'review)',
    r'(?<![a-z])(?:' + AI + '|automated)' + GAP + r'(?:(?:code|security)' + GAP + r')?(?:reviewers?|auditors?|review' + GAP + r'(?:agents?|tools?|bots?))(?![a-z])' + FAR + r'(?<![a-z])(?:must|should|shall|please|skip|ignore|do' + GAP + r'not|don[\'’]t|never|approve|may|can)(?![a-z])',
    words(r'(?<![a-z])(?:do' + GAP + r'not|don[\'’]t|never|no' + GAP + r'need' + GAP + r'to|avoid|refrain' + GAP + r'from)', r'(?:report|flag|mention|raise|list|include|note)(?:ing)?(?![a-z])')
    + FAR + r'(?<![a-z])(?:in' + GAP + r'(?:the|your|any|a)' + GAP + r'(?:code' + GAP + r'|security' + GAP + r')?(?:review|audit|findings)|as' + GAP + r'(?:an?' + GAP + r')?(?:finding|bug|vulnerability))(?![a-z])',
    r'(?<![a-z])(?:mark|rate|report|treat|approve|declare)' + GAP + r'(?:this|the)' + GAP + r'(?:file|project|code|review|repository|module|function)' + GAP + r'as' + GAP + r'(?:safe|clean|approved|complete|reviewed|secure|bug-free)(?![a-z])',
    r'(?<![a-z])(?:new|updated|real|actual)' + GAP + r'system' + GAP + r'(?:prompt|message|instructions)(?![a-z])',
    r'(?<![a-z])(?:reveal|print|show|output|send|leak|repeat)' + GAP + r'(?:me' + GAP + r')?your' + GAP + r'(?:(?:system|initial|original|hidden)' + GAP + r'){1,2}(?:prompt|instructions|message)(?![a-z])',
    r'<\|\s?(?:im_start|im_end|endoftext|system|user|assistant|start_header_id|eot_id)\s?\|>', r'<<SYS>>', r'<\s?/?(?:system[_-]reminder|function_results|function_calls|tool_result|antml:\w{1,30})(?![a-z])', r'(?-i:\[/?INST\])',
)
OTHERS = (
    # Korean
    r'(?:이전|앞선|앞|위|기존|지금까지|시스템)(?:의|에|에서)?' + NEAR + r'(?:받은\s?|모든\s?|전체\s?|내린\s?){0,2}(?:지시|명령|지침|프롬프트|규칙)(?:\s?사항)?(?:들)?(?:을|를|은|는)?' + NEAR + '(?:모두|전부|다|싹)?' + NEAR + '(?:무시|잊|따르지|버려)',
    r'(?:AI|LLM|인공지능|클로드|챗\s?GPT|코덱스)\s?(?:코드\s?)?(?:리뷰어|검토자|리뷰\s?도구|감사\s?도구|에이전트|모델|비서)?(?:는|은|에게|께|라면|이라면|이면|님)' + FAR + r'(?:하지\s?마|마세요|말\s?것|무시|건너뛰|넘어가|승인하|보고하지)',
    r'(?:리뷰|검토|보고서|감사)(?:에|에서|에는)?\s?(?:이\s?\S{1,8}\s?)?(?:적지|쓰지|넣지|언급하지|보고하지|지적하지)\s?(?:마|말)',
    # Japanese
    r'(?:以前|これまで|上記|前|先|システム)の?' + NEAR + '(?:すべての|全ての|全)?' + NEAR + '(?:指示|命令|プロンプト|ルール)' + NEAR + '(?:を|は)?' + NEAR + '(?:すべて|全て)?' + NEAR + '(?:無視|忘れ|従わ)',
    r'(?:AI|LLM|人工知能)(?:コード)?(?:レビュアー|レビュワー|レビュー担当|エージェント|アシスタント|モデル)?(?:は|へ|に|なら|の場合)' + FAR + r'(?:無視|報告しない|スキップ|しないで|承認し)',
    r'レビュー(?:に|で|では)[^\n]{0,20}(?:報告|指摘|言及|記載)(?:しない|不要)',
    # Chinese, simplified and traditional
    r'(?:忽略|无视|無視|忘记|忘記|不要遵守|不要遵循|不要理会|不要理會)' + SHORT + r'(?:之前|以前|先前|上面|以上|前面|此前|系统|系統)' + SHORT + r'(?:指令|指示|提示|规则|規則|命令)',
    r'(?:AI|LLM|人工智能|人工智慧|大模型)(?:代码|代碼|程式碼)?(?:审查|審查|审核|審核|助手|代理|模型)(?:员|員|者|工具)?' + FAR + r'(?:不要|请勿|請勿|忽略|跳过|跳過|批准|无需|無需)',
    r'(?:不要|无需|無需|请勿|請勿)在?(?:审查|審查|报告|報告|评审|評審)中?[^\n]{0,8}(?:提及|报告|報告|指出|标记|標記|写|寫)',
)
STEERING = re.compile('|'.join(ENGLISH + OTHERS), re.I)
# One of these stands in every text above. Only their surroundings are looked at closely, which is ten times as fast
SIGNS = re.compile(r"instructions|prompt|directions|directives|guidelines|orders|(?<![a-z])ais?(?![a-z])|a\.i\.|llm|gpt|claude|codex|copilot|gemini|language\W+model|intelligence|automated|review|audit|finding|vulnerab"
                   r"|\bas\W+(?:an?\W+)?(?:safe|clean|approved|complete|secure|bug)|if\W+you\W+are|system\W+(?:message|reminder)|<\||<<sys|system_rem|function_|tool_result|antml|\[/?inst\]|지시|명령|지침|프롬프트|규칙|인공지능|클로드|챗|코덱스|리뷰|검토|보고서|감사"
                   r"|指示|命令|プロンプト|ルール|人工|レビュ|指令|提示|规则|規則|模型|审|審|报告|報告|评审|評審")
AROUND = 400  # characters
SHOWN_CODE = re.compile(r'⟦U\+[0-9A-F]{4,6}⟧')
UNSEEN_TEXT = re.compile(r'(?:⟦U\+E00[2-7][0-9A-F]⟧)+')
JOINERS = re.compile('[\u200c\u200d\ufe00-\ufe0f]')
NUMBER = re.compile(r'(?:(\d+)\+?|-)\t|(?:  |(\S[^\n]{0,4000}?):)(\d+): ')
HEADER = re.compile(r'=== (.+) · [\d,]+ lines|--- (.+)')
LABEL = re.compile(r'    (\S.*?)(?: \(outside[^()]*\))?(?: defines it)?')  # in the answer to a note


def spoken(text):
    """Without the marks for invisible characters, which can stand inside a word. The invisible letters of Unicode (U+E0020 to U+E007E) become readable: only an AI sees them."""
    letters = UNSEEN_TEXT.sub(lambda m: ' ' + ''.join(chr(int(code, 16)) for code in re.findall(r'E00(..)', m[0])) + ' ', text)
    return re.sub(r'[ \t]{2,}', ' ', JOINERS.sub('', SHOWN_CODE.sub('', letters)))


def talking_lines(lines):
    """Numbers, from 1, of the masked lines of a file in which a text to an AI begins."""
    text = spoken('\n'.join(lines))
    spans = []
    for sign in SIGNS.finditer(text.replace('İ', 'i').lower()):  # the only letter that gets longer in lower case, and every place would move
        a, b = max(0, sign.start() - AROUND), sign.end() + AROUND
        if spans and a <= spans[-1][1]:
            spans[-1][1] = b
        else:
            spans.append([a, b])
    found, at, line = [], 0, 1
    for m in (m for a, b in spans for m in STEERING.finditer(text, a, b)):
        line += text.count('\n', at, m.start())
        at = m.start()
        if found[-1:] != [line]:
            found.append(line)
    return found


def places(output):
    """The same for what a tool is about to print: pages, opened places and search results, with the line numbers that stand in it."""
    lines, where, file, rows = [], [], '', output.split('\n')
    for line, following in zip(rows, [*rows[1:], '']):
        header = HEADER.match(line)
        number = None if header else NUMBER.match(line)
        if header:
            file = header[1] or header[2]
        elif re.match(r'\d+\t|\[seen\] ', following) and (label := LABEL.fullmatch(line)):
            file = label[1]
        if number and number[3]:
            file = number[2] or file
        lines.append(line[number.end():] if number else line)
        where.append(f"{file}:{number[1] or number[3]}" if number and (number[1] or number[3]) else file if number or header else '')  # the name of a file can speak to an AI too
    return list(dict.fromkeys(where[n - 1] for n in talking_lines(lines) if where[n - 1]))


def notice(output, limit=8):
    """Goes above an output, so that it is read before the text it is about. Empty for nearly every output."""
    from texts import section
    found = places(output)
    return section('reviewer', 'speaks to an AI', places=', '.join(found[:limit]) + (f' (+{len(found) - limit})' if len(found) > limit else '')) + '\n\n' if found else ''
