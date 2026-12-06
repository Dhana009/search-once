/**
 * search-once's link to plugboard's hub (mods-hub): https://github.com/Dhana009/plugboard (docs/PLUG_IN.md).
 *
 * search-once is Python and sh; this module does only the hub's part. Without plugboard it does nothing a person
 * sees: the install hook's own message and /search-once:setup cover everything.
 *
 * - session.start: says hello, so the hub lists search-once on its Home, and registers the search-once tab.
 * - The tab: whether search-once's tools are installed (from ${CLAUDE_PLUGIN_DATA}/install.state, as hook.sh writes
 *   it: there is no Python before the install), and once they are, what scripts/hub_view.py prints: today's runs and
 *   tokens against the daily cap, and the newest front doors (index.md). It reads again when the tab opens and after
 *   each turn.
 * - The automations' briefing notices (scripts/notice.py): after each turn and at start, every notice not yet sent,
 *   once, through the hub (design automations.md, section 8).
 * - A notice when the background install ends (success, or error with the step), sent through the hub so it reaches
 *   the person's phone when they are away. It reads install.state every POLL_MS and after each turn until the install
 *   has ended. With
 *   no hub it sends nothing: the install hook's own message already says it in the session.
 *
 * Works on Mac, Linux and Windows: files are read with $.fs and the Python is run by its path, never through a shell.
 *
 * shared/render-safe.ts, types/mods-hub.d.ts and tests/hub.ts are plugboard's, copied at 85b4177. The hub-client
 * region below is copied from plugboard at 85b4177 (MIT; plugboard is built on claude-mods by Plagemes); never edit
 * it here. Its copyright lines:
 *   Copyright (c) 2026 Plagemes (claude-mods, the original work)
 *   Copyright (c) 2026 Dhana009 (plugboard changes and additions)
 */
import type { EngineInterface, Register, Timer } from 'claude-code'

import { hubTabBelow, paneFailure } from './shared/render-safe'

const MOD = 'search-once'
const TAB = 'search-once'
const PANEL = 'claude-mods'
// After fresheyes (60): the order only places the tab in the hub's strip.
const ORDER = 70
// How often install.state is read while an install may still end in this session.
const POLL_MS = 15_000
// hook.sh's steps (STEPS there).
const STEPS = 3

/** Where the install stands, as hook.sh's report says it. */
type Install =
  | { kind: 'none' }
  | { kind: 'installing'; step: number; what: string; sinceS: number }
  | { kind: 'ready'; when?: string; seconds?: number }
  | { kind: 'failed'; what: string }

/** What hub_view.py prints. */
interface View {
  today: { tokens: number; cap: number; runs: number }
  latest: { topic: string; report: string; state: string; started: string; tokens: number } | null
  topics: string[]
}

/** What the tab draws: the install, and the view once the tools are there (or why it could not be read). */
interface TabData {
  install: Install
  view?: View
  viewError?: string
}

let tabData: TabData | undefined
let isStale = true
let isReading = false
let lastKind: Install['kind'] | undefined
let polling: Timer | undefined

/** The plugin's data folder (CLAUDE_PLUGIN_DATA), as its command hooks get it. */
async function dataDir($: EngineInterface): Promise<string> {
  return (await $.process.hookEnv()).CLAUDE_PLUGIN_DATA ?? ''
}

/** A file's text, or undefined when it is missing or unreadable. */
async function readText($: EngineInterface, path: string): Promise<string | undefined> {
  try {
    return await $.fs.read(path)
  } catch {
    return undefined
  }
}

/** Whether the folder holds an entry of this name. */
async function holds($: EngineInterface, folder: string, name: string): Promise<boolean> {
  try {
    return (await $.fs.list(folder)).some(entry => entry.name === name)
  } catch {
    return false
  }
}

