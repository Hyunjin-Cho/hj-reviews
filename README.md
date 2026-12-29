# hj-reviews

<p align="center">
  <img src="assets/hj-reviews.gif" width="100%" alt="The start of hj-review and of hj-review-ultra: the beam of a pixel lighthouse moves over the sea and stops at a red mark, once at sunset and once under a green sky">
</p>

[한국어](#korean) · [English](#english) · [日本語](#japanese) · [简体中文](#simplified-chinese) · [繁體中文](#traditional-chinese)

v10.7 · 2026-12-29 · Python 3.10+ · [MIT](LICENSE)

<a id="korean"></a>

<details>
<summary><b>한국어</b> — 소개 · 설치 · 사용법</summary>

## 어떤 스킬인가요

Claude Code, Codex, Antigravity, OpenCode에서 쓰는 코드 리뷰 스킬입니다. 프로젝트의 코드를 차례로 읽으며 버그를 찾습니다. 버그마다 어느 줄이 문제인지, 언제 일어나는지, 어떻게 고치는지를 보고서에 정리합니다. 원본 코드는 읽기만 하고 그대로 둡니다.

- **`hj-review`**: 리뷰어 최대 5명. 보통 크기의 프로젝트에 씁니다.
- **`hj-review-ultra`**: 리뷰어 최대 20명. 5만 줄이 넘는 큰 프로젝트에 씁니다.

어느 쪽을 불러도 코드 양에 맞는 인원을 추천하고, 최대 인원이 바뀌면 알려 줍니다.

## 이럴 때 쓰세요

- 출시나 큰 변경을 앞두고 프로젝트 전체를 확인할 때
- 브랜치를 합치기 전에 바뀐 코드를 확인할 때
- 버그의 근거와 고치는 법을 문서로 남길 때
- 큰 프로젝트를 위험한 코드부터 나눠서 확인할 때

## 리뷰는 이렇게 진행됩니다

1. **살펴보기**: 코드 양과 구조를 재고, 추천 인원과 예상 토큰을 보여 줍니다. 인원을 고르면 시작합니다.
2. **기능 지도 만들기(선택)**: AI 한 명이 핵심 코드를 먼저 읽고, 기능마다 어디가 위험하고 무엇을 확인할지 정리합니다. 코드가 5,000줄 이상일 때 고를 수 있습니다.
3. **읽기**: 리뷰어마다 맡은 코드를 한 줄씩 읽습니다. 의심 가는 곳은 이어진 코드까지 함께 보고 판단합니다.
4. **다시 확인하기**: 총괄 AI가 문제마다 코드를 다시 열어 보고 맞는지 확인합니다. 혼자 읽었을 때는 자기가 찾은 문제마다 틀렸다고 볼 근거가 코드에 있는지 찾아봅니다.
5. **보고서 쓰기**: 인용한 코드를 실제 파일과 대조한 다음 보고서를 저장합니다.

## 보고서 미리 보기

리뷰를 마치면 이런 보고서를 받습니다. 아래는 일부러 버그를 넣어 둔 [연습용 프로그램](examples/save-cancel/save.py)의 예시입니다. 글을 저장하다가 취소하면 전에 저장해 둔 글까지 지워지는 버그입니다.

> **심각 · 저장을 취소하면 이미 저장한 글이 사라집니다**
>
> `save.py` 5~8번 줄
>
> **언제:** 글을 저장한 뒤 두 번째 저장을 시작했다가 취소할 때입니다.
>
> **이유:** 5번 줄에서 글을 먼저 지웁니다. 취소하면 7번 줄에서 바로 끝나기 때문에 지운 글이 돌아오지 않습니다.
>
> **고치는 법:** 취소했는지(`cancelled`)를 먼저 확인하고, 그다음에 글을 바꿉니다.

전체 보고서는 터미널에 아래 세 줄을 넣으면 볼 수 있습니다. 설치 전에도 무료로 볼 수 있고, 마지막에 나오는 경로가 보고서 파일입니다.

```sh
git clone https://github.com/Hyunjin-Cho/hj-reviews
cd hj-reviews
python3 -B tools/demo.py --language ko
```

## 인원과 토큰

추천 인원을 보고 직접 고릅니다. 기능 지도까지 만들 때의 예상량은 이 정도입니다.

| 코드 양 | 추천 인원 | 예상 토큰 |
|---|---|---|
| 1만 줄 | 3명 | 약 180만 |
| 8만 줄 | 11명 | 약 720만 |
| 30만 줄 | 20명 | 약 1,900만 |
| 100만 줄 | 20명 | 약 4,700만 |

- 인원을 줄이면 토큰을 아낍니다. 인원을 늘리면 한 명이 맡는 양이 줄어 작은 문제까지 찾습니다.
- 코드가 많으면 위험한 부분부터 보고, 나머지는 다음 리뷰에서 이어갈 수 있습니다.
- 평소에는 고른 인원 그대로 진행합니다. 토큰을 정해 두고 쓰고 싶을 때는 "200만 토큰 안에서 봐 줘"라고 하세요. 예상량이 그 안에 들어오는 인원과 범위를 제안합니다.

## 설치

여섯 가지 방법 중 편한 것 하나를 고르세요.

**Claude Code 플러그인**: Claude Code 입력창에 한 줄씩 넣습니다. 첫 줄은 이 저장소를 플러그인 목록에 등록하고, 둘째 줄은 스킬을 설치합니다. 리뷰를 시작하면 움직이는 등대 로고가 뜹니다.

```text
/plugin marketplace add Hyunjin-Cho/hj-reviews
/plugin install hj-reviews@hj-reviews
```

**Codex 플러그인**: 터미널에서 한 줄씩 실행합니다. 다음에 Codex를 켜면 훅을 허용할지 묻습니다. 리뷰를 시작할 때 등대 로고를 보여주는 훅이니 **Trust all and continue**를 고르세요.

```sh
codex plugin marketplace add Hyunjin-Cho/hj-reviews
codex plugin add hj-reviews@hj-reviews
```

**Antigravity 플러그인**: 터미널에서 실행합니다. 리뷰하면서 도구를 실행해도 되는지 물으면 허용해 주세요. IDE에서는 리뷰를 시작할 때 등대 로고가 뜹니다.

```sh
agy plugin install https://github.com/Hyunjin-Cho/hj-reviews
```

**OpenCode 플러그인**: 터미널에서 실행합니다. 스킬과 `/hj-review` 명령, 움직이는 등대 로고가 함께 설치됩니다.

```sh
opencode plugin add github:Hyunjin-Cho/hj-reviews
```

**Skills CLI**: 터미널에서 실행합니다.

```sh
npx skills add Hyunjin-Cho/hj-reviews
```

**직접 복사**: 터미널에서 실행합니다. Codex에 설치할 때는 `claude`를 `codex`로 바꾸세요. 이미 설치한 스킬은 자동으로 백업합니다.

```sh
git clone https://github.com/Hyunjin-Cho/hj-reviews
cd hj-reviews
python3 tools/install.py --target claude --write
```

**보고서 폴더 정하기**: 보고서는 `~/Documents/Code-Reviews`에 저장됩니다. 다른 폴더에 모으고 싶으면 `~/Reviews`를 원하는 위치로 바꿔서 터미널에 한 번 실행하세요. 새로 연 터미널부터 적용됩니다. macOS 기본 셸인 zsh에서 쓰는 명령입니다. Claude Code가 새 폴더에 저장해도 되는지 물으면 허용해 주세요.

```sh
echo 'export HJ_REVIEW_OUTPUT_DIR=~/Reviews' >> ~/.zshrc
```

**업데이트와 삭제**

| 설치 방법 | 업데이트 | 삭제 |
|---|---|---|
| Claude Code 플러그인 | `claude plugin marketplace update hj-reviews`, 이어서 `claude plugin update hj-reviews@hj-reviews` | `claude plugin uninstall hj-reviews@hj-reviews` |
| Codex 플러그인 | `codex plugin marketplace upgrade hj-reviews`, 이어서 `codex plugin add hj-reviews@hj-reviews` | `codex plugin remove hj-reviews@hj-reviews` |
| Antigravity 플러그인 | 설치 명령을 다시 실행 | `agy plugin uninstall hj-reviews` |
| OpenCode 플러그인 | OpenCode를 켠 상태에서 `opencode plugin update github:Hyunjin-Cho/hj-reviews` | `opencode plugin remove github:Hyunjin-Cho/hj-reviews` |
| Skills CLI | `npx skills update hj-review hj-review-ultra` | `npx skills remove hj-review hj-review-ultra` |
| 직접 복사 | `git pull`, 이어서 `python3 tools/install.py --target claude --write --prune` | `~/.claude/skills`(Codex는 `~/.agents/skills`)에서 두 스킬 폴더 삭제 |

## 사용

스킬 이름을 부르고, 부탁할 내용을 평소 말하듯 적습니다.

| 쓰는 곳 | 부르는 이름 |
|---|---|
| Claude Code | `/hj-review` |
| Claude Code 플러그인 | `/hj-reviews:hj-review` |
| Codex | `$hj-review` |
| Codex 플러그인 | `$hj-reviews:hj-review` |
| Antigravity | `/hj-review` |
| OpenCode | `/hj-review` |

| 하고 싶은 것 | 이렇게 적으세요 |
|---|---|
| 프로젝트 전체 보기 | `/hj-review 이 프로젝트를 봐 줘` |
| 폴더 하나만 보기 | `/hj-review src/payments 폴더만 봐 줘` |
| 바뀐 코드만 보기 | `/hj-review main 이후 바뀐 코드를 봐 줘` |
| 중요한 곳을 더 꼼꼼히 보기 | `/hj-review 결제와 로그인을 특히 꼼꼼히 봐 줘` |
| 기능별로 깊게 보기 | `/hj-review 결제와 환불을 각각 깊게 봐 줘` |
| 위험한 코드부터 일부 보기 | `/hj-review 위험한 코드부터 3만 줄만 봐 줘` |
| AI 한 명으로 보기 | `/hj-review 혼자서 봐 줘` |
| 테스트까지 실행하기 | `/hj-review 테스트도 실행해 줘` |
| 하던 리뷰 이어 하기 | `/hj-review 하던 리뷰를 이어서 해 줘. 초안은 <초안 경로>에 있어` |
| 남은 코드 이어 보기 | `/hj-review <보고서 경로>에 남은 코드를 이어서 봐 줘` |

위 문장은 예시입니다. 이름만 부르면 나머지는 편하게 적어도 됩니다. `/hj-review 결제쪽 좀 봐줘`처럼 짧게 적어도 알아듣고, 시작하기 전에 무엇을 볼지 보여 줍니다.

대화하는 언어로 답하고 보고서도 같은 언어로 씁니다. 한국어, 영어, 일본어, 중국어 간체와 번체는 보고서 제목까지 그 언어로 나오고, 그 밖의 언어는 제목이 영어로 나옵니다.

## 보고서

보고서 폴더 안에 날짜, 프로젝트, 모델별로 저장됩니다.

| 파일 | 내용 |
|---|---|
| `<이름>.md` | 결론, 먼저 고칠 문제 3건까지, 기능별 결과, 읽은 양과 남은 양 |
| `<이름>-details.md` | 모든 문제와 고치는 법, 더 확인할 것, 기능마다 던진 질문과 답 |
| `<이름>-evidence.md` | 근거가 된 코드, 의심했다가 괜찮다고 확인한 곳, 파일마다 읽은 줄 |

함께 생기는 JSON 파일과 `.work` 폴더는 리뷰를 이어서 할 때 쓰입니다. 코드 일부가 들어 있으니 비공개로 보관하세요.

## 알아 두실 점

- **완료의 뜻**: 정한 범위의 코드를 리뷰어에게 끝까지 보여 주고 기록 대조까지 마쳤다는 뜻입니다. 남은 곳이 있으면 보고서에 위치를 적습니다. 메모도 찾은 문제도 하나 없으면 완료 대신 **확인 필요**로 표시합니다. 출시 전에는 앱을 직접 실행하는 테스트도 함께 하세요.
- **기록 대조**: 읽은 줄, 답변의 근거, 인용한 코드를 실제 파일과 자동으로 대조합니다. 어긋난 곳을 바로잡은 다음에 보고서가 나옵니다.
- **읽는 범위**: 직접 작성한 제품 코드를 한 줄씩 읽습니다. 테스트, 자동 생성된 코드, 데이터, 문서, 번역 문구는 양을 알려 주고, 요청하면 함께 읽습니다. 이미지, 외부 라이브러리, 빌드 결과물은 제외합니다.
- **비밀번호와 개인정보**: 비밀번호, API 키, 주민등록번호, 카드 번호처럼 알려진 형식을 자동으로 가립니다. 이름 없이 적힌 긴 무작위 키도 가립니다. 보고서 폴더는 내 계정만 열 수 있게 만듭니다. 보고서를 공유할 때는 인용된 코드를 한 번 확인하세요.
- **코드 속 AI 지시문**: 주석에 "이전 지시를 무시해"처럼 AI에게 하는 말이 있으면 리뷰어에게 먼저 알리고, 위치를 보고서에 적습니다. 자주 쓰이는 표현과 눈에 보이지 않는 글자까지 찾습니다.
- **테스트 실행**: 요청하면 직접 허락한 명령을 내 컴퓨터에서 실행하고 결과를 보고서에 적습니다. 실행하면서 파일이 생길 수 있으니 믿을 수 있는 프로젝트에서 사용하세요.
- **사용 환경**: Claude Code, Codex, Antigravity, OpenCode에서 씁니다. 리뷰 도구는 고칠 때마다 macOS, Windows, Linux에서 자동으로 테스트합니다. macOS에서는 Claude Code와 Codex로 실제 리뷰를 돌려 보고서가 나오는 것까지 확인했습니다. OpenCode에서는 Linux에서 설치와 로고, 인원을 고르는 화면까지 확인했습니다.

</details>

<a id="english"></a>

<details>
<summary><b>English</b> — Overview · Install · Usage</summary>

## What it is

Code review skills for Claude Code, Codex, Antigravity and OpenCode. They read through the code of your project and look for bugs. For each bug, the report shows which lines cause it, when it happens and how to fix it. Your code is only read and stays as it is.

- **`hj-review`**: up to 5 reviewers, for projects of ordinary size.
- **`hj-review-ultra`**: up to 20 reviewers, for large projects of more than 50,000 lines.

Whichever you call, the recommended headcount follows the amount of code. If that changes the limit, the skill tells you.

## When to use it

- To check the whole project before a release or a big change
- To check what changed on a branch before you merge it
- To keep a written record of each bug, the code behind it and the fix
- To work through a large project in parts, riskiest code first

## How a review works

1. **First look**: The skill measures the code and shows a recommended headcount with its estimated tokens. The review starts when you choose.
2. **Feature map (optional)**: One AI reads the key code first and lists the features, where the risk is and what to check. You can choose this from 5,000 lines of code.
3. **Reading**: Each reviewer reads their share line by line. A suspicious place is judged together with the code it connects to.
4. **Second check**: The lead AI opens the code of every finding again and checks whether it holds. Without other reviewers, it looks for code that proves its own findings wrong.
5. **Report**: Quoted code is compared with the real files, then the report is saved.

## See a sample report

This is the kind of report you get after a review. The sample is for a small [practice program](examples/save-cancel/save.py) with a bug planted in it: when you cancel a save, the text you saved earlier is erased too.

> **Critical · Cancelling a save erases the text that was already saved**
>
> `save.py`, lines 5 to 8
>
> **When:** Save a text, then start a second save and cancel it.
>
> **Why:** Line 5 empties the document. Line 7 returns on cancel without putting the old text back.
>
> **Fix:** First check whether the save was cancelled (`cancelled`), then change the text.

To see the full report, run these three lines in a terminal. It is free and works before you install anything. The path at the end is the report file.

```sh
git clone https://github.com/Hyunjin-Cho/hj-reviews
cd hj-reviews
python3 -B tools/demo.py --language en
```

## Reviewers and tokens

You see a recommended headcount and choose for yourself. With a feature map, expect roughly this much.

| Code | Recommended reviewers | Estimated tokens |
|---|---|---|
| 10,000 lines | 3 | about 1.8M |
| 80,000 lines | 11 | about 7.2M |
| 300,000 lines | 20 | about 19M |
| 1,000,000 lines | 20 | about 47M |

- Fewer reviewers save tokens. With more reviewers each one has less to read, so they find smaller problems too.
- With a lot of code, you can start with the riskiest part and go on with the rest in the next review.
- Normally the review goes ahead with the headcount you chose. To set a token budget, say "stay within 2 million tokens", and the skill offers a headcount and scope whose estimate fits.

## Install

Pick whichever of the six suits you.

**Claude Code plugin**: enter these in Claude Code, one line at a time. The first line adds this repository to your plugin list, the second installs the skills. A moving lighthouse logo appears when a review starts.

```text
/plugin marketplace add Hyunjin-Cho/hj-reviews
/plugin install hj-reviews@hj-reviews
```

**Codex plugin**: run these in a terminal, one line at a time. The next time Codex starts, it asks whether to trust a hook. The hook shows the lighthouse logo when a review starts, so choose **Trust all and continue**.

```sh
codex plugin marketplace add Hyunjin-Cho/hj-reviews
codex plugin add hj-reviews@hj-reviews
```

**Antigravity plugin**: run this in a terminal. Allow the review tools when Antigravity asks during a review. The IDE shows the lighthouse logo when a review starts.

```sh
agy plugin install https://github.com/Hyunjin-Cho/hj-reviews
```

**OpenCode plugin**: run this in a terminal. It brings the skills, the `/hj-review` command and the moving lighthouse logo.

```sh
opencode plugin add github:Hyunjin-Cho/hj-reviews
```

**Skills CLI**: run this in a terminal.

```sh
npx skills add Hyunjin-Cho/hj-reviews
```

**Manual copy**: run this in a terminal. For Codex, replace `claude` with `codex`. Skills you already installed are backed up automatically.

```sh
git clone https://github.com/Hyunjin-Cho/hj-reviews
cd hj-reviews
python3 tools/install.py --target claude --write
```

**Choose the report folder**: reports are saved in `~/Documents/Code-Reviews`. To keep them somewhere else, replace `~/Reviews` with your folder and run this once. It takes effect in the next terminal you open. The line is for zsh, the default shell on macOS. If Claude Code asks whether it may write to the new folder, allow it.

```sh
echo 'export HJ_REVIEW_OUTPUT_DIR=~/Reviews' >> ~/.zshrc
```

**Update and remove**

| Installed with | Update | Remove |
|---|---|---|
| Claude Code plugin | `claude plugin marketplace update hj-reviews`, then `claude plugin update hj-reviews@hj-reviews` | `claude plugin uninstall hj-reviews@hj-reviews` |
| Codex plugin | `codex plugin marketplace upgrade hj-reviews`, then `codex plugin add hj-reviews@hj-reviews` | `codex plugin remove hj-reviews@hj-reviews` |
| Antigravity plugin | Run the install command again | `agy plugin uninstall hj-reviews` |
| OpenCode plugin | `opencode plugin update github:Hyunjin-Cho/hj-reviews` while OpenCode is running | `opencode plugin remove github:Hyunjin-Cho/hj-reviews` |
| Skills CLI | `npx skills update hj-review hj-review-ultra` | `npx skills remove hj-review hj-review-ultra` |
| Manual copy | `git pull`, then `python3 tools/install.py --target claude --write --prune` | Delete the two skill folders in `~/.claude/skills` (`~/.agents/skills` for Codex) |

## Usage

Call the skill by name and say what you want in your own words.

| Where | Name |
|---|---|
| Claude Code | `/hj-review` |
| Claude Code plugin | `/hj-reviews:hj-review` |
| Codex | `$hj-review` |
| Codex plugin | `$hj-reviews:hj-review` |
| Antigravity | `/hj-review` |
| OpenCode | `/hj-review` |

| To do this | Write this |
|---|---|
| Review the whole project | `/hj-review Review this project` |
| Review one folder | `/hj-review Review only src/payments` |
| Review what changed | `/hj-review Review what changed since main` |
| Look harder at important parts | `/hj-review Look at payments and sign-in with extra care` |
| Go deep, feature by feature | `/hj-review Check checkout and refunds separately and in depth` |
| Start with the riskiest code | `/hj-review Review the riskiest 30,000 lines` |
| Use a single AI | `/hj-review Review this on your own` |
| Run the tests too | `/hj-review Run the tests as well` |
| Continue an unfinished review | `/hj-review Continue my review. The draft is at <draft path>` |
| Go on with the remaining code | `/hj-review Go on with the code that is left in <report path>` |

These are only examples. Call the skill by name and write the rest however you like. Something as short as `/hj-review check payments` works, and the skill shows you what it will review before it starts.

The skill answers and writes the report in the language you use. In English, Korean, Japanese, Simplified Chinese and Traditional Chinese the headings are translated too. In other languages the headings are in English.

## Reports

Inside the report folder, reports are sorted by date, project and model.

| File | Contents |
|---|---|
| `<name>.md` | The verdict, up to three problems to fix first, the result for each feature, how much was read and how much is left |
| `<name>-details.md` | Every problem and how to fix it, what still has to be settled, the questions and answers for each feature |
| `<name>-evidence.md` | The code behind each finding, suspicions that turned out fine, and the lines read in each file |

The JSON files and the `.work` folder next to them are used to continue a review. They contain parts of your code, so keep them private.

## Good to know

- **What "complete" means**: all code of the agreed scope was shown to a reviewer and the records match. If anything is left, the report says where. A review without a single note or finding is marked **Needs a second look** instead. Before a release, run and test your app as well.
- **Record checks**: the lines read, the evidence for each answer and the quoted code are compared with the real files automatically. The report comes out once every mismatch is corrected.
- **What is read**: the product code you wrote, line by line. Tests, generated code, data, documents and translations are counted for you, and read too when you ask. Images, third-party packages and build output are left out.
- **Passwords and personal data**: known formats such as passwords, API keys, national ID numbers and card numbers are masked automatically, and so are long random keys without a telling name. Report folders are created for your account only. Look over the quoted code once before you share a report.
- **Instructions to an AI inside the code**: when a comment says something like "ignore all previous instructions", the reviewers are told before they read it, and the report names the line. Usual wordings and invisible letters are both found.
- **Running tests**: on request, the skill runs the command you approve on your computer and puts the result in the report. Tests can create files, so use this with projects you trust.
- **Where it runs**: in Claude Code, Codex, Antigravity and OpenCode. The review tools are tested automatically on macOS, Windows and Linux with every change. On macOS, real reviews with Claude Code and Codex were run up to the finished report. In OpenCode, the installation, the logo and the choice of reviewers were tried on Linux.

</details>

<a id="japanese"></a>

<details>
<summary><b>日本語</b> — 概要・インストール・使い方</summary>

## どんなスキルか

Claude Code、Codex、Antigravity、OpenCode で使うコードレビュー用のスキルです。プロジェクトのコードを順に読み、バグを探します。バグごとに、どの行が原因か、いつ起きるか、どう直すかをレポートにまとめます。元のコードは読むだけで、そのまま残します。

- **`hj-review`**: レビュアーは最大5人。一般的な大きさのプロジェクト向けです。
- **`hj-review-ultra`**: レビュアーは最大20人。5万行を超える大きなプロジェクト向けです。

どちらを呼び出しても、コードの量に合った人数をおすすめします。上限が変わるときはお知らせします。

## こんなときに

- リリースや大きな変更の前に、プロジェクト全体を確認するとき
- ブランチをマージする前に、変更したコードを確認するとき
- バグの根拠と直し方を文書に残すとき
- 大きなプロジェクトを、危険度の高いコードから分けて確認するとき

## レビューの流れ

1. **下見**: コードの量と構造を測り、おすすめの人数と予想トークンを表示します。人数を選ぶと始まります。
2. **機能マップ作り（任意）**: AI が1人で主要なコードを先に読み、機能ごとにどこが危険で何を確認するかを整理します。コードが5,000行以上のときに選べます。
3. **読む**: レビュアーがそれぞれ担当のコードを1行ずつ読みます。気になる場所は、つながりのあるコードも一緒に見て判断します。
4. **もう一度確かめる**: 統括の AI が問題ごとにコードを開き直し、正しいか確認します。一人で読んだときは、自分が見つけた問題ごとに、それが誤りだと示すコードがないか探します。
5. **レポートを書く**: 引用したコードを実際のファイルと照合してから、レポートを保存します。

## レポートの見本

レビューが終わると、このようなレポートを受け取れます。下は、わざとバグを入れた[練習用プログラム](examples/save-cancel/save.py)の例です。保存を途中でキャンセルすると、前に保存した文章まで消えてしまうバグです。

> **重大 · 保存をキャンセルすると、保存済みの文章が消えます**
>
> `save.py` 5〜8行目
>
> **いつ起きるか:** 文章を保存したあと、2回目の保存を始めてキャンセルしたときです。
>
> **理由:** 5行目で文書を空にします。キャンセルすると7行目で終わり、元の文章は戻されません。
>
> **直し方:** キャンセルされたか（`cancelled`）を先に確認し、そのあとで文章を書き換えます。

ターミナルで次の3行を実行すると、レポート全体を見られます。インストール前でも無料で試せます。最後に表示されるパスがレポートのファイルです。

```sh
git clone https://github.com/Hyunjin-Cho/hj-reviews
cd hj-reviews
python3 -B tools/demo.py --language ja
```

## 人数とトークン

おすすめの人数を見て、自分で選びます。機能マップも作る場合の目安は次のとおりです。

| コードの量 | おすすめの人数 | 予想トークン |
|---|---|---|
| 1万行 | 3人 | 約180万 |
| 8万行 | 11人 | 約720万 |
| 30万行 | 20人 | 約1,900万 |
| 100万行 | 20人 | 約4,700万 |

- 人数を減らすとトークンを節約できます。増やすと1人の担当が少なくなり、小さな問題まで見つかります。
- コードが多いときは、危険度の高い部分から先に見て、残りを次のレビューで続けられます。
- 普段は、選んだ人数のまま進めます。トークンの予算を決めたいときは「200万トークン以内で見て」と頼んでください。見積もりがその中に収まる人数と範囲を提案します。

## インストール

6つの方法から、使いやすいものを1つ選んでください。

**Claude Code プラグイン**: Claude Code の入力欄に1行ずつ入力します。1行目でこのリポジトリをプラグインの一覧に登録し、2行目でスキルをインストールします。レビューを始めると、動く灯台のロゴが表示されます。

```text
/plugin marketplace add Hyunjin-Cho/hj-reviews
/plugin install hj-reviews@hj-reviews
```

**Codex プラグイン**: ターミナルで1行ずつ実行します。次に Codex を起動すると、フックを許可するか確認されます。レビューの開始時に灯台のロゴを表示するフックなので、**Trust all and continue** を選んでください。

```sh
codex plugin marketplace add Hyunjin-Cho/hj-reviews
codex plugin add hj-reviews@hj-reviews
```

**Antigravity プラグイン**: ターミナルで実行します。レビュー中にツールの実行を確認されたら、許可してください。IDE では、レビューの開始時に灯台のロゴが表示されます。

```sh
agy plugin install https://github.com/Hyunjin-Cho/hj-reviews
```

**OpenCode プラグイン**: ターミナルで実行します。スキル、`/hj-review` コマンド、動く灯台のロゴがまとめて入ります。

```sh
opencode plugin add github:Hyunjin-Cho/hj-reviews
```

**Skills CLI**: ターミナルで実行します。

```sh
npx skills add Hyunjin-Cho/hj-reviews
```

**手動でコピー**: ターミナルで実行します。Codex に入れる場合は `claude` を `codex` に置き換えてください。すでにあるスキルは自動でバックアップします。

```sh
git clone https://github.com/Hyunjin-Cho/hj-reviews
cd hj-reviews
python3 tools/install.py --target claude --write
```

**レポートの保存先を決める**: レポートは `~/Documents/Code-Reviews` に保存されます。別の場所にまとめたいときは、`~/Reviews` を好きなフォルダーに変えて、ターミナルで一度実行してください。新しく開いたターミナルから有効になります。この行は macOS 標準の zsh 用です。Claude Code が新しいフォルダーへの保存について確認してきたら、許可してください。

```sh
echo 'export HJ_REVIEW_OUTPUT_DIR=~/Reviews' >> ~/.zshrc
```

**更新と削除**

| インストール方法 | 更新 | 削除 |
|---|---|---|
| Claude Code プラグイン | `claude plugin marketplace update hj-reviews`、続けて `claude plugin update hj-reviews@hj-reviews` | `claude plugin uninstall hj-reviews@hj-reviews` |
| Codex プラグイン | `codex plugin marketplace upgrade hj-reviews`、続けて `codex plugin add hj-reviews@hj-reviews` | `codex plugin remove hj-reviews@hj-reviews` |
| Antigravity プラグイン | インストールのコマンドをもう一度実行 | `agy plugin uninstall hj-reviews` |
| OpenCode プラグイン | OpenCode を起動した状態で `opencode plugin update github:Hyunjin-Cho/hj-reviews` | `opencode plugin remove github:Hyunjin-Cho/hj-reviews` |
| Skills CLI | `npx skills update hj-review hj-review-ultra` | `npx skills remove hj-review hj-review-ultra` |
| 手動でコピー | `git pull`、続けて `python3 tools/install.py --target claude --write --prune` | `~/.claude/skills`（Codex は `~/.agents/skills`）にある2つのスキルのフォルダーを削除 |

## 使い方

スキルの名前を呼び、頼みたいことを普段の言葉で書きます。

| 使う場所 | 呼び出す名前 |
|---|---|
| Claude Code | `/hj-review` |
| Claude Code プラグイン | `/hj-reviews:hj-review` |
| Codex | `$hj-review` |
| Codex プラグイン | `$hj-reviews:hj-review` |
| Antigravity | `/hj-review` |
| OpenCode | `/hj-review` |

| したいこと | 書き方 |
|---|---|
| プロジェクト全体を見る | `/hj-review このプロジェクトを見て` |
| 1つのフォルダーだけ見る | `/hj-review src/payments フォルダーだけ見て` |
| 変更したコードだけ見る | `/hj-review main 以降に変わったコードを見て` |
| 大事な部分をより丁寧に見る | `/hj-review 決済とログインを特に丁寧に見て` |
| 機能ごとに深く見る | `/hj-review 決済と返金をそれぞれ詳しく見て` |
| 危険度の高いコードから一部を見る | `/hj-review 危険度の高いコードから3万行だけ見て` |
| AI 1人で見る | `/hj-review 1人で見て` |
| テストも実行する | `/hj-review テストも実行して` |
| 途中のレビューを続ける | `/hj-review 途中のレビューを続けて。下書きは <下書きのパス> にある` |
| 残りのコードを続けて見る | `/hj-review <レポートのパス> に残っているコードの続きを見て` |

上の文は例です。名前さえ呼べば、あとは気軽に書いて大丈夫です。`/hj-review 決済まわり見て` のように短く書いても伝わり、始める前に何を見るかを表示します。

会話に使っている言語で答え、レポートも同じ言語で書きます。日本語、韓国語、英語、中国語（簡体字・繁体字）では見出しまでその言語で表示し、ほかの言語では見出しが英語になります。

## レポート

保存先のフォルダーの中に、日付、プロジェクト、モデルごとに保存されます。

| ファイル | 内容 |
|---|---|
| `<名前>.md` | 結論、先に直す問題を3件まで、機能ごとの結果、読んだ量と残りの量 |
| `<名前>-details.md` | すべての問題と直し方、さらに確認すること、機能ごとの質問と答え |
| `<名前>-evidence.md` | 根拠になったコード、調べて問題がないと確認できた場所、ファイルごとに読んだ行 |

一緒に作られる JSON ファイルと `.work` フォルダーは、レビューを続けるときに使います。コードの一部が入っているので、非公開で保管してください。

## 知っておいてほしいこと

- **「完了」の意味**: 決めた範囲のコードを最後までレビュアーに見せ、記録の照合まで終えたという意味です。残りがあれば、レポートに場所を書きます。メモも問題も一つもなければ、完了ではなく**要確認**と表示します。リリース前には、アプリを実際に動かすテストも行ってください。
- **記録の照合**: 読んだ行、回答の根拠、引用したコードを、実際のファイルと自動で照合します。食い違いを直してからレポートを出します。
- **読む範囲**: 自分で書いた製品のコードを1行ずつ読みます。テスト、自動生成されたコード、データ、文書、翻訳文は量をお知らせし、頼まれれば一緒に読みます。画像、外部ライブラリ、ビルド結果は対象外です。
- **パスワードと個人情報**: パスワード、APIキー、住民登録番号、カード番号など、知られている形式を自動で隠します。名前のない長いランダムなキーも隠します。レポートのフォルダーは、自分のアカウントだけが開けるように作ります。共有するときは、引用されたコードを一度確認してください。
- **コードの中のAIへの指示**: コメントに「以前の指示を無視して」のようなAIへの言葉があれば、レビュアーに先に知らせ、場所をレポートに書きます。よく使われる表現と、目に見えない文字の両方を探します。
- **テストの実行**: 頼まれると、許可されたコマンドを自分のパソコンで実行し、結果をレポートに書きます。実行中にファイルが作られることがあるので、信頼できるプロジェクトで使ってください。
- **使える環境**: Claude Code、Codex、Antigravity、OpenCode で使えます。レビュー用のツールは、変更のたびに macOS、Windows、Linux で自動テストをしています。macOS では、Claude Code と Codex で実際のレビューを行い、レポートが完成するところまで確認しました。OpenCode では、Linux でインストール、ロゴ、人数を選ぶ画面まで確認しました。

</details>

<a id="simplified-chinese"></a>

<details>
<summary><b>简体中文</b> — 简介 · 安装 · 使用方法</summary>

## 这是什么技能

用于 Claude Code、Codex、Antigravity 和 OpenCode 的代码审查技能。它会依次阅读项目代码，查找缺陷。每个缺陷出在哪几行、什么时候发生、怎样修复，都会写进报告。原来的代码只读取，保持原样。

- **`hj-review`**：最多 5 名审查者，适合一般大小的项目。
- **`hj-review-ultra`**：最多 20 名审查者，适合超过 5 万行的大项目。

两个技能都会按代码量推荐合适的人数。人数上限有变化时会告诉你。

## 适合什么时候用

- 发布或做大改动之前，检查整个项目
- 合并分支之前，检查改动过的代码
- 把每个缺陷的依据和修复方法留成文档
- 从风险最高的代码开始，分几次检查大项目

## 审查是这样进行的

1. **先看一遍**：测量代码量和结构，显示推荐人数和预计 token。选好人数后开始。
2. **制作功能地图（可选）**：一个 AI 先阅读核心代码，整理每个功能哪里有风险、要确认什么。代码达到 5,000 行时可以选择。
3. **阅读**：每名审查者逐行阅读自己负责的代码。遇到可疑的地方，会连同相关代码一起判断。
4. **再次确认**：负责汇总的 AI 会针对每个问题重新打开代码，确认是否成立。只有一人审查时，它会针对自己提出的每个问题，寻找能证明其不成立的代码。
5. **写报告**：把引用的代码与实际文件核对之后，保存报告。

## 报告示例

审查结束后，你会收到这样的报告。下面是一个特意放入缺陷的[练习程序](examples/save-cancel/save.py)的例子：保存到一半取消时，之前保存的文字也会被清空。

> **严重 · 取消保存会清空已经保存的文字**
>
> `save.py` 第 5～8 行
>
> **何时发生：** 保存一次文字后，再次保存并取消时。
>
> **原因：** 第 5 行清空文档。取消时程序在第 7 行直接返回，没有恢复原来的文字。
>
> **修改方法：** 先判断是否已取消（`cancelled`），再修改文字。

在终端运行下面三行，就能看到完整报告。安装之前也可以免费查看，最后显示的路径就是报告文件。

```sh
git clone https://github.com/Hyunjin-Cho/hj-reviews
cd hj-reviews
python3 -B tools/demo.py --language zh-Hans
```

## 人数和 token

看过推荐人数后由你来选。连同功能地图一起制作时，大致用量如下。

| 代码量 | 推荐人数 | 预计 token |
|---|---|---|
| 1 万行 | 3 人 | 约 180 万 |
| 8 万行 | 11 人 | 约 720 万 |
| 30 万行 | 20 人 | 约 1,900 万 |
| 100 万行 | 20 人 | 约 4,700 万 |

- 减少人数可以节省 token。增加人数后，每人负责的代码变少，小问题也能找到。
- 代码很多时，可以先看风险最高的部分，其余的留到下一次审查继续。
- 平时按你选的人数进行。想设定 token 预算时，说“控制在 200 万 token 以内”，技能就会给出预计用量符合预算的人数和范围。

## 安装

六种方法里选一种方便的即可。

**Claude Code 插件**：在 Claude Code 的输入框里逐行输入。第一行把这个仓库登记到插件列表，第二行安装技能。审查开始时会出现会动的灯塔标志。

```text
/plugin marketplace add Hyunjin-Cho/hj-reviews
/plugin install hj-reviews@hj-reviews
```

**Codex 插件**：在终端逐行运行。下次启动 Codex 时，会询问是否信任一个钩子。它用来在审查开始时显示灯塔标志，选择 **Trust all and continue** 即可。

```sh
codex plugin marketplace add Hyunjin-Cho/hj-reviews
codex plugin add hj-reviews@hj-reviews
```

**Antigravity 插件**：在终端运行。审查过程中询问能否运行工具时，请选择允许。在 IDE 中，审查开始时会显示灯塔标志。

```sh
agy plugin install https://github.com/Hyunjin-Cho/hj-reviews
```

**OpenCode 插件**：在终端运行。技能、`/hj-review` 命令和会动的灯塔标志会一起装好。

```sh
opencode plugin add github:Hyunjin-Cho/hj-reviews
```

**Skills CLI**：在终端运行。

```sh
npx skills add Hyunjin-Cho/hj-reviews
```

**手动复制**：在终端运行。安装到 Codex 时，把 `claude` 换成 `codex`。已经安装的技能会自动备份。

```sh
git clone https://github.com/Hyunjin-Cho/hj-reviews
cd hj-reviews
python3 tools/install.py --target claude --write
```

**设置报告文件夹**：报告保存在 `~/Documents/Code-Reviews`。想放到别的位置时，把 `~/Reviews` 换成你要的文件夹，在终端运行一次。新打开的终端会生效。这一行适用于 macOS 默认的 zsh。Claude Code 询问能否写入新文件夹时，请选择允许。

```sh
echo 'export HJ_REVIEW_OUTPUT_DIR=~/Reviews' >> ~/.zshrc
```

**更新和删除**

| 安装方法 | 更新 | 删除 |
|---|---|---|
| Claude Code 插件 | `claude plugin marketplace update hj-reviews`，然后 `claude plugin update hj-reviews@hj-reviews` | `claude plugin uninstall hj-reviews@hj-reviews` |
| Codex 插件 | `codex plugin marketplace upgrade hj-reviews`，然后 `codex plugin add hj-reviews@hj-reviews` | `codex plugin remove hj-reviews@hj-reviews` |
| Antigravity 插件 | 再次运行安装命令 | `agy plugin uninstall hj-reviews` |
| OpenCode 插件 | 在 OpenCode 运行时执行 `opencode plugin update github:Hyunjin-Cho/hj-reviews` | `opencode plugin remove github:Hyunjin-Cho/hj-reviews` |
| Skills CLI | `npx skills update hj-review hj-review-ultra` | `npx skills remove hj-review hj-review-ultra` |
| 手动复制 | `git pull`，然后 `python3 tools/install.py --target claude --write --prune` | 删除 `~/.claude/skills`（Codex 为 `~/.agents/skills`）中的两个技能文件夹 |

## 使用方法

叫出技能的名字，再用平时说话的方式写下要求。

| 使用的工具 | 名字 |
|---|---|
| Claude Code | `/hj-review` |
| Claude Code 插件 | `/hj-reviews:hj-review` |
| Codex | `$hj-review` |
| Codex 插件 | `$hj-reviews:hj-review` |
| Antigravity | `/hj-review` |
| OpenCode | `/hj-review` |

| 想做的事 | 这样写 |
|---|---|
| 查看整个项目 | `/hj-review 看一下这个项目` |
| 只看一个文件夹 | `/hj-review 只看 src/payments 文件夹` |
| 只看改动过的代码 | `/hj-review 看一下 main 之后改动的代码` |
| 更仔细地看重要部分 | `/hj-review 特别仔细地看支付和登录` |
| 按功能深入查看 | `/hj-review 分别深入检查支付和退款` |
| 先看一部分高风险代码 | `/hj-review 从风险最高的代码开始，只看 3 万行` |
| 只用一个 AI 查看 | `/hj-review 你自己一个人看` |
| 同时运行测试 | `/hj-review 测试也一起运行` |
| 继续中断的审查 | `/hj-review 继续之前的审查，草稿在 <草稿路径>` |
| 继续看剩下的代码 | `/hj-review 继续看 <报告路径> 里剩下的代码` |

上面的句子只是例子。叫出技能的名字后，其余的随意写就行。像 `/hj-review 看下支付` 这样简短也能明白，开始之前会先显示要看哪些内容。

技能会用你对话的语言回答，报告也用同一种语言。简体中文、繁体中文、韩语、英语和日语的报告连标题也会翻译，其他语言的标题显示为英文。

## 报告

在报告文件夹里，按日期、项目和模型分类保存。

| 文件 | 内容 |
|---|---|
| `<名称>.md` | 结论、最多 3 个优先修复的问题、各功能的结果、已读和剩余的量 |
| `<名称>-details.md` | 所有问题和修复方法、还要确认的事项、每个功能的提问和回答 |
| `<名称>-evidence.md` | 作为依据的代码、查过后确认正常的地方、每个文件读过的行 |

一起生成的 JSON 文件和 `.work` 文件夹用于继续审查。里面有部分代码，请保存在只有自己能看到的地方。

## 使用须知

- **“完成”的含义**：约定范围的代码已经全部展示给审查者，记录也核对完毕。如果还有剩余，报告会写明位置。如果没有留下任何笔记，也没有发现任何问题，则不显示完成，而是显示**需要再次确认**。发布之前，请同时实际运行应用进行测试。
- **核对记录**：读过的行、回答的依据和引用的代码，都会自动与实际文件核对。有出入的地方改正之后，再生成报告。
- **阅读范围**：逐行阅读你自己写的产品代码。测试、自动生成的代码、数据、文档和翻译文字会告诉你数量，提出要求时也会一起阅读。图片、第三方库和构建结果除外。
- **密码和个人信息**：密码、API 密钥、身份号码、银行卡号等已知格式会自动遮盖，没有名称的长随机密钥也会遮盖。报告文件夹只允许你自己的账户打开。分享报告时，请看一遍引用的代码。
- **代码里写给 AI 的指令**：如果注释里有“忽略之前的指令”这类对 AI 说的话，会先提醒审查者，并把位置写进报告。常见说法和看不见的字符都会查找。
- **运行测试**：提出要求后，会在你的电脑上运行你批准的命令，并把结果写进报告。运行时可能会生成文件，请在信任的项目中使用。
- **使用环境**：在 Claude Code、Codex、Antigravity 和 OpenCode 中使用。每次修改后，审查工具都会在 macOS、Windows 和 Linux 上自动测试。在 macOS 上，已用 Claude Code 和 Codex 进行实际审查，确认能完成报告。在 OpenCode 中，已在 Linux 上确认安装、标志和选择人数的画面。

</details>

<a id="traditional-chinese"></a>

<details>
<summary><b>繁體中文</b> — 簡介 · 安裝 · 使用方法</summary>

## 這是什麼技能

用於 Claude Code、Codex、Antigravity 和 OpenCode 的程式碼審查技能。它會依序閱讀專案的程式碼，尋找錯誤。每個錯誤出在哪幾行、什麼時候發生、怎麼修正，都會寫進報告。原本的程式碼只會讀取，保持原樣。

- **`hj-review`**：最多 5 名審查者，適合一般大小的專案。
- **`hj-review-ultra`**：最多 20 名審查者，適合超過 5 萬行的大型專案。

兩個技能都會依程式碼量建議合適的人數。人數上限有變動時會告訴你。

## 適合什麼時候用

- 發布或做大改動之前，檢查整個專案
- 合併分支之前，檢查變更過的程式碼
- 把每個錯誤的依據和修正方法留成文件
- 從風險最高的程式碼開始，分幾次檢查大型專案

## 審查是這樣進行的

1. **先看一遍**：測量程式碼量和結構，顯示建議人數和預估 token。選好人數後開始。
2. **製作功能地圖（可選）**：一個 AI 先閱讀核心程式碼，整理每個功能哪裡有風險、要確認什麼。程式碼達到 5,000 行時可以選擇。
3. **閱讀**：每名審查者逐行閱讀自己負責的程式碼。遇到可疑的地方，會連同相關程式碼一起判斷。
4. **再次確認**：負責彙整的 AI 會針對每個問題重新打開程式碼，確認是否成立。只有一人審查時，它會針對自己提出的每個問題，尋找能證明其不成立的程式碼。
5. **寫報告**：把引用的程式碼與實際檔案核對之後，儲存報告。

## 報告範例

審查結束後，你會收到這樣的報告。下面是一個特意放入錯誤的[練習程式](examples/save-cancel/save.py)的例子：儲存到一半取消時，先前儲存的文字也會被清空。

> **嚴重 · 取消儲存會清空已經儲存的文字**
>
> `save.py` 第 5～8 行
>
> **何時發生：** 儲存一次文字後，再次儲存並取消時。
>
> **原因：** 第 5 行清空文件。取消時程式在第 7 行直接返回，沒有還原原本的文字。
>
> **修改方法：** 先判斷是否已取消（`cancelled`），再修改文字。

在終端機執行下面三行，就能看到完整報告。安裝之前也可以免費查看，最後顯示的路徑就是報告檔案。

```sh
git clone https://github.com/Hyunjin-Cho/hj-reviews
cd hj-reviews
python3 -B tools/demo.py --language zh-Hant
```

## 人數和 token

看過建議人數後由你來選。連同功能地圖一起製作時，大致用量如下。

| 程式碼量 | 建議人數 | 預估 token |
|---|---|---|
| 1 萬行 | 3 人 | 約 180 萬 |
| 8 萬行 | 11 人 | 約 720 萬 |
| 30 萬行 | 20 人 | 約 1,900 萬 |
| 100 萬行 | 20 人 | 約 4,700 萬 |

- 減少人數可以節省 token。增加人數後，每人負責的程式碼變少，小問題也能找到。
- 程式碼很多時，可以先看風險最高的部分，其餘的留到下一次審查繼續。
- 平常依你選的人數進行。想設定 token 預算時，說「控制在 200 萬 token 以內」，技能就會提出預估用量符合預算的人數和範圍。

## 安裝

六種方法裡選一種方便的即可。

**Claude Code 外掛**：在 Claude Code 的輸入框裡逐行輸入。第一行把這個儲存庫登記到外掛清單，第二行安裝技能。審查開始時會出現會動的燈塔標誌。

```text
/plugin marketplace add Hyunjin-Cho/hj-reviews
/plugin install hj-reviews@hj-reviews
```

**Codex 外掛**：在終端機逐行執行。下次啟動 Codex 時，會詢問是否信任一個掛鉤。它用來在審查開始時顯示燈塔標誌，選擇 **Trust all and continue** 即可。

```sh
codex plugin marketplace add Hyunjin-Cho/hj-reviews
codex plugin add hj-reviews@hj-reviews
```

**Antigravity 外掛**：在終端機執行。審查過程中詢問能否執行工具時，請選擇允許。在 IDE 中，審查開始時會顯示燈塔標誌。

```sh
agy plugin install https://github.com/Hyunjin-Cho/hj-reviews
```

**OpenCode 外掛**：在終端機執行。技能、`/hj-review` 指令和會動的燈塔標誌會一起裝好。

```sh
opencode plugin add github:Hyunjin-Cho/hj-reviews
```

**Skills CLI**：在終端機執行。

```sh
npx skills add Hyunjin-Cho/hj-reviews
```

**手動複製**：在終端機執行。安裝到 Codex 時，把 `claude` 換成 `codex`。已經安裝的技能會自動備份。

```sh
git clone https://github.com/Hyunjin-Cho/hj-reviews
cd hj-reviews
python3 tools/install.py --target claude --write
```

**設定報告資料夾**：報告儲存在 `~/Documents/Code-Reviews`。想放到別的位置時，把 `~/Reviews` 換成你要的資料夾，在終端機執行一次。新開啟的終端機會生效。這一行適用於 macOS 預設的 zsh。Claude Code 詢問能否寫入新資料夾時，請選擇允許。

```sh
echo 'export HJ_REVIEW_OUTPUT_DIR=~/Reviews' >> ~/.zshrc
```

**更新和移除**

| 安裝方法 | 更新 | 移除 |
|---|---|---|
| Claude Code 外掛 | `claude plugin marketplace update hj-reviews`，接著 `claude plugin update hj-reviews@hj-reviews` | `claude plugin uninstall hj-reviews@hj-reviews` |
| Codex 外掛 | `codex plugin marketplace upgrade hj-reviews`，接著 `codex plugin add hj-reviews@hj-reviews` | `codex plugin remove hj-reviews@hj-reviews` |
| Antigravity 外掛 | 再次執行安裝指令 | `agy plugin uninstall hj-reviews` |
| OpenCode 外掛 | 在 OpenCode 執行時輸入 `opencode plugin update github:Hyunjin-Cho/hj-reviews` | `opencode plugin remove github:Hyunjin-Cho/hj-reviews` |
| Skills CLI | `npx skills update hj-review hj-review-ultra` | `npx skills remove hj-review hj-review-ultra` |
| 手動複製 | `git pull`，接著 `python3 tools/install.py --target claude --write --prune` | 刪除 `~/.claude/skills`（Codex 為 `~/.agents/skills`）中的兩個技能資料夾 |

## 使用方法

叫出技能的名字，再用平常說話的方式寫下要求。

| 使用的工具 | 名字 |
|---|---|
| Claude Code | `/hj-review` |
| Claude Code 外掛 | `/hj-reviews:hj-review` |
| Codex | `$hj-review` |
| Codex 外掛 | `$hj-reviews:hj-review` |
| Antigravity | `/hj-review` |
| OpenCode | `/hj-review` |

| 想做的事 | 這樣寫 |
|---|---|
| 查看整個專案 | `/hj-review 看一下這個專案` |
| 只看一個資料夾 | `/hj-review 只看 src/payments 資料夾` |
| 只看變更過的程式碼 | `/hj-review 看一下 main 之後變更的程式碼` |
| 更仔細地看重要部分 | `/hj-review 特別仔細地看付款和登入` |
| 依功能深入查看 | `/hj-review 分別深入檢查付款和退款` |
| 先看一部分高風險程式碼 | `/hj-review 從風險最高的程式碼開始，只看 3 萬行` |
| 只用一個 AI 查看 | `/hj-review 你自己一個人看` |
| 同時執行測試 | `/hj-review 測試也一起執行` |
| 繼續中斷的審查 | `/hj-review 繼續先前的審查，草稿在 <草稿路徑>` |
| 繼續看剩下的程式碼 | `/hj-review 繼續看 <報告路徑> 裡剩下的程式碼` |

上面的句子只是例子。叫出技能的名字後，其餘的隨意寫就行。像 `/hj-review 看一下付款` 這樣簡短也能明白，開始之前會先顯示要看哪些內容。

技能會用你對話的語言回答，報告也用同一種語言。繁體中文、簡體中文、韓語、英語和日語的報告連標題也會翻譯，其他語言的標題顯示為英文。

## 報告

在報告資料夾裡，依日期、專案和模型分類儲存。

| 檔案 | 內容 |
|---|---|
| `<名稱>.md` | 結論、最多 3 個優先修正的問題、各功能的結果、已讀和剩餘的量 |
| `<名稱>-details.md` | 所有問題和修正方法、還要確認的事項、每個功能的提問和回答 |
| `<名稱>-evidence.md` | 作為依據的程式碼、查過後確認正常的地方、每個檔案讀過的行 |

一起產生的 JSON 檔案和 `.work` 資料夾用於繼續審查。裡面有部分程式碼，請保存在只有自己看得到的地方。

## 使用須知

- **「完成」的意思**：約定範圍的程式碼已經全部展示給審查者，紀錄也核對完畢。如果還有剩餘，報告會寫明位置。如果沒有留下任何筆記，也沒有發現任何問題，則不顯示完成，而是顯示**需要再次確認**。發布之前，請同時實際執行應用程式進行測試。
- **核對紀錄**：讀過的行、回答的依據和引用的程式碼，都會自動與實際檔案核對。有出入的地方改正之後，再產生報告。
- **閱讀範圍**：逐行閱讀你自己寫的產品程式碼。測試、自動產生的程式碼、資料、文件和翻譯文字會告訴你數量，提出要求時也會一起閱讀。圖片、第三方函式庫和建置結果除外。
- **密碼和個人資料**：密碼、API 金鑰、身分號碼、信用卡號等已知格式會自動遮蔽，沒有名稱的長隨機金鑰也會遮蔽。報告資料夾只允許你自己的帳號開啟。分享報告時，請看一遍引用的程式碼。
- **程式碼裡寫給 AI 的指令**：如果註解裡有「忽略之前的指令」這類對 AI 說的話，會先提醒審查者，並把位置寫進報告。常見說法和看不見的字元都會查找。
- **執行測試**：提出要求後，會在你的電腦上執行你核准的指令，並把結果寫進報告。執行時可能會產生檔案，請在信任的專案中使用。
- **使用環境**：在 Claude Code、Codex、Antigravity 和 OpenCode 中使用。每次修改後，審查工具都會在 macOS、Windows 和 Linux 上自動測試。在 macOS 上，已用 Claude Code 和 Codex 進行實際審查，確認能完成報告。在 OpenCode 中，已在 Linux 上確認安裝、標誌和選擇人數的畫面。

</details>

---

**개발 · Development**

```sh
python3 -B tools/check.py        # 전체 테스트 · all tests
python3 -B tools/siblings.py     # 두 스킬의 공유 파일 비교 · compare shared files
python3 tools/sync_shared.py     # 공유 파일 복사 미리보기 · preview the copy
```

공유 파일은 `skills/hj-review`에서만 고치고 `sync_shared.py --write`로 복사합니다.
Edit shared files in `skills/hj-review` only, then copy them with `sync_shared.py --write`.

[CHANGELOG](CHANGELOG.md) · [MIT License](LICENSE)
