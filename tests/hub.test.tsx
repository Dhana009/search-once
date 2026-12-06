/**
 * The search-once tab in plugboard's panel and the install notices, with a stand-in hub (tests/hub.ts, plugboard's
 * shared/testing/hub.ts) and a stand-in data folder, and search-once without plugboard.
 * Run: claude plugin test .
 */
import { expect, test } from 'claude-code/testing'
import type { On } from 'claude-code'

import { fakeHub } from './hub'

const DATA = '/data/search-once-search-once'
const NOW = Date.parse('2026-12-05T10:00:00Z')
const LOCK = 'pdfplumber==0.11.11 --hash=sha256:aa\n'
// The panel is the hub's pane; the live engine sets plugin mods-hub there.
const PANEL = {
  plugin: 'mods-hub',
  component: 'Pane',
  requestId: 'claude-mods',
  props: { title: 'Claude Mods', isFocused: false, bodyColumns: 100, placement: 'dock', scroll: { offset: 0, bodyRows: 40 }, view: {} },
} as const
const VIEW = {
  today: { tokens: 1_302_801, cap: 6_000_000, runs: 5 },
  latest: { topic: 'web-tools', report: 'page-to-markdown-tools', state: 'stopped', started: '2026-12-05T12:25:01', tokens: 366_376 },
  topics: ['free-web-to-markdown', 'agent-failures-q1-pilot'],
}

/** A path as these stand-ins spell it: Windows hands them over as D:\\data\\…, Mac and Linux as /data/…. */
function posix(path: string): string {
  return path.replace(/\\/g, '/').replace(/^[A-Za-z]:/, '')
}

/** The machine the module sees; `files` and `folders` can change during a test. */
function standIn(on: On, files: Record<string, string>, folders: Record<string, string[]>, ran: string[][] = [], notices: unknown[][] = []): void {
  on('process.hookEnv', () => ({ value: { CLAUDE_PLUGIN_DATA: DATA } }))
  on('clock.now', () => ({ value: NOW }))
  on('fs.read', (_$, e) => {
    const path = posix(e.path)
    if (path.endsWith('.claude-plugin/plugin.json')) return { value: '{"version": "0.3.0"}' }
    if (path.endsWith('/deps/requirements.lock')) return { value: LOCK }
    if (path.endsWith('/deps/obscura.txt')) return { value: '# Obscura\nversion v0.2.8\nx86_64-linux abc\n' }
    const text = files[path]
    if (text === undefined) throw new Error(`no such file: ${path}`)
    return { value: text }
  })
  on('fs.list', (_$, e) => {
    const names = folders[posix(e.path)]
    if (names === undefined) throw new Error('no such folder')
    return { value: names.map(name => ({ name, kind: 'file' as const, isLink: false, size: 1, mtimeMs: 0 })) }
  })
  on('process.run', (_$, e) => {
    ran.push(e.argv.map(posix))
    // automate.py notices gives each waiting notice once, as the real one marks them sent.
    const stdout = e.argv.includes('notices') ? JSON.stringify(notices.shift() ?? []) : JSON.stringify(VIEW)
    return { value: { exitCode: 0, stdout, stderr: '', isStdoutTruncated: false, isStderrTruncated: false } }
  })
  on('session.start', (_, e) => ({ cwd: e.cwd }))
  on('turn.complete', () => ({ text: '' }))
}

const OBSCURA = { [`${DATA}/obscura/version`]: 'v0.2.8\n' }
const READY = { [`${DATA}/install.state`]: 'done 2026-12-05 09:58 54\n', [`${DATA}/requirements.lock`]: LOCK, ...OBSCURA }
const INSTALLING = { [`${DATA}/install.state`]: `step 2 ${NOW / 1000 - 40} Python 3.12\n` }
const PYTHON = { [`${DATA}/venv/bin`]: ['python'] }
const TURN = { answer: '', durationMs: 1, isAborted: false, turnId: 't1', reason: 'answer' } as never