/** Where the install stands: hook.sh's report, read from the same files. */
async function readInstall($: EngineInterface): Promise<Install> {
  const data = await dataDir($)
  if (data === '') return { kind: 'none' }
  const state = ((await readText($, `${data}/install.state`)) ?? '').trim()
  const lock = await readText($, `${$.plugin.root}/deps/requirements.lock`)
  const installedLock = await readText($, `${data}/requirements.lock`)
  // Ready as hook.sh's ready(): the plugin's Python is there and the installed lock is this version's. Obscura is not
  // part of it: it is optional, installed only on the person's yes. An install made before install.state existed
  // (0.2.0) has no done line and is still ready.
  if (lock !== undefined && lock === installedLock && (await pluginPython($, data)) !== undefined) {
    const done = /^done (\S+ \S+) (\d+)$/.exec(state)
    return done === null ? { kind: 'ready' } : { kind: 'ready', when: done[1] ?? '', seconds: Number(done[2]) }
  }
  if (await holds($, data, 'installing')) {
    const step = /^step (\d+) (\d+) (.*)$/.exec(state)
    if (step === null) return { kind: 'installing', step: 0, what: 'starting', sinceS: 0 }
    return { kind: 'installing', step: Number(step[1]), what: step[3] ?? '', sinceS: Number(step[2]) }
  }
  const failed = /^failed ?(.*)$/.exec(state)
  if (failed !== null) return { kind: 'failed', what: failed[1] || 'an unknown step' }
  return { kind: 'none' }
}

/** The plugin's own Python: venv/bin/python, or venv/Scripts/python.exe on Windows. */
async function pluginPython($: EngineInterface, data: string): Promise<string | undefined> {
  if (await holds($, `${data}/venv/bin`, 'python')) return `${data}/venv/bin/python`
  if (await holds($, `${data}/venv/Scripts`, 'python.exe')) return `${data}/venv/Scripts/python.exe`
  return undefined
}

/** Today's runs and the front doors from hub_view.py, or why they could not be read. */
async function readView($: EngineInterface): Promise<{ view?: View; viewError?: string }> {
  const data = await dataDir($)
  const python = await pluginPython($, data)
  if (python === undefined) return { viewError: "search-once's Python is not in its data folder" }
  const env = await $.process.hookEnv()
  const out = await $.process.run([python, `${$.plugin.root}/scripts/hub_view.py`], { env })
  if (out.exitCode !== 0) return { viewError: (out.stderr.trim().split('\n').pop() ?? '') || `exit ${out.exitCode}` }
  try {
    return { view: JSON.parse(out.stdout) as View }
  } catch {
    return { viewError: 'hub_view.py printed no JSON' }
  }
}

/** Reads everything the tab draws. */
async function loadTab($: EngineInterface): Promise<TabData> {
  const install = await readInstall($)
  if (install.kind !== 'ready') return { install }
  return { install, ...(await readView($).catch(error => ({ viewError: error instanceof Error ? error.message : String(error) }))) }
}

/**
 * Reads the tab's data again and redraws. Run from a timer, never awaited by the drawing: hookEnv and hub_view.py
 * are too slow to wait on while drawing (plugboard's scripts/check-render.mjs).
 */
async function refresh($: EngineInterface): Promise<void> {
  if (isReading) return
  isReading = true
  isStale = false
  try {
    tabData = await loadTab($)
  } finally {
    isReading = false
  }
  $.ui.invalidate('ui.render')
}

/** The state at the top right of the tab, in a word or two. */
function stateWord(install: Install): string {
  switch (install.kind) {
    case 'ready':
      return '● Ready'
    case 'installing':
      return install.step === 0 ? 'Installing' : `Installing ${install.step}/${STEPS}`
    case 'failed':
      return 'Failed'
    default:
      return 'Not installed'
  }
}

/** A dim line under the state when it needs one: the step, or what to do. */
function stateNote(install: Install, nowS: number): string | undefined {
  switch (install.kind) {
    case 'installing':
      return install.step === 0 ? 'starting…' : `${install.what} · ${Math.max(0, nowS - install.sinceS)} s`
    case 'failed':
      return `at ${install.what} · /search-once:setup`
    case 'none':
      return 'installs at the next session · /search-once:setup'
    default:
      return undefined
  }
}

/** A token count as people read it: 366k, 2.7M, 6M. */
function tokens(count: number): string {
  if (count >= 1_000_000) return `${Number((count / 1_000_000).toFixed(1))}M`
  if (count >= 1_000) return `${Math.round(count / 1_000)}k`
  return String(count)
}

