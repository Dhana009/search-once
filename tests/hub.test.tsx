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
  research_root: '/r',
  today: { tokens: 1_302_801, cap: 6_000_000, runs: [{ topic: 'web-tools', run: 'tools-20261205-112703', state: 'done', tokens: 328_425 }] },
  front_doors: [{ topic: 'web-tools', run: 'tools-20261205-112703', path: '/r/web-tools/notes/tools-20261205-112703/index.md' }],
}

/** A path as these stand-ins spell it: Windows hands them over as D:\\data\\…, Mac and Linux as /data/…. */
function posix(path: string): string {
  return path.replace(/\\/g, '/').replace(/^[A-Za-z]:/, '')
}

/** The machine the module sees; `files` and `folders` can change during a test. */
function standIn(on: On, files: Record<string, string>, folders: Record<string, string[]>, ran: string[][] = []): void {
  on('process.hookEnv', () => ({ value: { CLAUDE_PLUGIN_DATA: DATA } }))
  on('clock.now', () => ({ value: NOW }))
  on('fs.read', (_$, e) => {
    const path = posix(e.path)
    if (path.endsWith('.claude-plugin/plugin.json')) return { value: '{"version": "0.3.0"}' }
    if (path.endsWith('/deps/requirements.lock')) return { value: LOCK }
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
    return { value: { exitCode: 0, stdout: JSON.stringify(VIEW), stderr: '', isStdoutTruncated: false, isStderrTruncated: false } }
  })
  on('session.start', (_, e) => ({ cwd: e.cwd }))
  on('turn.complete', () => ({ text: '' }))
}

const READY = { [`${DATA}/install.state`]: 'done 2026-12-05 09:58 54\n', [`${DATA}/requirements.lock`]: LOCK }
const INSTALLING = { [`${DATA}/install.state`]: `step 2 ${NOW / 1000 - 40} Python 3.12\n` }
const PYTHON = { [`${DATA}/venv/bin`]: ['python'] }
const TURN = { answer: '', durationMs: 1, isAborted: false, turnId: 't1', reason: 'answer' } as never

test('the tab shows the install, today and the front doors, with plugboard', async ($, on) => {
  const hub = fakeHub(on)
  const ran: string[][] = []
  standIn(on, READY, { [`${DATA}/venv/bin`]: ['python'] }, ran)
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })
  hub.tab = 'search-once'
  for (const surface of ['terminal', 'desktop'] as const) {
    const ui = await $.ui.mount({ ...PANEL, surface })
    expect((await ui.find({ type: 'Text', text: /^Ready/ }))?.text).toBe('Ready: its tools are installed (2026-12-05 09:58, in 54 s).')
    expect((await ui.find({ type: 'Text', text: /^Today/ }))?.text).toBe('Today: 1.3M of 6.0M tokens · 1 run')
    expect((await ui.find({ type: 'Text', text: /^11:27/ }))?.text).toBe('11:27 tools (web-tools) · done · 328k')
    expect((await ui.find({ type: 'Text', text: /^In / }))?.text).toBe('In /r:')
    expect((await ui.find({ type: 'Text', text: /index\.md$/ }))?.text).toBe('web-tools/notes/tools-20261205-112703/index.md')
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
  expect((await ui.find({ type: 'Text', text: /^Installing/ }))?.text).toBe('Installing its tools: step 2 of 3, Python 3.12, for 40 s so far.')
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
  standIn(on, { [`${DATA}/requirements.lock`]: LOCK }, PYTHON)
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })
  hub.tab = 'search-once'
  const ui = await $.ui.mount({ ...PANEL, surface: 'terminal' })
  expect((await ui.find({ type: 'Text', text: /^Ready/ }))?.text).toBe('Ready: its tools are installed.')
  await ui.unmount()
})

test('an installed lock from an older version is not ready', async ($, on) => {
  const hub = fakeHub(on)
  standIn(on, { ...READY, [`${DATA}/requirements.lock`]: 'an older lock' }, PYTHON)
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })
  hub.tab = 'search-once'
  const ui = await $.ui.mount({ ...PANEL, surface: 'terminal' })
  expect(await ui.find({ type: 'Text', text: /^Ready/ })).toBeUndefined()
  await ui.unmount()
})

test('another tab of the panel is left to the hub', async ($, on) => {
  const hub = fakeHub(on)
  standIn(on, READY, PYTHON)
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })
  hub.tab = 'home'
  const ui = await $.ui.mount({ ...PANEL, surface: 'terminal' })
  expect(await ui.find({ type: 'Text', text: /^Ready/ })).toBeUndefined()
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
  expect(await ui.find({ type: 'Text', text: /^Ready/ })).toBeUndefined()
  await ui.unmount()
  expect(toasts).toEqual([])
})