test('the tab is short: the state, today, the latest run and the recent topics, with plugboard', async ($, on) => {
  const hub = fakeHub(on)
  const ran: string[][] = []
  standIn(on, READY, { [`${DATA}/venv/bin`]: ['python'] }, ran)
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })
  hub.tab = 'search-once'
  for (const surface of ['terminal', 'desktop'] as const) {
    const ui = await $.ui.mount({ ...PANEL, surface })
    // Guards: a tab too cluttered to read (DJ: "this is too clutered unabler to understand"; decision 0018).
    expect((await ui.find({ type: 'Text', text: /Ready$/ }))?.text).toBe('● Ready')
    expect((await ui.find({ type: 'Text', text: /^Today/ }))?.text).toBe('Today    1.3M of 6M tokens · 5 runs')
    expect((await ui.find({ type: 'Text', text: /^Latest/ }))?.text).toBe('Latest   page-to-markdown-tools')
    expect((await ui.find({ type: 'Text', text: /stopped ·/ }))?.text).toBe('         stopped · 12:25 · 366k')
    expect((await ui.find({ type: 'Text', text: /free-web-to-markdown/ }))?.text).toBe('  free-web-to-markdown')
    expect(await ui.find({ type: 'Text', text: /\w\/\w/ })).toBeUndefined()  // no file paths
    expect(await ui.find({ type: 'Text', text: /^.{43,}$/ })).toBeUndefined()  // fits the narrow panel
    await ui.unmount()
  }
  expect(hub.tabs.map(tab => [tab.id, tab.title])).toEqual([['search-once', 'search-once']])
  expect(ran[0]?.[0]).toBe(`${DATA}/venv/bin/python`)
  expect(ran[0]?.[1]?.endsWith('/scripts/hub_view.py')).toBe(true)
})

test("on Windows the plugin's Python is venv/Scripts/python.exe", async ($, on) => {
  const hub = fakeHub(on)
  const ran: string[][] = []
  standIn(on, READY, { [`${DATA}/venv/Scripts`]: ['python.exe'] }, ran)
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })
  hub.tab = 'search-once'
  const ui = await $.ui.mount({ ...PANEL, surface: 'terminal' })
  expect(await ui.find({ type: 'Text', text: /^Today/ })).toBeDefined()
  await ui.unmount()
  expect(ran[0]?.[0]).toBe(`${DATA}/venv/Scripts/python.exe`)
})

test('while installing, the tab says the step and runs nothing', async ($, on) => {
  const hub = fakeHub(on)
  const ran: string[][] = []
  standIn(on, INSTALLING, { [DATA]: ['installing', 'install.state'] }, ran)
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })
  hub.tab = 'search-once'
  const ui = await $.ui.mount({ ...PANEL, surface: 'terminal' })
  expect((await ui.find({ type: 'Text', text: /^Installing/ }))?.text).toBe('Installing 2/3')
  expect((await ui.find({ type: 'Text', text: /^Python/ }))?.text).toBe('Python 3.12 · 40 s')
  expect(await ui.find({ type: 'Text', text: /^Today/ })).toBeUndefined()
  await ui.unmount()
  expect(ran).toEqual([])
})

test('an install that ends in this session sends one notice through the hub', async ($, on) => {
  const hub = fakeHub(on)
  const files: Record<string, string> = { ...INSTALLING }
  const folders: Record<string, string[]> = { [DATA]: ['installing'] }
  standIn(on, files, folders)
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })
  await $.turn.complete(TURN)
  expect(hub.notified).toEqual([])
  Object.assign(files, READY)
  folders[DATA] = []
  Object.assign(folders, PYTHON)
  await $.turn.complete(TURN)
  await $.turn.complete(TURN)
  expect(hub.notified.map(one => [one.level, one.title])).toEqual([['success', 'search-once is ready']])
})

test('a failed install sends an error notice that names the step', async ($, on) => {
  const hub = fakeHub(on)
  const files: Record<string, string> = { ...INSTALLING }
  const folders: Record<string, string[]> = { [DATA]: ['installing'] }
  standIn(on, files, folders)
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })
  await $.turn.complete(TURN)
  files[`${DATA}/install.state`] = 'failed uv, the installer\n'
  folders[DATA] = []
  await $.turn.complete(TURN)
  expect(hub.notified.map(one => [one.level, one.body])).toEqual([['error', 'At: uv, the installer. Type /search-once:setup to see why and fix it.']])
})

test('an install fixed after a failure, in the same session, sends the ready notice too', async ($, on) => {
  const hub = fakeHub(on)
  const files: Record<string, string> = { ...INSTALLING }
  const folders: Record<string, string[]> = { [DATA]: ['installing'] }
  standIn(on, files, folders)
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })
  await $.turn.complete(TURN)
  files[`${DATA}/install.state`] = 'failed uv, the installer\n'
  folders[DATA] = []
  await $.turn.complete(TURN)
  Object.assign(files, READY)
  folders[`${DATA}/venv/bin`] = ['python']
  await $.turn.complete(TURN)
  expect(hub.notified.map(one => one.level)).toEqual(['error', 'success'])
})