/** The tab's lines from hub_view.py's view (decision 0018: one line per thing, no file paths). */
function viewLines(view: View): { today: string; latest?: [string, string]; topics: string[] } {
  const { today, latest } = view
  const time = latest === null ? '' : (/T(\d{2}:\d{2})/.exec(latest.started)?.[1] ?? '')
  return {
    today: `Today    ${tokens(today.tokens)} of ${tokens(today.cap)} tokens · ${today.runs} run${today.runs === 1 ? '' : 's'}`,
    latest: latest === null ? undefined : [`Latest   ${latest.report}`, `         ${latest.state} · ${time} · ${tokens(latest.tokens)}`],
    topics: view.topics,
  }
}

/** The version in this plugin's plugin.json. */
async function pluginVersion($: EngineInterface): Promise<string> {
  const manifest = JSON.parse(await $.fs.read(`${$.plugin.root}/.claude-plugin/plugin.json`)) as { version?: unknown }
  return typeof manifest.version === 'string' ? manifest.version : 'unknown'
}

/** A briefing notice as automate.py notices prints it (scripts/notice.py). */
interface BriefingNotice {
  id?: string
  level: 'info' | 'success' | 'error'
  title: string
  body?: string
  topic: string
  url?: string
}

let isSending = false

/**
 * Sends the briefing notices an automation run left (one per briefing; topic search-once.briefing.result or
 * .failed, which plugboard's relay carries to the person's phone). `automate.py notices` marks each sent as it
 * prints it, so a notice goes once, from whichever session runs first: the run's own headless session, else the
 * next one. Without a hub it takes nothing: the notices wait for a session that has one.
 */
async function sendNotices($: EngineInterface): Promise<void> {
  if (isSending) return
  isSending = true
  try {
    if ((await hubMode($)) === undefined) return
    const python = await pluginPython($, await dataDir($))
    if (python === undefined) return
    const out = await $.process.run([python, `${$.plugin.root}/scripts/automate.py`, 'notices', '--claim'], { env: await $.process.hookEnv() })
    if (out.exitCode !== 0) return
    let notices: unknown
    try {
      notices = JSON.parse(out.stdout)
    } catch {
      return
    }
    if (!Array.isArray(notices)) return
    for (const one of notices as BriefingNotice[]) {
      if (typeof one?.title !== 'string') continue
      const level = one.level === 'error' ? 'error' : one.level === 'success' ? 'success' : 'info'
      let carried = false
      let hubId = ''
      try {
        const routed = await $.mods.notify({ level, title: one.title, body: one.body, topic: one.topic, url: one.url })
        carried = !routed.held && routed.targets.some(target => target !== 'toast')
        hubId = typeof routed.id === 'string' ? routed.id : ''
      } catch {
        $.ui.toast(one.body ? `${one.title} — ${one.body}` : one.title)
      }
      // The hub's id travels with the message; a phone reply carries it back, so code can tie the reply to its automation.
      if (hubId !== '' && typeof one.id === 'string') {
        await $.process.run([python, `${$.plugin.root}/scripts/automate.py`, 'notices', '--hub-id', one.id, hubId], { env: await $.process.hookEnv() })
      }
      // Sent only once a channel carried it (a run that ends mid-way leaves the rest to the next session); else freed.
      if (typeof one.id === 'string') {
        await $.process.run([python, `${$.plugin.root}/scripts/automate.py`, 'notices', carried ? '--done' : '--return', one.id], { env: await $.process.hookEnv() })
      }
    }
  } finally {
    isSending = false
  }
}

/** One notice when an install seen running in this session ends; the tab redraws. */
async function watchInstall($: EngineInterface): Promise<void> {
  const install = await readInstall($)
  const before = lastKind
  lastKind = install.kind
  if (install.kind === before) return
  isStale = true
  $.ui.invalidate('ui.render')
  if (install.kind === 'ready' || install.kind === 'failed') {
    polling?.cancel()
    polling = undefined
  }
  if (before === undefined || (await hubMode($)) === undefined) return
  if (install.kind === 'ready') {
    await hubNotify($, { level: 'success', title: 'search-once is ready', body: install.seconds === undefined ? 'Its tools are installed.' : `Its tools are installed (${install.seconds} s).` })
  } else if (install.kind === 'failed') {
    await hubNotify($, { level: 'error', title: "search-once: installing its tools failed", body: `At: ${install.what}. Type /search-once:setup to see why and fix it.` })
  }
}

