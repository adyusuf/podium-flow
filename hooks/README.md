# hooks — what the plugin runs by itself, and the `podium` pane

Installing someone else's plugin means running their code in your sessions, so this page lists everything the
plugin runs, reads, writes and sends.

## The hooks (`hooks.json`)

All of them run locally; none opens a network connection.

| When | Script | What it does |
|---|---|---|
| `SessionStart`, `SubagentStart` | `scripts/rules-context.py` (4 parts) | prints the plugin's `CLAUDE.md` into the session and every subagent, in parts of under 10,000 characters; reads only that file |
| `SessionStart` | `scripts/podium_config.py context` | prints the effective settings (mode, models, merge/push/gate per target) and this session's id |
| `UserPromptSubmit`, `PostToolUse` (Agent, Bash) | `scripts/podium_config.py notify` | when a setting changed since the session last looked, says so; keeps what it saw in `~/.claude/podium-seen/<session id>` |
| `SessionStart`, `UserPromptSubmit`, `Stop`, `StopFailure` | `scripts/podium_status.py hook` | keeps every session's Status box alive: a session starts `waiting for you`, your message's first line becomes *Now* (`working on: …`; a system-started turn leaves it), the end of a turn sets `waiting for you` or `waiting for background work`; Claude's rows stay. The mod does the same after an interrupted turn. Writes only `~/.claude/podium-status/<session id>.json`, pruned after 14 days |
| `UserPromptSubmit` (same hook) | `scripts/podium_status.py hook prompt` | also reminds Claude to analyse the message and write or insert its steps first |
| `SubagentStart` | `scripts/podium_status.py hook subagent` | opens the subagent's `task` row in this session's Status box (running, no %), titled `<description> (<model>)` from the agent's meta file, and tells the agent not to write it; a resumed agent reopens its row (`resumed ×N`, time and tool calls carried on) |
| `SubagentStop` | `scripts/podium_status.py hook subagent-stop` | closes that row as done (no %) or failed - `failed: rate limit` when the agent's transcript ends on a usage limit - with the measured duration, tool calls and output tokens, and rebuilds its work list from the transcript (files edited, commits, or its report marked not verified), marked by what git says (`(uncommitted)`, `(ignored by git)`, `(not checked)`, `(not verified)`) |
| `PostToolUse` (every tool) | `scripts/podium_status.py hook tool` | a subagent's tool call refreshes its row's tool count and time and adds a file it edited or a commit it made to the row's work list; a call of the session itself writes nothing |
| `PreToolUse` (Edit, Write, NotebookEdit, Bash) | `scripts/podium_status.py hook guard` | with *Plan* on `block`, refuses a code edit or a `git commit` (also inside `if`/`for`/`( )`/`$( )`, behind `env`, `command`, `sudo`, `exec`, `time`, `nohup`, `!`, `{`, git options) until the Status box holds steps, and refuses a payload it cannot judge; Claude's bookkeeping under `~/.claude` and temp files are never refused, except a git work tree in a temp folder. Bash file writes (`sed -i`, `>`, `tee`) are not judged |
| `PreToolUse` (Bash) | `scripts/guard-destructive.sh` | refuses the never-do commands (forced push, `--mirror`, a remote branch deletion or `--prune`, push to `main`, abbreviated options too, `--no-verify` and `git commit -n`, `DROP`/`TRUNCATE`, a recursive `rm` on `/` `~` `$HOME` `.` `*`); a push to `prod` is not judged here, it follows `push.prod` in the configuration |
| `PostToolUse` (Edit, Write), `Stop` | `scripts/md-hook.sh` | checks a touched `CLAUDE.md` against its size budget and for dropped rules, and the copied scripts for drift; warns only |

## The mod (`register.tsx`)