test('an install already done when the session starts sends nothing', async ($, on) => {
  const hub = fakeHub(on)
  standIn(on, READY, PYTHON)
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })
  await $.turn.complete(TURN)
  expect(hub.notified).toEqual([])
})

test('an install made before install.state existed is ready', async ($, on) => {
  const hub = fakeHub(on)
  standIn(on, { [`${DATA}/requirements.lock`]: LOCK, ...OBSCURA }, PYTHON)
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })
  hub.tab = 'search-once'
  const ui = await $.ui.mount({ ...PANEL, surface: 'terminal' })
  expect((await ui.find({ type: 'Text', text: /Ready$/ }))?.text).toBe('● Ready')
  await ui.unmount()
})

test('an installed lock from an older version is not ready', async ($, on) => {
  const hub = fakeHub(on)
  standIn(on, { ...READY, [`${DATA}/requirements.lock`]: 'an older lock' }, PYTHON)
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })
  hub.tab = 'search-once'
  const ui = await $.ui.mount({ ...PANEL, surface: 'terminal' })
  expect(await ui.find({ type: 'Text', text: /Ready$/ })).toBeUndefined()
  await ui.unmount()
})

test('another tab of the panel is left to the hub', async ($, on) => {
  const hub = fakeHub(on)
  standIn(on, READY, PYTHON)
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })
  hub.tab = 'home'
  const ui = await $.ui.mount({ ...PANEL, surface: 'terminal' })
  expect(await ui.find({ type: 'Text', text: /Ready$/ })).toBeUndefined()
  await ui.unmount()
})

test('without plugboard search-once starts, draws nothing and sends no toast of its own', async ($, on) => {
  const files: Record<string, string> = { ...INSTALLING }
  const folders: Record<string, string[]> = { [DATA]: ['installing'] }
  const toasts: string[] = []
  on('ui.toast', (_$, e) => { toasts.push(String(e.text)); return { value: undefined } })
  standIn(on, files, folders)
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })
  Object.assign(files, READY)
  folders[DATA] = []
  Object.assign(folders, PYTHON)
  await $.turn.complete(TURN)
  const ui = await $.ui.mount({ ...PANEL, surface: 'terminal' })
  expect(await ui.find({ type: 'Text', text: /Ready$/ })).toBeUndefined()
  await ui.unmount()
  expect(toasts).toEqual([])
})

test('a briefing sends one notice through the hub, with its topic for the relay, and never twice', async ($, on) => {
  const hub = fakeHub(on)
  const notices = [[], [{ level: 'info', title: 'ai-briefing: 2 picks', body: '9 · Tool A\n7 · Tool B', topic: 'search-once.briefing.result', url: '/r/ai/quick/x.md' },
    { level: 'error', title: 'other: run failed', body: 'why. fix', topic: 'search-once.briefing.failed' }]]
  standIn(on, READY, PYTHON, [], notices)
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: false })
  await $.turn.complete(TURN)
  await $.turn.complete(TURN)
  // Guards: a briefing that never reaches the person's phone, or reaches it twice (design automations.md, section 8).
  expect(hub.notified.map(one => [one.level, one.title, one.topic])).toEqual([
    ['info', 'ai-briefing: 2 picks', 'search-once.briefing.result'],
    ['error', 'other: run failed', 'search-once.briefing.failed'],
  ])
  expect(hub.notified[0]?.url).toBe('/r/ai/quick/x.md')
})

test('the id the hub gives a briefing notice is kept, so a phone reply finds its automation', async ($, on) => {
  fakeHub(on)
  const ran: string[][] = []
  standIn(on, READY, PYTHON, ran, [[{ id: 'a1', level: 'success', title: '1/1 Tool A', body: 'https://a.dev', topic: 'search-once.briefing.result' }]])
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: false })
  await $.turn.complete(TURN)
  // Guards: a reply on the phone that cannot be tied to its automation (relay sends back the hub's id, not ours).
  expect(ran.some(argv => argv.slice(-4).join(' ') === 'notices --hub-id a1 n1')).toBe(true)
})

test('without plugboard briefing notices are not taken: they wait for a session with the hub', async ($, on) => {
  const ran: string[][] = []
  standIn(on, READY, PYTHON, ran, [[{ level: 'info', title: 't', topic: 'search-once.briefing.result' }]])
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: false })
  await $.turn.complete(TURN)
  // Guards: a notice marked sent while nothing could carry it.
  expect(ran.some(argv => argv.includes('notices'))).toBe(false)
})