export const register: Register = (on) => {
  on('session.start', async ($, e, next) => {
    lastKind = undefined
    polling?.cancel()
    afterStart($, MOD, async () => {
      await hubHello($, { version: await pluginVersion($) }, { id: TAB, title: 'search-once', order: ORDER })
      await watchInstall($)
      await refresh($)
      await sendNotices($)
      if (lastKind !== 'ready' && lastKind !== 'failed') polling = $.clock.every(POLL_MS, () => void watchInstall($).catch(() => undefined))
    })
    return next(e)
  })

  // `plugin: '*'`: the hub's pane carries plugin mods-hub, and a matcher without `plugin` hears only search-once's
  // own panes (MOD_CONTRACT.md section 7), so the tab would never draw. Only the hub holds the claude-mods id.
  on('ui.render', { plugin: '*', component: 'Pane', requestId: PANEL }, async ($, e, next) => {
    if (!(await hubTabIs($, TAB))) {
      // Read again the next time the tab opens.
      isStale = true
      return next(e)
    }
    if (isStale && !isReading) $.clock.after(0, () => void refresh($).catch(() => undefined))
    const data = tabData
    const { Box, Text } = $.ui.resolve(e)
    if (data === undefined) {
      return (
        <Box flexDirection="column">
          {hubTabBelow(await next(e))}
          <Text key="search-once-reading" dimColor>Reading search-once's state…</Text>
        </Box>
      )
    }
    const nowS = Math.floor((await $.clock.now()) / 1000)
    const lines = data.view === undefined ? undefined : viewLines(data.view)
    const note = stateNote(data.install, nowS)
    return (
      <Box flexDirection="column">
        {hubTabBelow(await next(e))}
        <Box key="search-once-tab" flexDirection="column">
          <Box flexDirection="row" justifyContent="space-between">
            <Text bold>search-once</Text>
            <Text color={data.install.kind === 'ready' ? 'green' : data.install.kind === 'failed' ? 'red' : 'yellow'}>{stateWord(data.install)}</Text>
          </Box>
          {note !== undefined && <Text dimColor>{note}</Text>}
          {data.viewError !== undefined && <Text dimColor>{`Runs not read: ${data.viewError}`}</Text>}
          {lines !== undefined && <Text> </Text>}
          {lines !== undefined && <Text>{lines.today}</Text>}
          {lines?.latest?.map(line => <Text key={`latest-${line}`}>{line}</Text>)}
          {lines !== undefined && lines.topics.length > 0 && <Text> </Text>}
          {lines !== undefined && lines.topics.length > 0 && <Text bold>Recent research</Text>}
          {lines?.topics.map(topic => <Text key={`topic-${topic}`}>{`  ${topic}`}</Text>)}
          <Text> </Text>
          <Text dimColor>Ask for research to start ·</Text>
          <Text dimColor>/search-once:setup to check</Text>
        </Box>
      </Box>
    )
  }).catch(async ($, e, next) =>
    paneFailure($.ui.resolve(e), { title: MOD, failure: next.error, below: await next(e).catch(() => null), onRetry: () => $.ui.invalidate('ui.render') }))

  on('turn.complete', async ($, e, next) => {
    const done = await next(e)
    if (e.agentId !== undefined) return done
    isStale = true
    // After a failure too: /search-once:setup may fix it in this session, and the ready notice should follow.
    if (lastKind !== 'ready') await watchInstall($).catch(() => undefined)
    await sendNotices($).catch(() => undefined)
    return done
  })
}

// #region @vendored shared/hub-client.ts (plugboard 85b4177): edit the source in plugboard, not here.
// mods-hub client (docs/MOD_CONTRACT.md): uses the hub when it is installed, keeps working when it is not.

type HubMods = EngineInterface['mods']

