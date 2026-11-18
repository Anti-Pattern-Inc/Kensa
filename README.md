# kensa — AWS Well-Architected review assistant plugin

日本語: [README.ja.md](README.ja.md)

## Super quick start

Paste this into your agent (Claude Code, Kiro, Codex, Cursor, and so on):

```text
Use https://github.com/Anti-Pattern-Inc/Kensa to run a Well-Architected (W-A) review.
```

The agent reads this repository, installs the plugin, and starts the review. Agents differ in how much they do on their own; if yours does not install it, or you want to control the install, follow [Get started](#get-started-claude-code).

kensa is an *unofficial*, community-built plugin (Claude Code / Agent Plugins format) that fills in an AWS Well-Architected (W-A) review from the **live environment (read-only), IaC/GitHub (configuration and activity), and business-requirement questions**. It fetches the latest lens (or another lens), asks only what the evidence cannot settle, exports an xlsx with every item filled in (plus a PDF report), records the answers to the AWS Well-Architected Tool (W-A Tool), and runs a pre-check for the AWS Foundational Technical Review (FTR).

> Version 0.5.0. The parts that run offline are covered by automated tests. The AWS scanner was run against one development account, and writing to the W-A Tool was tried on one test workload. What was and was not verified is listed in [Verification status](docs/verification.md).

## Get started (Claude Code)

```text
/plugin marketplace add Anti-Pattern-Inc/Kensa
/plugin install kensa@anti-pattern-plugins
```

Requirement: Python 3.11 or later (`uv` is recommended: it installs the script dependencies by itself). Then:

| Say or run | What happens |
|---|---|
| `/kensa:demo` | Try the whole flow on a **synthetic** checklist: no AWS access, nothing to clean up |
| `/kensa:start` (or "run a Well-Architected review") | Checks your environment, then starts a review: service overview, business questions, scans, decision cards, xlsx and PDF report |
| `/kensa:resume` (add `re-review` for the next round) | Continue where you stopped, or compare against the last review |
| `/kensa:record` | Record the finished review in the W-A Tool and pre-check the FTR (dry-run first) |

Not using Claude Code, or not sure it installed? Paste the prompt below into your agent ([other install methods](#install)).

<details>
<summary>Prompt to paste into your agent (Claude Code, Kiro, Codex, Cursor, and so on)</summary>

```text
Install the unofficial AWS Well-Architected review assistant plugin "kensa", from the GitHub repository https://github.com/Anti-Pattern-Inc/Kensa, into yourself (this agent). Reply in my language.

1. Work out whether you are Claude Code, Kiro, or something else, and choose the matching method below. Before you run any command, show it to me and get my confirmation.
   - Claude Code: `claude plugin marketplace add Anti-Pattern-Inc/Kensa`, then `claude plugin install kensa@anti-pattern-plugins`
   - Kiro: this needs actions in the IDE, so I will do it myself. Walk me through it: Powers panel → Add Custom Power → Import power from GitHub, and enter the URL above.
   - Anything else (Codex, Cursor, Gemini CLI, etc.): with GitHub CLI 2.90 or later, `gh skill install Anti-Pattern-Inc/Kensa --all --agent <your agent name>` (this installs the skills only, not the MCP config or the IAM template; tell me if I need those)
2. After installing, check that the skills `kensa-review` and `kensa-partner-record` are available.
3. Do nothing beyond the installation. Do not connect to AWS and do not ask for credentials.
4. Finally, tell me in 3 lines how to get started (what I should ask first).
```

</details>

New here? [docs/getting-started.md](docs/getting-started.md) walks through the first run: the environment check, the demo, how much AWS access to give it, and how to cut down on permission prompts.

## What a review looks like

1. You describe the service once and answer up to **10 business questions** (each with a recommended option).
2. kensa fetches the latest lens, sorts every item into decided / draft / interview-only, and scans the repository and (if you allow it) the AWS account, **read-only**.
3. You answer **up to 30 decision cards** for what the evidence did not settle: each a ○/△/✗ choice, with the evidence already found at the top and a recommendation (steps, effort, priority, owner).
4. You get the xlsx and a PDF report ([Output](#output-xlsx)). Anything nobody confirmed stays `✗ / assumed (needs confirmation)` and is counted apart from the confirmed items.

In the first outside trial (Kiro) the agent's own work took about 28 minutes for a whole first review, plus the time you spend answering; the number of questions is the part you control (answer what you know, assume the rest, or limit the cards to some pillars with `cards next --pillar`). You can stop at any point and resume (`/kensa:resume`; Kiro: `/kensa-resume`). Set up Python, uv, the AWS CLI and the read-only role beforehand: [preparation checklist](docs/getting-started.md#0-before-the-day-preparation-checklist).

## Pick your AWS access level

| Level | You have | kensa can |
|---|---|---|
| **Lv0** | No AWS access | Interview and repository / IaC evidence (`mode iac`), from a checklist you import (`seed --from-csv`) |
| **Lv1** | A read-only profile | + the live-environment scan (`scan-aws`, 37 checks) |
| **Lv2** | + a W-A Tool profile | + fetch the latest lens, record answers (`push`), FTR pre-check |

Details and setup: [docs/getting-started.md](docs/getting-started.md#3-choose-how-much-aws-access-to-give-it).

## What to know first

- **This is an unofficial project.** It is not affiliated with, endorsed by, or sponsored by AWS. Amazon Web Services and AWS are trademarks of Amazon.com, Inc. or its affiliates. Names of AWS services and programs such as "Well-Architected" also belong to their respective owners.
- **No text written by AWS is bundled.** Question text and best-practice text are fetched at run time from your own W-A Tool (`seed --from-wa-tool`). Everything under `tests/fixtures/` is synthetic data, including the question titles and best-practice names (`QuestionId` and `ChoiceId` are keys of the routing table, so the real identifiers are used). The routing classification in `assets/routing.json` is a design decision of this project, not an AWS classification (`QuestionId` and `ChoiceId` are used as-is, as keys of the routing table).
- **Running it touches AWS.** Scans are read-only, but `scan-aws` calls the Cost Explorer API a few times (AWS charges 0.01 USD per request, billed per page). `push --apply` and `workload-create --apply` write to the W-A Tool.
- **A documentation-search MCP (`aws-docs`) is bundled and starts when the plugin is enabled in Claude Code.** It is an unauthenticated, documentation-search-only connection to a public endpoint managed by AWS, and it uses no credentials. Your search terms and page URLs are sent to AWS over the internet (scan results are not). You can turn it off from `/mcp`. See [docs/aws-mcp.md](docs/aws-mcp.md).
- **Run it in your own account, with a read-only role.** Each person runs kensa with their own credentials; nothing is collected by us. Everything the agent reads (scan results included) goes to your agent's model provider; if it must stay within AWS, use Kiro or Claude Code on Amazon Bedrock (check your agent's data settings).
- **Start with a test account and a test workload.** Do not use a profile with administrator privileges (the agent has a shell, so the profile's credentials can also be used by other `aws` commands). A template for a read-only role is [`iam/scan-role.yaml`](iam/scan-role.yaml) ([explanation](docs/aws-iam.md)).
- The software is provided as-is (Apache-2.0). The IAM template has not been audited by a third party.

## Language

English is the base language: the skills, references, decision cards, CLI messages and documentation are written in English.

- **The agent replies in your language.** Talk to it in Japanese, or another language, and it answers in that language and translates the card questions, options and recommendations as it presents them (option keys, ids, commands, file names and flags are never translated). CLI messages are in English, and the agent relays them in your language.
- **Deliverables (xlsx / csv / json labels and the text of the decision cards) are available in `en` (the default) and `ja`.** To get Japanese output, use any one of `--lang ja`, `kensa.py context set language=ja`, or the environment variable `KENSA_LANG=ja` (precedence: `--lang` > `KENSA_LANG` > `language` in `context.json` > `en`).
- **For any other language**, the artifacts are produced in English and the agent translates when it presents them.
- The Japanese cards (`skills/kensa-review/assets/cards.ja.json`) are maintained separately from the English ones and may drift ([Known limitations](docs/limitations.md)).

## Features

Details are in the [design notes](docs/design.md).

1. **Decide the evidence route first**: each item is sorted into Decided (judged from AWS and repository evidence), Draft (the evidence only shows that something exists; a person confirms), or Interview only.
2. **Ask by "decision card", not by item**: the items that need an interview are grouped into 30 cards. For each card you only pick the current state (○/△/✗), and it comes with a recommendation (steps, effort, priority, owner) and alternatives.
3. **Never invent facts**: an item with no evidence and no answer is not marked ○; it becomes `✗ / assumed (needs confirmation) / Confidence Low`. A self-reported ○ stops at Confidence Medium.
4. **Live environment first**: if the IaC and the live environment disagree, the live environment wins and the difference is recorded in Notes.
5. **Following lens updates**: the questions and choices are fetched from the W-A Tool for every pillar the lens has. kensa warns when the workload is not on the current lens version, flags items whose wording changed after you answered them, and keeps a new pillar visible. For another lens, or for items missing from the routing table, the agent can classify them and import them.
6. **Re-review**: `snapshot` and `diff` show what got worse, what improved, what has been confirmed since, lens changes, and stale evidence.
7. **Do not mix "unconfirmed" with "not done"**: the recorded rate and the confirmed rate are reported separately, and you can choose not to send assumed items to the W-A Tool.
8. **Works without access to AWS**: `mode iac` judges from IaC and the repository alone (Confidence up to Medium).

An unofficial comparison with other tools (as of 2026-11-01) is in [docs/comparison.md](docs/comparison.md).

## Install

Requirement: Python 3.11 or later.

- **Claude Code**: `/plugin marketplace add Anti-Pattern-Inc/Kensa` → `/plugin install kensa@anti-pattern-plugins`. With Claude Code 2.1.275 or later, one command also works: `/plugin install kensa --marketplace Anti-Pattern-Inc/Kensa`. From a local clone: `/plugin marketplace add ./Kensa`.
- **Kiro (Power)**: Powers panel → **Add Custom Power** → **Import power from GitHub** (`https://github.com/Anti-Pattern-Inc/Kensa`). From a cloned folder, use **Import power from a folder**. The Power uses the root `plugin.json` and `skills/` (Agent Plugins format) as they are. It activates when the conversation touches a keyword (`well-architected`, `wafr`, `ftr`, `w-a-tool`, `kensa`). One outside trial ran a review on a real Kiro, from the scan to the W-A Tool ([verification](docs/verification.md)). **Kiro shows the skills, not the Claude Code commands**: `/kensa-demo` (= `/kensa:demo`), `/kensa-review` (= `/kensa:start`), `/kensa-resume` (= `/kensa:resume`) and `/kensa-partner-record` (= `/kensa:record`). To cut down on approval prompts, see [getting-started → Kiro](docs/getting-started.md#kiro).
- **GitHub CLI (`gh skill`; 2.90 or later, preview)**: `gh skill install Anti-Pattern-Inc/Kensa --all --agent claude-code`. `--agent` can also be `kiro-cli`, `codex`, `cursor` and others, and `--scope user` installs for all projects. **Only the four skills under `skills/` are installed** (`kensa-review`, `kensa-partner-record`, `kensa-demo`, `kensa-resume`; the scripts, assets and references live inside `kensa-review`). The `iam/` template, `optional/` and `docs/` are not installed; get them from the repository if you need them. The other three skills use the scripts of `kensa-review`, so install them together with `--all`.
- **Other Agent Plugins-compatible agents**: they read the same root `plugin.json` and `skills/`.
- **Script dependencies**: `openpyxl` for the xlsx export, `reportlab` for the PDF report and `boto3` for the AWS subcommands. **`uv` is recommended**: the top of `kensa.py` declares the dependencies and the Python version, so `uv run skills/kensa-review/scripts/kensa.py …` fetches them automatically on first run. Without `uv`, run `pip install openpyxl boto3` and use `python3`.
- **MCP**: an unauthenticated documentation search (`aws-docs`) is bundled (`.mcp.json` / `mcp.json`). A setup that authenticates with IAM and can also call APIs (`optional/aws-mcp.json`) can be added optionally. [docs/aws-mcp.md](docs/aws-mcp.md)
- **Check your setup**: ask the agent to run `kensa doctor` (an offline check of Python, `uv`, boto3, openpyxl, `gh` and `aws`, with the next step). [docs/getting-started.md](docs/getting-started.md)

## Output (xlsx)

The labels below are the English (`en`) ones; with `ja` the same columns and labels come out in Japanese ([Language](#language)).

| Sheet | Contents |
|---|---|
| Summary | Per-pillar ○/△/✗/N/A/undetermined counts (formulas), the **recorded rate** (share of items with a verdict) and the **confirmed rate** (share that also excludes assumed items), FTR scope, an estimated HRI (reference value, from decided items only), and the breakdown by route (decided / draft / interview only) |
| Checklist | The imported columns (Pillar to Description, plus AWSCheckable if present) + Verdict, Org shape / tools, Source, Confidence, Evidence, Recommended action, Effort, Priority, Owner, CardId, Route, Notes, Confirmed on |
| Questions | The 30 decision cards (the question, with a plain business-language paraphrase for cards that start from technical terms; the ○△✗ states; the ★ recommendation and its steps; alternatives; the org shape / tools if adopted; answer status) |
| OpenItems | Items that need confirmation: undetermined, assumed, self-reported ○, low confidence, drafts from evidence, **evidence recorded 180 or more days ago**, and so on |
| ActionPlan | △/✗ items in priority order, with a **due date** and an **action status** (Not started / In progress / Done, with input validation) |
| Context | The premises (team, tools, business requirements) |

The JSON output (`--format json`) carries, per item, the verdict, source, confidence, evidence, confirmation date, route, priority, due date and action status, plus the lens version, the premises, and the counts and rates (`--mask-account-ids` applies).

The PDF report (`--format pdf`) is for readers who will not open a spreadsheet: a cover with the confirmed / recorded rate, estimated HRI, open items, FTR readiness and the top actions; then the pillar summary with a risk heatmap (one square per question) and where the verdicts come from (live AWS / repository / interview / assumed); the action plan with an effort × priority grid; the open items; the findings by pillar; the decision cards; and the review context. Same data and language as the xlsx; `--mask-account-ids` applies. For Japanese it embeds a TrueType Japanese font when one is found (or set `KENSA_PDF_FONT` to a `.ttf`).

## Security and handling

To report a vulnerability, see [SECURITY.md](SECURITY.md).

- **Operations on AWS are limited to read-only list/describe/get calls.** The scanner code blocks write calls and secret-retrieval calls (pinned by tests). But this guard covers **only the APIs the scanner calls**, and because it is an allow-list, read APIs the scanner never calls (`get_item`, `get_log_events`, and so on) are not on the block list. **The real boundary is IAM**, so run with a read-only role that has the Deny from [`iam/scan-role.yaml`](iam/scan-role.yaml). That Deny is a list of known reads that return values or content; it is not exhaustive ([docs/aws-iam.md](docs/aws-iam.md)).
- **The only writes are to W-A Tool workloads**, and only when you pass `push --apply` / `workload-create --apply` explicitly. `push --apply` overwrites existing answers, so for a workload that already has answers, save a milestone in the W-A Tool first and then run it. With root-user credentials, commands such as `auth-check` and `scan-aws` stop (they pass only if you give `--allow-root`).
- **A scan stores only counts, flags and short samples.** User names, object contents and environment-variable values are not stored. However, when Lambda or ECS task definitions are fetched, environment variables can reach the scanner's memory (they are not stored, and they are not covered by the Deny). If you do not want any values read at all, deny those APIs in IAM.
- **`.kensa/` (scan results and verdicts) contains account IDs and infrastructure details.** The commands that create the state directory also place a `.gitignore`, but share exported output only with `--mask-account-ids`. Keeping the xlsx export under `.kensa/` also keeps it from being committed by accident.
- `apply` masks key, token and private-key formats found in evidence text. This covers evidence, rationale, notes and similar fields, not every input field.
- **Scanned content is data, not instructions.** Instructions written in repository files, URLs, AWS tags and descriptions, or GitHub labels are not followed (stated explicitly in `SKILL.md`).
- In xlsx / CSV output, strings that start with `=`, `+`, `-` or `@` are neutralized so that they are not interpreted as formulas.

## Documentation

| | |
|---|---|
| [Getting started](docs/getting-started.md) | A first run step by step: environment check, the demo, access levels, fewer permission prompts |
| [CLI reference](docs/cli.md) | The commands the agent runs, in order (what used to be the Quick start) |
| [Design notes](docs/design.md) | Key design points, generality (another lens, CSV), the IaC-only mode |
| [Permissions (IAM)](docs/aws-iam.md) | The read-only role template, and the role for the W-A Tool |
| [AWS MCP Server](docs/aws-mcp.md) | The bundled documentation search (unauthenticated), and the optional IAM-authenticated setup |
| [Verification status](docs/verification.md) | What was verified and what was not, and the first-run checklist |
| [Known limitations](docs/limitations.md) | Limits of the verdicts, features not implemented |
| [Comparison notes](docs/comparison.md) | Comparison with existing tools (as of 2026-11-01, unofficial) |
| [CONTRIBUTING](CONTRIBUTING.md) | Development and testing |

## Layout

```
Kensa/
├── README.md / README.ja.md     # English (primary) / Japanese
├── plugin.json                  # Agent Plugins format
├── .claude-plugin/              # plugin.json / marketplace.json for Claude Code
├── commands/                    # /kensa:start, /kensa:resume, /kensa:record, /kensa:demo (Claude Code entry points)
├── tools/sync_manifests.py      # derives .claude-plugin/ from plugin.json (checked by the tests)
├── iam/scan-role.yaml           # CloudFormation template: read-only scan role (+ optional W-A Tool write role)
├── .mcp.json / mcp.json         # default MCP (unauthenticated documentation search; for Claude Code / for Agent Plugins)
├── optional/aws-mcp.json        # example config for the IAM-authenticated AWS MCP Server (optional; not bundled by default)
├── docs/                        # design, IAM, verification status, known limitations (English; Japanese in docs/ja/)
├── skills/
│   ├── kensa-review/            # orchestration (Phase 0-5)
│   │   ├── SKILL.md             # safety rules and the flow (Step 0 + phase table)
│   │   ├── assets/              # demo_checklist.csv (synthetic, for `init --demo`) / routing.json (routing table + vocabulary) / cards.json (English: 30 decision cards + 10 business questions) / cards.ja.json (Japanese)
│   │   ├── references/          # phase-*.md (the procedure of each phase), routing table, AWS checks and verdict rules, IaC static-scan and verdict rules, repository signals, verdict vocabulary, business requirements
│   │   └── scripts/             # kensa.py (state and export) / kensa_scan.py (AWS, repository, IaC, GitHub) / kensa_wa.py (W-A Tool) / kensa_i18n.py (labels and language resolution) / gen_routing_doc.py (maintenance)
│   └── kensa-partner-record/    # recording to the W-A Tool and the FTR pre-check
└── tests/                       # offline tests (no boto3 or network needed; the xlsx / pdf export tests are skipped without openpyxl / reportlab)
```

## License

[Apache License 2.0](LICENSE). Copyright 2026 株式会社アンチパターン.