`hooks.json` also lists `register.tsx` under `modules`: a Claude Code mod that opens one pane, titled `podium`, in the
right-hand rail of the desktop app when a session starts, and answers `/podium-panels` (its own command; the engine takes
letters, digits, `_` and `-` in a name) and `/podium:panels` (the plugin's command file). The pane opens before the command
is registered and a refused registration is only a log line, so the boxes never stay empty over it (30/11/2026). The command is registered
`immediate` (09/11/2026): typed while a turn runs, the engine runs it at once beside the turn instead of holding it for
the turn's end; that this keeps the desktop from stopping the turn is not yet checked live. In a client that does not load
mods, the command prints the same settings as a table instead ([`commands/panels.md`](../commands/panels.md)).

What the mod runs and reads:

- `python3` to find the installed `podium` plugin in `~/.claude/plugins/installed_plugins.json`, then
  `python3 scripts/podium_config.py show/agents/schema/set` from that copy. A press in the pane runs `set --session <id>`:
  it changes this session only, never the saved defaults, unless the press is in the *System* column. The one
  exception is a gate step under *Gates*: it is written to this session and saved as the default too, so the last
  selection comes back.
- read-only `git` (`for-each-ref`, `rev-parse`, `rev-list`, `log`) in the session's repository, for Promotion.
- `~/.claude/podium-status/<session id>.json` (or `PODIUM_STATUS_DIR`) for Status: after every tool call, and every
  2 s when its modification time changed.
- Before a Bash or PowerShell command runs, it writes one `⚠ podium operation: …` line into the chat when the command
  is one the rules govern (a push, a merge, a gate run), naming the rules in play.
- When a setting changes — in a box, through `/podium:config` or by hand in a settings file — it writes
  `⚠ podium setting changed (<layer>): <label> (<key>) old → new` into the chat, with the rules the setting steers.
- A press writes `~/.claude/podium-session/<session id>.json` (this session's layer) or, in the *System* column,
  `~/.claude/podium.json`.

It opens no network connection. The code is split so the drawing and the data paths can be tested without the engine:
`boxes.ts` (Settings, Agents, Promotion), `controls.ts` (the shared icons, options, aligned lines and hover cards), `help.ts`
(what the hover cards say), `gatesteps.ts` (the gate's step rows under Gates), `status.ts` (Status), `choose.ts` (pure
decisions), `notices.ts` (chat lines), `glue.ts` (the data paths: reading the settings, the branches and the status file,
a press and its queue, the interrupted turn) and `port.ts` (the few engine calls they make, typed so a test hands in a fake
`$`, plus the plugin-script lookup and the refresh queue); `register.tsx` is the engine glue: the hooks and the drawing.
The engine refuses a module that passes `$` itself on, so `register.tsx` never does: `session.start` builds the port glue.ts
uses, each entry spelling its own `$.noun.method(...)` call, and every `$.state` reference and `$.env.get` name is a literal
of that file (`docs/decision-log.md`, 29/11/2026). Check with `claude plugin validate .` before a promotion.
Tests: `deno test --sloppy-imports --import-map=scripts/ts-shim/import_map.json hooks/*.test.ts` (155 tests; `fake.test.ts`
is the shared fake `$`, with one test of the fake itself) and `claude plugin test .` (159).

## The four boxes

![The podium pane in the right-hand rail: Status, Settings, Agents and Promotion boxes, with an operation notice in the chat on the left](../docs/images/podium-panels.webp)

The screenshot is of 01/11/2026. The left two-thirds are the app's session list and the conversation, blurred on purpose.
Each box folds by the arrow before its bold title (`▾` open, `▸` folded); Agents and Promotion start folded. The header
is the arrow and the title alone, with nothing beside it (the screenshot is older and still shows a summary there).
Resting the pointer on a box title, a Settings tab (*Session*, *System*), a Settings label, an Agents role or a Status
label or heading opens a card under it that explains it; a role's card is its agent file's description. Every label that
has a card carries an (i) after it (a circled i on the desktop, `(i)` in the terminal), and the pointer on either opens
it (user decision 09/11/2026). In a session whose folder is in no git repository, no code work happens: the pane shows
only Status and Settings, and Settings only *Mode*, *Model\**, *Replies*, *Plan*, *Budget*, *Pod* and *Pod message*
(user decision 09/11/2026; was *Replies* alone; [`standards/13-pr-and-review.md`](../standards/13-pr-and-review.md) §8a). The
boxes refresh after every turn, so a merge, a push or a `/podium:config` change shows without
reopening them.

- **Status.** The work's steps (what runs now and next stay in the status file but are not drawn): step · state · % · note, with no heading row (the step column is narrow and wraps). The state is one short word (todo,
  run, done, stuck, fail, skip), the % sits right after it, the note column holds every other detail (the state's own detail,
  `--note`, an older row's figure), and `-> what blocks it` sits under the step; a running step is bold. The steps are
  grouped by state first, then by agent (user decision 15/11/2026), so a long list stays short: one accordion per state
  group, in the order **Running**, **Stuck**, **Failed**, **To do** (also any state the box does not know), **Done** and
  **Skipped**, each with its count and an (i) card saying what it holds; a group with no step is not drawn. Done and
  Skipped start closed, the others open. Under a group, one accordion per agent (this session first, then every subagent
  in the order it first wrote), named in bold with its count, open at start. A subagent's row is written by the hooks (SubagentStart, SubagentStop), never by the agent. The note is one line that does not wrap (the pane
  cannot scroll sideways): a long one is cut at the edge and shows whole in a card while the pointer is on the row. Claude
  writes the steps first, before any work, with `scripts/podium_status.py step`; a background gate or promotion writes
  its own ([`standards/00-working-method.md`](../standards/00-working-method.md) §1a, §10d).
- **Settings.** Two tabs: **Session** (what this session runs on; a press changes this session only) and **System** (the
  saved defaults in `~/.claude/podium.json`, which every new session starts from). One tab shows at a time, Session at
  start; the chosen tab is at full strength (in brackets in the terminal), and the pane remembers it. Under the tabs, one
  row per setting: the label, then that tab's options. (The screenshot is older: it shows the two as columns.)
  - *Mode* A–E (rule #27) and *Model\**, the model that replaces Opus in the roles marked `*` in Agents.
  - *Replies* (`short`, `normal`; default `short`; `long` retired 09/11/2026, read as `normal`): how much Claude writes in a reply
    ([`standards/00-working-method.md`](../standards/00-working-method.md) §5a).
  - *Plan* (`steps.enforce`: shown `force`, stored `block`, and `remind`; default `block`; labelled *Steps* until 02/11/2026): every task is split into steps in Status first; `force` refuses a
    code edit or a commit until the steps exist, `remind` only reminds on each message.
  - *Budget* (`none`, `200`, `500`, `1000`; default `200`; user decision 09/11/2026): the Status box's spend line is set
    against it, it never stops work. A file holding the older `25`, `50` or `100` is still read; the pane offers none of them.
  - *Pod* and *Pod message* (labelled *Format* until 09/11/2026) are stored only; nothing acts on them yet.
  - *Tests* (`unit`, `e2e`): whether Claude writes unit tests and e2e specs.
  - *Merge*, *Push*, *Gates*, *Coverage* and *CI* (wait for CI after the push), per target. Rule #34 follows them
    instead of asking: when a piece of work is done Claude reads them afresh and merges and pushes at once
    ([`standards/13-pr-and-review.md`](../standards/13-pr-and-review.md) §8a). A gate set to no is recorded as
    `Gate-Waived` on the merge commit.
  - The gate's steps: an arrow beside *Gates* (`▸` closed, `▾` open; closed at start, the fold id `steps`) opens one row
    per step of the shared gate, one step in, with no label of its own (`gate_steps.<id>.<t>`, default on), each with a
    checkbox for every target whose gate is on; with no gate on, there is no arrow and no row (user decisions 02/11/2026). The rows
    come from `GATE_STEPS` in `scripts/gate-lib.sh`, so the pane names no step itself. An unticked step does not run and
    is recorded as `Gate-Waived`. The secret scan and SAST are locked (#19): their ticks stay checked and a press changes nothing. A press on the Session tab also saves the choice as the default, so the next session
    starts with the last selection (user decision 02/11/2026).
  - *Runner* (`cloud` = GitHub's runners, `local` = this machine's), *Deploy* (which environments a pushed update is
    deployed to) and *E2E* (run e2e before that deploy; rule #33).
- **Agents.** One line per role: the role's checkbox and name (pressing either switches the role on or off),
  then the model as one radio group (`opus`, `sonnet`, `haiku`, `fable`). The chosen radio is always the model the role
  runs on. Choosing the model its file and *Model\** give it writes `default`; choosing any other pins it. A `*` after
  the name marks a role whose file says opus, the roles *Model\** acts on. The name column has the same width as the
  Settings label column, so the radios start where the Settings options do; only roles that are on count for it. (The screenshot is older: it still shows a
  `default` checkbox between the name and the radios, since removed.) Five roles show a short name: `product`, `tester`, `doc`, `coverage`, `e2e`. The roles that are off belong to
  mode D; ticking one adds it to this session and marks it `(added)` at the end of its row. In mode A the box says it runs no agents.
- **Promotion.** One block per `dev`/`test`/`prod` branch: the commit
  `origin` holds, then `pushed` or `N not pushed`, and below it any `Gate-Waived` line on the commits waiting to come in
  from the stage before it; *no waived gate on the way in* means none. When one of the stage's git calls fails, the line
  says *could not read* with the failing call, in orange, and nothing under it: a git error never reads as pushed.
- **Colours.** Red: the configuration could not be read. Orange: a settings file that could not be read, a waived
  gate, or a Promotion stage git could not read. Faded: waiting lines and options that are not chosen. Bold: titles and row labels. On the desktop a
  chosen option has a filled radio or checkbox icon; the terminal, which cannot draw SVG, shows it as `[C]`, `[dev]`.

## What runs only when you call it

- **`/podium:*` skills and commands** tell Claude what to do; they run nothing on their own. `/podium:board-plan`
  writes only the local plan file.
- **The gate** (`scripts/gate-core.sh`, run in your own project) runs your project's tools on your machine. Four of its
  steps reach the network: installing dependencies from the lockfile when `node_modules` is missing, the dependency
  audits (`npm audit`, `dotnet list package --vulnerable`), an optional `curl` to the `TEST_VERSION_URL` you set, and the
  `require-private-remote.sh` pre-push hook (`gh api`), if you install it.
- **`scripts/plugin-setup.py`** asks GitHub for the newest commit and runs the `claude plugin` commands; its log goes to
  `~/.claude-standards/logs/`.
- **`scripts/step-stats.py`** reads Claude Code's local transcripts (`~/.claude/projects`) and refuses to write a report
  that would leak a project name or path.

**No telemetry.** The plugin sends nothing anywhere by itself. Turn it off or remove it with `/plugin`.
