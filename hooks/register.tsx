import type { Hook, Register } from 'claude-code'
import {
  agentsBody, FOLDED_AT_START, isFolded, nextFold, paneFor, promotionBody, section, settingsBody, settingsFolds,
  type FoldId, type Scope, type SectionId,
} from './boxes'
import { createGlue } from './glue'
import { operationWarnings } from './notices'
import { type Engine, safely } from './port'
import { statusBody } from './status'

/** One pane, four bordered boxes in it (Status, Settings, Agents, Promotion), each folded by its header. */
const BOXES = 'podium-boxes'
const TITLE = 'podium'

/** How often the Status box looks at its file while nothing else wakes it (a background run writing its steps). */
const STATUS_POLL_MS = 2000

// The engine checks every `$.state` reference against ../types, so each is a literal const of this file; port.ts keeps the
// same names for glue.ts, which only picks the slot by its key.
const SETTINGS = { plugin: 'podium', key: 'settings' } as const
const SETTINGS_ERROR = { plugin: 'podium', key: 'settingsError' } as const
const SETTINGS_PROBLEMS = { plugin: 'podium', key: 'settingsProblems' } as const
const PROMOTION = { plugin: 'podium', key: 'promotion' } as const
const FOLDED = { plugin: 'podium', key: 'folded' } as const
const STATUS = { plugin: 'podium', key: 'status' } as const

// The data paths (settings, promotion, status, presses) live in glue.ts, engine-free so they are tested with a fake `$`.
const glue = createGlue()
// The one poll of this process: a second session.start (a resume, a reload) replaces it instead of stacking another.
let statusPoll: { cancel: () => void } | undefined
// What glue.ts may call on the engine, built by session.start, the hook whose `$` outlives its dispatch (the poll runs on it
// too). The engine never lets `$` itself be passed on, so every entry spells its call here; undefined until the session starts.
let port: Engine | undefined

/** The refreshes every hook runs after a change: a failing read is said in the Settings box, never thrown. */
async function refreshAll(engine: Engine, again = false) {
  await safely(engine, glue.refreshSettings(engine))
  await safely(engine, glue.refreshPromotion(engine))
  await glue.refreshStatus(engine, again)
}

const onStart: Hook<'session.start'> = async ($, e, next) => {
  // The pane opens first and never waits on the command: a refused registration is said in the log and the boxes still fill
  // (30/11/2026: the engine refused the name with a colon, the hook was skipped whole and the pane stayed empty).
  void $.ui.open({ id: BOXES, title: TITLE })
  try {
    await $.command.register({ name: 'podium-panels', description: 'Open the podium status, settings, agents and promotion boxes', immediate: true })
  } catch (error) {
    $.ui.log(`podium: /podium-panels was not registered: ${String(error).slice(0, 200)}`)
  }
  const engine: Engine = {
    process: { run: (argv, init) => $.process.run(argv, init) },
    state: {
      get: () => $.state.get(SETTINGS),
      set: ((ref: { key: string }, value: never) => {
        switch (ref.key) {
          case 'settings': return $.state.set(SETTINGS, value)
          case 'settingsError': return $.state.set(SETTINGS_ERROR, value)
          case 'settingsProblems': return $.state.set(SETTINGS_PROBLEMS, value)
          case 'promotion': return $.state.set(PROMOTION, value)
          case 'status': return $.state.set(STATUS, value)
          default: return Promise.reject(new Error(`podium: no state slot ${ref.key}`))
        }
      }) as Engine['state']['set'],
    },
    ui: { toast: text => $.ui.toast(text), log: text => $.ui.log(text) },
    session: { id: () => $.session.id(), repo: () => $.session.repo() },
    // Each variable glue.ts reads is named here, so the engine can list them; any other name reads as unset.
    env: {
      get: name => {
        switch (name) {
          case 'PODIUM_STATUS_DIR': return $.env.get('PODIUM_STATUS_DIR')
          case 'ADYUSUF_STATUS_DIR': return $.env.get('ADYUSUF_STATUS_DIR')
          case 'USERPROFILE': return $.env.get('USERPROFILE')
          case 'HOME': return $.env.get('HOME')
          default: return Promise.resolve(undefined)
        }
      },
    },
    fs: { exists: path => $.fs.exists(path), stat: path => $.fs.stat(path), read: path => $.fs.read(path) },
  }
  port = engine
  await refreshAll(engine)
  // Polling covers what changes while no tool runs (a background gate writing its steps); it reads only on a new mtime.
  statusPoll?.cancel()
  statusPoll = $.clock.every(STATUS_POLL_MS, () => void glue.refreshStatus(engine))
  return next(e)
}