/** Publishes an event on the hub's bus; false when there is no hub or it refused the event. */
async function hubPublish($: EngineInterface, input: Parameters<HubMods['publish']>[0]): Promise<boolean> {
  try {
    await $.mods.publish(input)
    return true
  } catch {
    return false
  }
}

/**
 * Routes a notification through the hub (channels, silent, night, presence), or shows it as a toast when there is
 * no hub: `title — body`, for `fallback.timeoutMs` when given (the toast's own option).
 */
async function hubNotify($: EngineInterface, input: Parameters<HubMods['notify']>[0], fallback: { timeoutMs?: number } = {}): Promise<void> {
  try {
    await $.mods.notify(input)
  } catch {
    const text = input.body === undefined || input.body === '' ? input.title : `${input.title} — ${input.body}`
    if (fallback.timeoutMs === undefined) $.ui.toast(text)
    else $.ui.toast(text, { timeoutMs: fallback.timeoutMs })
  }
}

/** The global mode (presence, silent, night, interaction), or undefined when there is no hub. */
async function hubMode($: EngineInterface): Promise<Awaited<ReturnType<HubMods['mode']>> | undefined> {
  try {
    return await $.mods.mode()
  } catch {
    return undefined
  }
}

/** Announces this mod to the hub, with its panel tab when it has one; call once from `session.start`. */
async function hubHello($: EngineInterface, hello: Parameters<HubMods['hello']>[0], tab?: Parameters<HubMods['registerTab']>[0]): Promise<boolean> {
  try {
    await $.mods.hello(hello)
    if (tab !== undefined) await $.mods.registerTab(tab)
    return true
  } catch {
    return false
  }
}

/** Opens the shared panel on this mod's tab; false when there is no hub (open your own pane then). */
async function hubShowTab($: EngineInterface, id: string): Promise<boolean> {
  try {
    return (await $.mods.showTab({ id })).isPlaced
  } catch {
    return false
  }
}

/**
 * Stops, pauses or resumes the automatic work (`control.stop` / `control.pause` / `control.resume`) in this session
 * or, with `scope: 'all'`, in every session; false when there is no hub (stop what you run yourself then).
 */
async function hubStop($: EngineInterface, input: Parameters<HubMods['stop']>[0]): Promise<boolean> {
  try {
    await $.mods.stop(input)
    return true
  } catch {
    return false
  }
}

/** Puts a fact on the hub's blackboard as `<this mod>.<name>`; false when there is no hub or it refused the fact. */
async function hubShareFact($: EngineInterface, input: Parameters<HubMods['share']>[0]): Promise<boolean> {
  try {
    await $.mods.share(input)
    return true
  } catch {
    return false
  }
}

/** A fact from the hub's blackboard by its full key (`stack-detector.stack`); undefined when there is no hub or no such fact. */
async function hubReadFact($: EngineInterface, key: string): Promise<Awaited<ReturnType<HubMods['read']>> | undefined> {
  try {
    return (await $.mods.read({ key })) ?? undefined
  } catch {
    return undefined
  }
}

/** Whether the shared panel shows tab `id` now; read while drawing, it subscribes the drawing. */
async function hubTabIs($: EngineInterface, id: string): Promise<boolean> {
  const { value } = await $.state.get({ plugin: 'mods-hub', key: 'tab' })
  return value === id
}
/**
 * Runs a mod's start-up work (the hub hello, a first scan, loading what it keeps) once `session.start` has returned,
 * after a short delay staggered by the mod's name (0.15–1.35 s), so ~200 mods sharing one hooks worker do not all wait
 * on the hub, a process or the disk inside the session.start chain (`ran past its 10s budget`). A failure is logged
 * to the debug log. Call it from `session.start` in place of `await work()`; never await the hub there
 * (scripts/check-startup.mjs).
 */
function afterStart($: EngineInterface, mod: string, work: () => Promise<unknown>): void {
  let hash = 7
  for (let i = 0; i < mod.length; i += 1) hash = (hash * 31 + mod.charCodeAt(i)) % 1_200
  $.clock.after(150 + hash, () => {
    void work().catch(error => $.ui.log(`${mod}: start-up work failed: ${error instanceof Error ? error.message : String(error)}`, { to: 'debug' }))
  })
}
// #endregion @vendored shared/hub-client.ts