const onPanels: Hook<'command.run'> = async $ => {
  await $.ui.open({ id: BOXES, title: TITLE })
  if (port) await refreshAll(port, true)
  return { text: 'podium boxes opened.' }
}

// The boxes follow the work: a turn may have merged, pushed or changed a setting through /podium:config.
const onTurnComplete: Hook<'turn.complete'> = async ($, e, next) => {
  const engine = port
  if (engine) {
    if (e.isAborted && !e.agentId) await safely(engine, glue.waitAfterInterrupt(engine))
    await refreshAll(engine)
  }
  return next(e)
}

// The trigger: when a tool call returns (Claude's own status update is one), the Status box is current at once.
const onAnyTool: Hook<'tool.call'> = async (_, e, next) => {
  const result = await next(e)
  // `next(e)` resolves with the tool's own result (ToolCallResult), so this runs after the tool. Not awaited: the refresh
  // must never delay or fail the tool call it follows; refreshStatus never rejects.
  if (port) void glue.refreshStatus(port)
  return result
}

// A merge, a push or a gate run in a shell command is a warning in the chat before it runs, with the rules it falls under.
const onShell: Hook<'tool.call'> = async ($, e, next) => {
  const command = 'command' in e ? String(e.command) : ''
  for (const line of operationWarnings(command)) $.ui.log(line)
  return next(e)
}

const onRender: Hook<'ui.render'> = async ($, e) => {
  const ui = { ...$.ui.resolve(e), h: (type: unknown, props: Record<string, unknown> | null, ...children: unknown[]) => h(type as never, props, ...children) }
  const { Box } = ui
  const { value: data = null } = await $.state.get(SETTINGS)
  const { value: problem = '' } = await $.state.get(SETTINGS_ERROR)
  const { value: problems = [] } = await $.state.get(SETTINGS_PROBLEMS)
  const { value: stages = null } = await $.state.get(PROMOTION)
  const { value: fold = FOLDED_AT_START } = await $.state.get(FOLDED)
  const { value: now = null } = await $.state.get(STATUS)
  const press = (key: string, value: string, scope: Scope = 'session') => { if (port) void glue.click(port, key, value, scope) }
  // Folds or unfolds one box, or switches the Settings tab: read fresh at the press, never the value captured while drawing.
  const flip = async (id: FoldId) => {
    const { value: current = FOLDED_AT_START } = await $.state.get(FOLDED)
    await $.state.set(FOLDED, nextFold(current, id))
  }
  const toggle = (id: FoldId) => () => void flip(id)
  const shut = (id: SectionId) => isFolded(fold, id)
  const claude = settingsFolds(fold, toggle)
  const pane = paneFor(stages)
  return (
    <Box flexDirection="column">
      {section(ui, 'status', 'Status', shut('status'), toggle('status'), statusBody(ui, now, { folded: id => isFolded(fold, id), toggle }))}
      {section(ui, 'settings', 'Settings', shut('settings'), toggle('settings'),
        settingsBody(ui, data, problem, problems, press, claude, pane.codeWork))}
      {pane.sections.includes('agents') ? section(ui, 'agents', 'Agents', shut('agents'), toggle('agents'),
        agentsBody(ui, data, press)) : null}
      {pane.sections.includes('promotion') ? section(ui, 'promotion', 'Promotion', shut('promotion'), toggle('promotion'),
        promotionBody(ui, stages)) : null}
    </Box>
  )
}

export const register: Register = on => {
  on('session.start', onStart)
  // The mod's own command (the engine takes letters, digits, _ and - in a name), and the plugin's command file
  // (commands/panels.md, /podium:panels), which the mod answers where it runs so the file's fallback text is not sent.
  on('command.run', { command: 'podium-panels' }, onPanels)
  on('command.run', { command: 'podium:panels' }, onPanels)
  on('turn.complete', onTurnComplete)
  on('tool.call', { tool: 'Bash' }, onShell)
  on('tool.call', { tool: 'PowerShell' }, onShell)
  on('tool.call', onAnyTool)
  on('ui.render', { component: 'Pane', requestId: BOXES }, onRender)
}
