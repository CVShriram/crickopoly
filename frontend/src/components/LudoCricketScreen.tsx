import React, { useEffect, useRef, useState } from 'react'
import { api } from '../api'
import { useApp } from '../store'
import { timeAgo } from '../utils'
import type {
  LobbyMember, LudoBlock, LudoCoord, LudoKey, LudoLobby,
  LudoManager, LudoState, LudoStanding, PlayerData,
} from '../types'

/** A landing result as it appears in the snapshot (effect may be a string). */
type LudoLandingView = {
  effect?: unknown
  special?: unknown
  pos?: unknown
  key_id?: unknown
  capture?: unknown
  block_kind?: unknown
}
import { Badge, Button, Empty, Modal, Panel, Tabs } from './UI'

const AVATARS = ['🦁', '🦅', '🐯', '🐋', '🦘', '🦓', '🦉', '🐊']
const COLORS = ['#ff4d5e', '#2fe08a', '#ffd447', '#4aa8ff', '#b794f4', '#ff9f43', '#52ecd0', '#f472b6']
const LUDO_COLORS = ['#ff4d5e', '#2fe08a', '#ffd447', '#4aa8ff']
const PLAYER_OPTIONS = [2, 3, 4, 5, 6]
const DEFAULT_STARTS = [0, 13, 26, 39, 6, 32]
const DEFAULT_CENTER: LudoCoord = { row: 7, col: 7 }

/** 0-based board coordinates, entry order from the ruleset. */
const DEFAULT_TRACK: Array<[number, number]> = [
  [6, 1], [6, 2], [6, 3], [6, 4], [6, 5], [5, 6], [4, 6], [3, 6], [2, 6], [1, 6],
  [0, 6], [0, 7], [0, 8], [1, 8], [2, 8], [3, 8], [4, 8], [5, 8], [6, 9], [6, 10],
  [6, 11], [6, 12], [6, 13], [6, 14], [7, 14], [8, 14], [8, 13], [8, 12], [8, 11], [8, 10],
  [8, 9], [9, 8], [10, 8], [11, 8], [12, 8], [13, 8], [14, 8], [14, 7], [14, 6], [13, 6],
  [12, 6], [11, 6], [10, 6], [9, 6], [8, 5], [8, 4], [8, 3], [8, 2], [8, 1], [8, 0],
  [7, 0], [6, 0],
]

const DEFAULT_HOMES: Array<Array<[number, number]>> = [
  [[6, 7], [5, 7], [4, 7], [3, 7], [2, 7], [1, 7]],
  [[7, 8], [7, 9], [7, 10], [7, 11], [7, 12], [7, 13]],
  [[8, 7], [9, 7], [10, 7], [11, 7], [12, 7], [13, 7]],
  [[7, 6], [7, 5], [7, 4], [7, 3], [7, 2], [7, 1]],
]

/** 1-based CSS grid rectangles for the four 6 × 6 corner bases. */
const BASE_RECTS = [
  { row: 1, col: 1 },
  { row: 1, col: 10 },
  { row: 10, col: 10 },
  { row: 10, col: 1 },
]

const SPECIALS: Array<{ id: string; label: string; icon: string; desc: string }> = [
  { id: 'cash', label: '+150 FC', icon: '💰', desc: 'Collect FC from the bank' },
  { id: 'runs', label: '+50 RUNS', icon: '🏏', desc: 'Add runs to your score' },
  { id: 'free_hit', label: 'ROLL AGAIN', icon: '🎲', desc: 'Take an extra roll' },
  { id: 'shortcut', label: '+5 SQUARES', icon: '⚡', desc: 'Move on; charges apply again' },
  { id: 'wicket_trap', label: '−1 WICKET', icon: '🥵', desc: 'Lose a wicket' },
  { id: 'recovery', label: '+1 WICKET', icon: '🩹', desc: 'Regain a wicket, max 3' },
  { id: 'tax', label: '−50 FC', icon: '🧾', desc: 'Pay the bank, broke if short' },
  { id: 'ghost', label: 'GHOST KEY', icon: '👻', desc: 'Bring one key off the base' },
]

const HELP_LINES = [
  'Roll, choose one of your four keys and race it around the 52-square Ludo track.',
  'A key in the base needs a 6 to enter; the gate starts at your seat’s colour.',
  'Buy an empty block: bowler 300 FC, batsman 120 FC. Specials are not buyable.',
  'Rivals on your bowler block lose a wicket; rivals on your batsman block pay FC and runs.',
  'Cash, runs, a free roll, +5 squares, wickets, tax and a ghost key live on eight specials.',
  'First manager with all 4 keys home and not broke wins. Virtual FC and runs only.',
]

const EVENT_ICONS: Record<string, string> = {
  roll: '🎲', buy: '🏟️', decline: '⏭️', charge: '💸', wicket: '🥵', capture: '⚡',
  move: '🔑', home: '🏠', cash: '💰', runs: '🏏', special: '✨', final: '🏆',
}

const num = (value: unknown): number => {
  const n = Number(value)
  return Number.isFinite(n) ? n : 0
}

const txt = (value: unknown): string => String(value ?? '').trim()

const shortName = (value?: string): string =>
  txt(value).replace(/^the\s+/i, '').split(/[·—–-]/)[0].trim() || '—'

const pad2 = (value: number): string => String(Math.max(0, Math.trunc(value))).padStart(2, '0')

const laneForSeat = (seat: number): number => (seat < 4 ? seat : seat === 4 ? 0 : 2)

const roleTag = (kind?: unknown): string => (kind === 'bowler' ? 'BOWL' : 'BAT')

const roleLabel = (kind?: unknown): string => (kind === 'bowler' ? 'BOWLER' : 'BATSMAN')

const coordOf = (cell: LudoCoord | [number, number] | unknown): LudoCoord => {
  if (Array.isArray(cell)) return { row: num(cell[0]), col: num(cell[1]) }
  const row = (cell || {}) as Record<string, unknown>
  return { row: num(row.row ?? row.r), col: num(row.col ?? row.c) }
}

const amountIn = (value: unknown, fallback: number): number => {
  if (value && typeof value === 'object') {
    const record = value as Record<string, unknown>
    for (const key of ['amount', 'fc', 'runs', 'value']) {
      if (record[key] !== undefined) return num(record[key])
    }
  }
  const match = txt(value).match(/\d+/)
  return match ? Number(match[0]) : num(value) || fallback
}

const specialMeta = (id?: unknown): { label: string; icon: string; desc: string } => {
  const key = txt(id).toLowerCase()
  return SPECIALS.find(item => item.id === key)
    || { label: txt(id).toUpperCase() || 'SPECIAL', icon: '✨', desc: 'Special square' }
}

const blockColor = (block?: LudoBlock): string => {
  if (!block) return '#55708a'
  if (block.kind === 'bowler') return '#ff6b7a'
  if (block.kind === 'batsman') return '#2fe08a'
  return '#63b3ed'
}

function landingTitle(landing: LudoLandingView | null): string {
  if (!landing) return ''
  const raw = txt(landing.effect)
  const effect = raw.toLowerCase().replace(/[\s_-]+/g, ' ').trim()
  const captures = Array.isArray(landing.capture) ? landing.capture.length : landing.capture ? 1 : 0

  if (captures > 0 || effect.includes('capture')) return 'CAPTURED!'
  if (effect.includes('key home') || effect.includes('finished')) return 'KEY HOME!'
  if (effect.includes('home column')) return 'HOME COLUMN'
  if (effect.includes('entered the track')) return 'KEY ON TRACK'
  if (effect.includes('buy offered')) return `BUY OFFER · ${amountIn(raw, 0)} FC`
  if (effect.includes('own block')) return 'OWN BLOCK'
  if (effect.includes('tax')) return `TAX −${amountIn(raw, 50)} FC`
  if (effect.includes('shortcut')) return 'SHORTCUT +5'
  if (effect.includes('ghost')) return 'GHOST KEY!'
  const paid = raw.match(/\bpaid\s+(\d+)\s+fc\b/iu)
  if (paid) return `PAID ${paid[1]} FC + ${paid[1]} RUNS`
  if (effect.includes('recover')) return '+1 WICKET'
  if (effect.includes('wicket')) return 'WICKET!'
  if (effect.includes('free hit') || effect.includes('extra roll')) return 'FREE HIT!'
  if (effect.includes('fc')) return `+${amountIn(raw, 150)} FC`
  if (effect.includes('runs')) return `+${amountIn(raw, 50)} RUNS`
  if (effect.includes('gate') || effect.includes('lap')) return '+100 FC +50 RUNS'
  return txt(landing.block_kind) ? `LANDED ON ${txt(landing.block_kind).toUpperCase()}` : 'LANDED!'
}

function landingBody(landing: LudoLandingView, keys: LudoKey[]): string {
  const key = keys.find(item => String(item.id) === String(landing.key_id))
  const effect = txt(landing.effect)
  const special = specialMeta(landing.special || effect)
  let body = effect
    ? effect.charAt(0).toUpperCase() + effect.slice(1)
    : (special.desc || 'Special square')
  if (Array.isArray(landing.capture) && landing.capture.length > 0) {
    body += ` · ${landing.capture.length} rival key${landing.capture.length === 1 ? '' : 's'} back to base`
  }
  return key ? `${key.name} — ${body}` : body
}

function landingTone(landing: LudoLandingView): string {
  const title = landingTitle(landing)
  if (title.includes('WICKET') || title.includes('TAX') || title.startsWith('PAID')) return 'danger'
  if (title.includes('HOME') || title.includes('RUNS') || title.includes('FC')) return 'good'
  if (title.includes('CAPTURED') || title.includes('FREE HIT') || title.includes('SHORTCUT')) return 'gold'
  return 'info'
}

function progressLabel(key: LudoKey, gate: number): string {
  const distance = num(key.distance)
  if (distance < 0) return 'BASE'
  if (distance >= 58) return 'HOME'
  if (distance >= 52) return `HOME ${distance - 51}/6`
  return `SQUARE ${(gate + distance) % 52}`
}

/* -------------------------------------------------------------------------- */

export function LudoCricketScreen() {
  const { app, dispatch, send, setSession } = useApp()
  const state = app.state as unknown as LudoState | null
  const lobby = state && !state.started ? state as unknown as LudoLobby : null
  const [helpOpen, setHelpOpen] = useState(false)
  const [selectedKeyId, setSelectedKeyId] = useState('')
  const [flash, setFlash] = useState<LudoLandingView | null>(null)
  const [toast, setToast] = useState('')
  const [boardDetail, setBoardDetail] = useState(false)
  const toastTimer = useRef<number | null>(null)
  const rollRef = useRef<() => void>(() => {})
  const selectRef = useRef<(id: string) => void>(() => {})
  const keysRef = useRef<LudoKey[]>([])

  const you = state?.you || app.session?.playerId || ''
  const allKeys: LudoKey[] = state ? Object.values(state.keys || {}) : []
  const managerList: LudoManager[] = state ? Object.values(state.managers || {}) : []
  const managers: LudoManager[] = (() => {
    if (!state) return []
    const byId = new Map(managerList.map(manager => [String(manager.id), manager] as const))
    if (!state.order?.length) return managerList
    return state.order
      .map(id => byId.get(String(id)))
      .filter((manager): manager is LudoManager => Boolean(manager))
  })()

  const seatOf = (pid?: string | null): number => {
    const index = state?.order?.findIndex(id => String(id) === String(pid)) ?? -1
    return index < 0 ? 0 : index
  }
  const gateFor = (pid?: string | null): number => {
    const starts = state?.board?.starts?.length ? state.board.starts : DEFAULT_STARTS
    return num(starts[seatOf(pid)])
  }

  const myKeys = allKeys
    .filter(key => String(key.owner) === String(you))
    .sort((a, b) => {
      const role = (item: LudoKey) => item.kind === 'bowler' ? 0 : 1
      return role(a) - role(b) || txt(a.name).localeCompare(txt(b.name))
    })
  keysRef.current = myKeys
  const myKeyIds = myKeys.map(key => key.id).join('|')
  const selectedKey = myKeys.find(key => key.id === selectedKeyId)
  const myManager: LudoManager | undefined = you ? state?.managers?.[String(you)] : undefined

  useEffect(() => {
    if (!myKeys.length) {
      setSelectedKeyId('')
      return
    }
    const stillMine = myKeys.find(key => key.id === selectedKeyId && num(key.distance) < 58)
    if (stillMine) return
    // Prefer a key already on the track for the automatic choice; a key in the
    // base still works, but it needs a six, which the hint calls out.
    const onTrack = myKeys.find(key => num(key.distance) >= 0 && num(key.distance) < 58)
    const any = myKeys.find(key => num(key.distance) < 58) || myKeys[0]
    setSelectedKeyId((onTrack || any).id)
  }, [myKeyIds, selectedKeyId])

  const currentId = state?.current_player_id
    || (state?.turn_index !== undefined ? state?.order?.[num(state.turn_index)] : undefined)
  const currentManager = currentId ? state?.managers?.[String(currentId)] : undefined
  const isMyTurn = Boolean(
    state?.started && !state.finished && state.phase !== 'over' && you
    && currentId && String(currentId) === String(you),
  )
  const pending = state?.pending || null
  const myPending = Boolean(pending && (!pending.pid || String(pending.pid) === String(you)))
  const rolled = Boolean(state?.rolled)
  const extraRolls = (() => {
    if (state?.extra_rolls && typeof state.extra_rolls === 'object') {
      return num((state.extra_rolls as Record<string, unknown>)[you])
    }
    return num(state?.extra_rolls) || num(myManager?.extra_rolls)
  })()
  const maxWickets = num(myManager?.max_wickets) || 3
  const broke = Boolean(myManager?.broke)
  const out = Boolean(myManager?.out)
  const finished = Boolean(state?.finished || state?.phase === 'over')

  const showToast = (message: string) => {
    setToast(message)
    if (toastTimer.current !== null) window.clearTimeout(toastTimer.current)
    toastTimer.current = window.setTimeout(() => setToast(''), 2600)
  }
  useEffect(() => () => {
    if (toastTimer.current !== null) window.clearTimeout(toastTimer.current)
  }, [])

  /* Board coordinates are 0-based in the server snapshot. Accept 1-based too. */
  const track = [...(state?.board?.track || DEFAULT_TRACK.map(([row, col], pos) => ({ pos, row, col })))]
    .sort((a, b) => num(a.pos) - num(b.pos))
  const zeroBased = track.some(cell => num(cell.row) === 0 || num(cell.col) === 0)
  const offset = zeroBased ? 1 : 0
  const gridCoord = (cell: LudoCoord) => ({ row: num(cell.row) + offset, col: num(cell.col) + offset })
  const homesRaw = state?.board?.homes
    || Object.fromEntries(DEFAULT_HOMES.map((cells, seat) => [String(seat), cells]))
  const center = gridCoord(coordOf(state?.board?.center || DEFAULT_CENTER))

  const blockAt = (pos: number): LudoBlock | undefined => state?.blocks?.[String(pos)]
  const tokenPosition = (key: LudoKey): { pos: number; homeIndex: number; done: boolean } | null => {
    const distance = num(key.distance)
    if (distance < 0) return null
    if (distance >= 58) return { pos: -1, homeIndex: 5, done: true }
    if (distance >= 52) return { pos: -1, homeIndex: distance - 52, done: false }
    return { pos: (gateFor(key.owner) + distance) % 52, homeIndex: -1, done: false }
  }
  const trackTokens = (pos: number): LudoKey[] => allKeys.filter(key => {
    const token = tokenPosition(key)
    return Boolean(token && !token.done && token.homeIndex < 0 && token.pos === pos)
  })
  const homeTokens = (lane: number, index: number): LudoKey[] => allKeys.filter(key => {
    if (laneForSeat(seatOf(key.owner)) !== lane) return false
    const token = tokenPosition(key)
    return Boolean(token && !token.done && token.homeIndex === index)
  })
  const activePos = selectedKey ? tokenPosition(selectedKey) : null
  const landing = state?.last_landing || null
  const landingKey = JSON.stringify(landing)
  const seenLanding = useRef<string>(landingKey)

  useEffect(() => {
    if (!landing) {
      seenLanding.current = ''
      setFlash(null)
      return
    }
    if (landingKey === seenLanding.current) return
    seenLanding.current = landingKey
    setFlash(landing as typeof flash)
    const timer = window.setTimeout(() => setFlash(null), 7000)
    return () => window.clearTimeout(timer)
  }, [landingKey])

  const rollNow = () => {
    if (!state || !app.session) return
    if (state.pending) {
      showToast('Resolve the pending decision first.')
      return
    }
    if (!isMyTurn) {
      showToast('Wait for your turn to roll.')
      return
    }
    const key = myKeys.find(item => item.id === selectedKeyId && num(item.distance) < 58)
      || myKeys.find(item => num(item.distance) < 58)
    send('roll', key ? { key_id: key.id } : {})
  }
  rollRef.current = rollNow
  selectRef.current = id => setSelectedKeyId(id)

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.ctrlKey || event.metaKey || event.altKey) return
      const target = event.target as HTMLElement | null
      if (target && ['INPUT', 'SELECT', 'TEXTAREA'].includes(target.tagName)) return
      if (!app.session || !state || !state.started || finished || helpOpen) return
      if (event.key >= '1' && event.key <= '4') {
        const key = keysRef.current[num(event.key) - 1]
        if (key) selectRef.current(key.id)
      } else if (event.key.toLowerCase() === 'r') {
        event.preventDefault()
        rollRef.current()
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [app.session, state?.started, finished, helpOpen])

  const eventLog: Array<{ type: string; text: string }> = (() => {
    const source: unknown[] = [
      ...(Array.isArray(state?.log) ? state.log : []),
      ...(Array.isArray(state?.events) ? state.events : []),
      ...(app.events || []),
      ...(state?.last_event?.text ? [state.last_event] : []),
    ]
    const seen = new Set<string>()
    return source
      .map(item => {
        const row = (item && typeof item === 'object' ? item : {}) as Record<string, unknown>
        return { type: txt(row.type || row.kind || 'update'), text: txt(row.text).replace(/\s+/g, ' ').slice(0, 120) }
      })
      .filter(entry => {
        if (!entry.text || seen.has(entry.text)) return false
        seen.add(entry.text)
        return true
      })
      .slice(-3)
      .reverse()
  })()

  const standings: LudoStanding[] = (() => {
    const rows = state?.standings?.length ? state.standings : managers.map((manager, index) => ({
      id: manager.id, name: manager.name, avatar: manager.avatar, color: manager.color,
      keys_home: allKeys.filter(key => String(key.owner) === String(manager.id) && num(key.distance) >= 58).length,
      runs: num(manager.runs), fc: num(manager.fc), wickets: num(manager.wickets), rank: index + 1,
    }))
    return [...rows].sort((a, b) => num(a.rank) - num(b.rank))
  })()

  const exit = () => {
    setSession(null)
    dispatch({ type: 'STATE', state: null })
    dispatch({ type: 'JOIN_CODE', code: null })
  }

  /* ------------------------------- board ---------------------------------- */
  const boardCells: React.ReactNode[] = []

  BASE_RECTS.forEach((rect, seat) => {
    const laneManagers = managers.filter(manager => laneForSeat(seatOf(manager.id)) === seat)
    const primary = laneManagers[0]
    const color = primary?.color || LUDO_COLORS[seat]
    const rackKeys = allKeys.filter(key => laneForSeat(seatOf(key.owner)) === seat)
    const homeCount = rackKeys.filter(key => num(key.distance) >= 58).length
    boardCells.push(
      <div
        key={`base-${seat}`}
        className="ludo-base-cell"
        style={{
          gridRow: `${rect.row} / span 6`, gridColumn: `${rect.col} / span 6`,
          '--ludo': color,
        } as React.CSSProperties}
        title={`${laneManagers.map(manager => manager.name).join(' + ') || `Lane ${seat + 1}`} base`}
      >
        <div className="ludo-base-head">
          <span className="ludo-base-avatar">{primary?.avatar || '🏏'}</span>
          <span className="ludo-base-copy">
            <b>{shortName(primary?.name || `Lane ${seat + 1}`)}</b>
            <small>{homeCount}/4 HOME</small>
          </span>
          {laneManagers.length > 1 && <span className="ludo-base-extra">+{laneManagers.length - 1}</span>}
        </div>
        <div className="ludo-base-rack">
          {rackKeys.map(key => (
            <span
              key={key.id}
              className={`ludo-rack-token ${num(key.distance) < 0 ? 'is-in-base' : ''} ${num(key.distance) >= 58 ? 'is-done' : ''} ${key.id === selectedKeyId ? 'is-selected' : ''}`}
              style={{ '--token': key.owner ? state?.managers?.[String(key.owner)]?.color || color : color } as React.CSSProperties}
              title={`${key.name} · ${roleLabel(key.kind)} · ${progressLabel(key, gateFor(key.owner))}`}
            >
              <i />
              <b>{roleTag(key.kind)}</b>
            </span>
          ))}
        </div>
      </div>,
    )
  })

  track.forEach(cell => {
    const pos = num(cell.pos)
    const block = blockAt(pos)
    const tokens = trackTokens(pos)
    // Keep the selected key visible even when several keys share a square.
    const stack = [...tokens].sort((a, b) => Number(b.id === selectedKeyId) - Number(a.id === selectedKeyId))
    const owner = block?.owner ? state?.managers?.[String(block.owner)] : undefined
    const special = block?.kind === 'special' ? specialMeta(block.special) : null
    const label = special ? special.label : shortName(block?.name || roleLabel(block?.kind))
    const price = num(block?.price)
    const grid = gridCoord(cell)
    const isLanding = Boolean(landing && landing.pos !== null && landing.pos !== undefined && num(landing.pos) === pos)
    const isActive = Boolean(activePos && !activePos.done && activePos.homeIndex < 0 && activePos.pos === pos)
    boardCells.push(
      <div
        key={`track-${pos}`}
        className={`ludo-cell ludo-track-cell ${isLanding ? 'is-last-landing' : ''} ${isActive ? 'is-active-key' : ''} ${owner ? 'is-owned' : ''} ${special ? 'is-special' : ''}`}
        style={{
          gridRow: grid.row, gridColumn: grid.col,
          '--block': blockColor(block), '--owner': owner?.color || 'transparent',
        } as React.CSSProperties}
        title={`#${pos} ${label}${owner ? ` · ${owner.name}` : price > 0 ? ` · ${price} FC` : ''}`}
      >
        <span className="ludo-cell-head">
          <b>{block?.icon || special?.icon || '•'}</b>
          <span>{label}</span>
        </span>
        {owner ? (
          <span className="ludo-cell-owner"><i />{owner.avatar || '🏏'}</span>
        ) : price > 0 ? (
          <span className="ludo-cell-price">{price}</span>
        ) : <span className="ludo-cell-gap" />}
        {stack.length > 0 && (
          <span className="ludo-cell-tokens"
            title={stack.map(key => `${key.name} · ${roleLabel(key.kind)}`).join(', ')}>
            <em
              className={`ludo-mini-token ${stack[0].id === selectedKeyId ? 'is-selected' : ''}`}
              style={{ '--token': state?.managers?.[String(stack[0].owner)]?.color || LUDO_COLORS[seatOf(stack[0].owner) % 4] } as React.CSSProperties}
            >{roleTag(stack[0].kind).slice(0, 1)}</em>
            {stack.length > 1 && (
              <em className="ludo-mini-count" title={`${stack.length} keys stacked here`}>
                +{stack.length - 1}
              </em>
            )}
          </span>
        )}
      </div>,
    )
  })

  for (let lane = 0; lane < 4; lane++) {
    const cells = (homesRaw[String(lane)] || DEFAULT_HOMES[lane] || []).map(coordOf)
    if (!cells.length) continue
    const vertical = num(cells[0].col) === num(cells[cells.length - 1].col)
    const rows = cells.map(cell => num(cell.row) + offset)
    const cols = cells.map(cell => num(cell.col) + offset)
    const minRow = Math.min(...rows), maxRow = Math.max(...rows)
    const minCol = Math.min(...cols), maxCol = Math.max(...cols)
    const laneManagers = managers.filter(manager => laneForSeat(seatOf(manager.id)) === lane)
    const color = laneManagers[0]?.color || LUDO_COLORS[lane]
    const ascending = vertical ? num(cells[0].row) <= num(cells[cells.length - 1].row)
      : num(cells[0].col) <= num(cells[cells.length - 1].col)
    boardCells.push(
      <div
        key={`home-${lane}`}
        className="ludo-home-lane"
        style={{
          gridRow: vertical ? `${minRow} / span ${maxRow - minRow + 1}` : `${minRow}`,
          gridColumn: vertical ? `${minCol}` : `${minCol} / span ${maxCol - minCol + 1}`,
          '--ludo': color,
        } as React.CSSProperties}
        title={`${laneManagers.map(manager => manager.name).join(' + ') || `Lane ${lane + 1}`} home column`}
      >
        <div
          className="ludo-home-pips"
          style={{ flexDirection: vertical ? (ascending ? 'column' : 'column-reverse') : (ascending ? 'row' : 'row-reverse') }}
        >
          {cells.map((cell, index) => {
            const tokens = homeTokens(lane, index)
            return (
              <span key={`${num(cell.row)}-${num(cell.col)}-${index}`} className="ludo-home-pip">
                {tokens.length > 0 ? (
                  <>
                    <em
                      className={`ludo-mini-token ${tokens[0].id === selectedKeyId ? 'is-selected' : ''}`}
                      style={{ '--token': state?.managers?.[String(tokens[0].owner)]?.color || color } as React.CSSProperties}
                      title={tokens.map(key => key.name).join(', ')}
                    >{roleTag(tokens[0].kind).slice(0, 1)}</em>
                    {tokens.length > 1 && (
                      <em className="ludo-mini-count" title={`${tokens.length} keys in this lane square`}>
                        +{tokens.length - 1}
                      </em>
                    )}
                  </>
                ) : <i>{index + 1}</i>}
              </span>
            )
          })}
        </div>
      </div>,
    )
  }

  boardCells.push(
    <div key="center" className="ludo-center-cell" style={{ gridRow: center.row, gridColumn: center.col }}>
      <span>🏆</span>
      <small>LUDO</small>
      <b>{state?.dice ?? '—'}</b>
    </div>,
  )

  /* ----------------------------- action bar ------------------------------- */
  let prompt = 'Open the game to join a room'
  let hint = 'Create a room, join with a code, or jump into quick play.'
  if (!app.session) {
    prompt = 'Open the game to join a room'
  } else if (!state) {
    prompt = 'Connecting to the Ludo Cricket room…'
    hint = 'The 15 × 15 board appears as soon as the room loads.'
  } else if (finished) {
    prompt = 'Match complete — champion crowned'
    hint = 'Only the host can start a fresh race.'
  } else if (!state.started || lobby) {
    prompt = 'Waiting for the host to start…'
    hint = 'Share the room code, add bots, then roll out.'
  } else if (myPending && pending?.type === 'buy') {
    const block = blockAt(num(pending.pos))
    const kind = roleLabel(pending.kind)
    prompt = `Buy ${kind}${block?.name ? ` · ${block.name}` : ''} for ${num(pending.price)} FC?`
    hint = pending.kind === 'bowler'
      ? 'Bowler block: rivals lose 1 wicket and pay 40 runs when they land here.'
      : 'Batsman block: rivals pay min(60, their FC) as FC and the same as runs.'
  } else if (pending) {
    const blocker = state.managers?.[String(pending.pid)]?.name || 'The current manager'
    prompt = `${blocker} must buy or skip`
    hint = `A ${roleLabel(pending.kind)} offer for ${num(pending.price)} FC is holding the turn.`
  } else if (isMyTurn && out) {
    prompt = 'You are out — pass the turn'
    hint = 'The server skips this turn; the race ends when a manager gets all four keys home.'
  } else if (isMyTurn && rolled) {
    prompt = `Rolled ${state.dice ?? '—'} — resolving`
    hint = extraRolls > 0 ? `You have ${extraRolls} extra roll${extraRolls === 1 ? '' : 's'} coming.` : 'Charges and bonuses are being applied.'
  } else if (isMyTurn) {
    prompt = 'Your turn — pick a key and roll'
    hint = selectedKey
      ? num(selectedKey.distance) < 0
        ? `${selectedKey.name} is in the base — a 6 brings it onto the gate.`
        : `${selectedKey.name} is ready. Press R or use ROLL DICE.`
      : 'Choose one of your four keys, then roll.'
  } else if (currentManager) {
    prompt = `Waiting for ${currentManager.name}…`
    hint = currentManager.is_bot ? 'Bot turn — it resolves automatically.' : 'The dice pass around the board.'
  }

  /* -------------------------------- render -------------------------------- */
  return (
    <div className="app-shell ludo-shell">
      <header className="topbar slim-header ludo-header">
        <div className="brand">
          <span className="brand-mark">🏏</span>
          <span>
            <strong>LUDO CRICKET MONOPOLY</strong>
            <small>CRICKOPOLY · RULES {num(state?.ruleset || 9)}</small>
          </span>
        </div>
        <div className="ludo-header-meta">
          <Badge tone="gold" icon="#">{state?.code || app.session?.code || '—'}</Badge>
          <Badge tone="blue" icon="🔢">Turn {Math.max(1, num(state?.turn))}</Badge>
          <Badge icon="🎲">{state?.dice ?? '—'}{extraRolls > 0 ? ` +${extraRolls}` : ''}</Badge>
          <Badge tone="green" icon="💰">{num(myManager?.fc).toLocaleString()} FC</Badge>
          <Badge tone="gold" icon="🏏">{num(myManager?.runs)} runs</Badge>
          <Badge icon="🥵">{num(myManager?.wickets)}/{maxWickets} wkts</Badge>
        </div>
        <div className="top-actions">
          <span className={`conn ${app.connected ? 'online' : 'offline'}`}
            title={app.connected ? 'Live connection' : 'Reconnecting…'} />
          <Button variant="subtle" small onClick={() => setHelpOpen(true)}>? Help</Button>
          {app.session && <Button variant="subtle" small onClick={exit}>Exit</Button>}
        </div>
      </header>

      <main className="ludo-main">
        <section className={`ludo-board-wrap ${boardDetail ? 'is-detail' : ''}`} aria-label="Ludo Cricket board">
          <div className="ludo-board">{boardCells}</div>
          <div className="ludo-board-caption">
            <span><i className="ludo-swatch red" /> RED · 0</span>
            <span><i className="ludo-swatch green" /> GREEN · 13</span>
            <span><i className="ludo-swatch yellow" /> YELLOW · 26</span>
            <span><i className="ludo-swatch blue" /> BLUE · 39</span>
            <button type="button" className="ludo-board-toggle" aria-pressed={boardDetail}
              onClick={() => setBoardDetail(value => !value)}>
              {boardDetail ? 'FIT BOARD' : 'DETAILS'}
            </button>
          </div>
        </section>

        <aside className="ludo-side">
          {flash && (
            <div className={`ludo-flash ludo-flash-${landingTone(flash)}`} role="status" aria-live="polite">
              <span>{landingTitle(flash).includes('WICKET') ? '🥵' : landingTitle(flash).includes('HOME') ? '🏠' : landingTitle(flash).includes('CAPTURED') ? '⚡' : '✨'}</span>
              <div><strong>{landingTitle(flash)}</strong><small>{landingBody(flash, allKeys)}</small></div>
            </div>
          )}

          <Panel
            title="Your keys"
            subtitle={myManager?.name || 'Join a room to get four keys'}
            icon="🔑"
            className="ludo-keys-panel"
            action={isMyTurn ? <Badge tone="gold" icon="🎲">YOUR TURN</Badge> : <Badge>MANAGER</Badge>}
          >
            {myKeys.length ? (
              <>
                <div className="ludo-me-head">
                  <span className="ludo-me-avatar" style={{ '--ludo': myManager?.color || LUDO_COLORS[seatOf(you) % 4] } as React.CSSProperties}>
                    {myManager?.avatar || '🏏'}
                  </span>
                  <div className="ludo-me-copy">
                    <strong>{myManager?.name || 'Manager'}</strong>
                    <small>{myManager?.is_bot ? 'BOT' : 'MANAGER'} · KEYS HOME {num(myManager?.finished_keys)}/4</small>
                  </div>
                </div>
                <div className="ludo-me-stats">
                  <span><small>FC</small><b>{num(myManager?.fc).toLocaleString()}</b></span>
                  <span><small>RUNS</small><b>{num(myManager?.runs)}</b></span>
                  <span><small>WKTS</small><b>{num(myManager?.wickets)}/{maxWickets}</b></span>
                </div>
                <div className="ludo-wickets" aria-label={`${num(myManager?.wickets)} wickets remaining`}>
                  {Array.from({ length: Math.min(6, maxWickets) }, (_, index) => (
                    <span key={index} className={index < num(myManager?.wickets) ? 'alive' : ''}>🏏</span>
                  ))}
                </div>
                {broke && <div className="ludo-broke">BROKE — cannot win</div>}
                {out && <div className="ludo-out">ALL OUT — turns skipped until the game ends</div>}
                <div className="ludo-key-list">
                  {myKeys.map(key => {
                    const selected = key.id === selectedKeyId
                    const done = num(key.distance) >= 58
                    return (
                      <button
                        key={key.id}
                        type="button"
                        className={`ludo-key-card ${selected ? 'is-selected' : ''} ${done ? 'is-done' : ''}`}
                        style={{ '--role': key.kind === 'bowler' ? '#ff6b7a' : '#2fe08a' } as React.CSSProperties}
                        aria-pressed={selected}
                        onClick={() => setSelectedKeyId(key.id)}
                        title={`Select ${key.name} for your next roll`}
                      >
                        <span className="ludo-key-role">{roleTag(key.kind)}</span>
                        <span className="ludo-key-info">
                          <strong>{key.name}</strong>
                          <small>{roleLabel(key.kind)} · RATING {num(key.rating)}</small>
                          <em>{progressLabel(key, gateFor(key.owner))}</em>
                        </span>
                        <span className="ludo-key-select">{selected ? 'SELECTED' : 'SELECT'}</span>
                      </button>
                    )
                  })}
                </div>
                <small className="ludo-key-hint">Keys 1–4 select · R rolls · click a card to select</small>
              </>
            ) : <Empty title="No keys yet" text="Join a room to take four cricket keys." />}
          </Panel>

          <Panel title="Standings" subtitle="Keys home · runs · FC" icon="🏆" className="ludo-standings-panel">
            <div className="ludo-table-scroll">
              <table className="data-table ludo-table">
                <thead><tr><th>#</th><th>MANAGER</th><th>KEYS HOME</th><th>RUNS</th><th>FC</th><th>WK</th></tr></thead>
                <tbody>
                  {standings.map(row => (
                    <tr key={row.id} className={String(row.id) === String(you) ? 'is-me' : ''}>
                      <td><span className={`rank ${num(row.rank) === 1 ? 'rank-1' : ''}`}>{num(row.rank)}</span></td>
                      <td><span className="team-color" style={{ background: row.color }} />{row.avatar || '🏏'} {row.name}</td>
                      <td><b>{num(row.keys_home)}/4</b></td>
                      <td>{num(row.runs)}</td>
                      <td>{num(row.fc)}</td>
                      <td>{num(row.wickets)}</td>
                    </tr>
                  ))}
                  {standings.length === 0 && <tr><td colSpan={6}><Empty title="No standings yet" /></td></tr>}
                </tbody>
              </table>
            </div>
          </Panel>

          <Panel title="Special squares" subtitle="All eight effects" icon="✨" className="ludo-legend-panel">
            <div className="ludo-legend">
              {SPECIALS.map(item => (
                <div key={item.id} className="ludo-legend-row">
                  <span>{item.icon}</span>
                  <b>{item.label}</b>
                  <small>{item.desc}</small>
                </div>
              ))}
            </div>
            <div className="ludo-how">
              <strong>HOW TO WIN</strong>
              <p>Get all 4 keys home without going broke. The first manager to do it wins.</p>
            </div>
          </Panel>

          <Panel title="Event log" subtitle="Latest three updates" icon="📢" className="ludo-log-panel">
            <div className="ludo-log-list">
              {eventLog.length === 0 ? (
                <Empty title="No events yet" text="Rolls, buys and captures appear here." />
              ) : eventLog.map((event, index) => (
                <div key={`${event.text}-${index}`} className="ludo-log-row">
                  <span title={event.type}>{EVENT_ICONS[event.type] || '•'}</span>
                  <p>{event.text}</p>
                </div>
              ))}
            </div>
          </Panel>
        </aside>
      </main>

      <div className="ludo-actionbar">
        {myKeys.length > 0 && state && !finished && (
          <div className="ludo-mobile-keys" aria-label="Pick a key">
            {myKeys.map(key => {
              const selected = key.id === selectedKeyId
              const done = num(key.distance) >= 58
              return (
                <button
                  key={key.id}
                  type="button"
                  className={`ludo-mobile-key ${selected ? 'is-selected' : ''} ${done ? 'is-done' : ''}`}
                  style={{ '--role': key.kind === 'bowler' ? '#ff6b7a' : '#2fe08a' } as React.CSSProperties}
                  aria-pressed={selected}
                  onClick={() => setSelectedKeyId(key.id)}
                >
                  <span>{roleTag(key.kind)}</span>
                  <b>{key.name}</b>
                  <em>{progressLabel(key, gateFor(key.owner))}</em>
                </button>
              )
            })}
          </div>
        )}
        <div className="ludo-action-copy"><strong>{prompt}</strong><small>{hint}</small></div>
        <div className="ludo-action-buttons">
          {app.session && state && !finished && (
            myPending && pending?.type === 'buy' ? (
              <>
                <Button variant="gold" className="ludo-action-primary"
                  disabled={num(myManager?.fc) < num(pending.price)}
                  title={num(myManager?.fc) < num(pending.price)
                    ? 'Not enough FC — skip this block' : 'Buy this block'}
                  onClick={() => send('buy', {})}>
                  BUY · {num(pending.price)} FC
                </Button>
                <Button variant="subtle" className="ludo-action-secondary" onClick={() => send('decline', {})}>SKIP</Button>
              </>
            ) : pending ? (
              <span className="ludo-action-status">PENDING — ANSWER FIRST</span>
            ) : isMyTurn ? (
              <>
                <Button variant="gold" className="ludo-action-primary"
                  disabled={!out && !myKeys.some(key => num(key.distance) < 58)}
                  onClick={rollNow} title={out ? 'Pass this skipped turn' : 'Roll the die for your selected key'}>
                  {out ? '⏭️ PASS TURN' : `🎲 ROLL DICE${selectedKey ? ` · ${roleTag(selectedKey.kind)}` : ''}`}
                </Button>
                {rolled && <span className="ludo-die">DIE {state.dice ?? '—'}</span>}
              </>
            ) : (
              <>
                <span className="ludo-action-status">{currentManager?.is_bot ? 'BOT PLAYING…' : 'WAITING…'}</span>
                {state.started && <Button variant="subtle" small onClick={() => send('ping', {})}>PING</Button>}
              </>
            )
          )}
          {(!app.session || !state || finished) && (
            <span className="ludo-action-status">{finished ? 'FINISHED' : 'STANDBY'}</span>
          )}
        </div>
      </div>

      {toast && <div className="ludo-toast" role="status">⚠️ {toast}</div>}
      {helpOpen && <LudoHelpModal onClose={() => setHelpOpen(false)} />}
      {!app.session && <LudoLandingModal />}
      {app.session && !state && (
        <Modal title="Ludo Cricket Monopoly" subtitle="Loading your room…" onClose={() => {}}>
          <Empty title="Connecting to the board" text="The 15 × 15 Ludo cross appears as soon as the lobby loads." />
        </Modal>
      )}
      {app.session && lobby && <LudoLobbyModal lobby={lobby} />}
      {app.session && state && finished && (
        <LudoFinishModal state={state} standings={standings}
          canRestart={app.session.playerId === state.host_id}
          onRestart={() => send('restart', {})} />
      )}
    </div>
  )
}

/* -------------------------------------------------------------------------- */
/*  Help                                                                       */
/* -------------------------------------------------------------------------- */

function LudoHelpModal({ onClose }: { onClose: () => void }) {
  return (
    <Modal title="How to play" subtitle="Ludo Cricket Monopoly in six lines" width="680px" onClose={onClose}>
      <ol className="ludo-help-list">
        {HELP_LINES.map(line => <li key={line}>{line}</li>)}
      </ol>
      <div className="ludo-help-foot">
        <small>Virtual FC and runs only. No deposits, wagering, photos, logos or league branding — player names are factual data.</small>
      </div>
    </Modal>
  )
}

/* -------------------------------------------------------------------------- */
/*  Landing                                                                    */
/* -------------------------------------------------------------------------- */

function LudoLandingModal() {
  const { app, create, join, quick, continueRoom, dispatch, refreshSaved, joinCode } = useApp()
  const [tab, setTab] = useState<'new' | 'join' | 'quick'>(() => joinCode ? 'join' : 'new')
  const [name, setName] = useState(() => localStorage.getItem('fg-name') || 'Manager')
  const [avatar, setAvatar] = useState(() => localStorage.getItem('fg-avatar') || '🦁')
  const [color, setColor] = useState(() => localStorage.getItem('fg-color') || COLORS[0])
  const [code, setCode] = useState(() => joinCode || '')
  const [maxPlayers, setMaxPlayers] = useState(4)
  const [difficulty, setDifficulty] = useState('medium')

  const profile = { name: name.trim() || 'Manager', avatar, color }
  const settings = {
    ruleset: 9,
    game: 'ludo-cricket',
    max_players: maxPlayers,
    difficulty,
    ai_difficulty: difficulty,
  }
  const saved = app.saved.filter(row => {
    const ruleset = (row as { ruleset?: number }).ruleset
    return ruleset === undefined || Number(ruleset) === 9
  })
  const saveProfile = () => {
    localStorage.setItem('fg-name', profile.name)
    localStorage.setItem('fg-avatar', avatar)
    localStorage.setItem('fg-color', color)
  }
  const switchTab = (next: string) => {
    setTab(next as 'new' | 'join' | 'quick')
    if (joinCode) dispatch({ type: 'JOIN_CODE', code: null })
  }

  return (
    <Modal title="Ludo Cricket Monopoly" subtitle="Race four keys. Buy blocks. Bring them home." width="940px"
      onClose={() => {}}>
      <div className="ludo-landing-grid">
        <Panel title="Start or join" subtitle="New room, room code, or instant race" icon="🚀">
          <div className="profile-row">
            <div className="avatar-picker">
              {AVATARS.map(option => (
                <button key={option} type="button" className={avatar === option ? 'active' : ''}
                  onClick={() => setAvatar(option)}>{option}</button>
              ))}
            </div>
            <div className="color-picker">
              {COLORS.map(option => (
                <button key={option} type="button" style={{ background: option }}
                  className={color === option ? 'active' : ''}
                  onClick={() => setColor(option)} aria-label={`Colour ${option}`} />
              ))}
            </div>
          </div>
          <label className="field">
            <span>Manager name</span>
            <input value={name} maxLength={24} onChange={e => setName(e.target.value)}
              placeholder="Your manager name" />
          </label>
          <Tabs active={tab} onChange={switchTab} tabs={[
            { id: 'new', label: 'New room' },
            { id: 'join', label: 'Join code' },
            { id: 'quick', label: 'Quick play' },
          ]} />
          {tab === 'new' && (
            <div className="settings-grid ludo-landing-settings">
              <label className="field"><span>Max players</span>
                <select value={maxPlayers} onChange={e => setMaxPlayers(Number(e.target.value))}>
                  {PLAYER_OPTIONS.map(option => <option key={option} value={option}>{option} managers</option>)}
                </select>
              </label>
              <label className="field"><span>AI difficulty</span>
                <select value={difficulty} onChange={e => setDifficulty(e.target.value)}>
                  <option value="easy">Easy</option>
                  <option value="medium">Medium</option>
                  <option value="hard">Hard</option>
                </select>
              </label>
            </div>
          )}
          {tab === 'join' && (
            <>
              {joinCode && (
                <div className="callout">
                  <strong>Invite code: {joinCode}</strong>
                  <p>Enter your manager name and join with this code. Code-only invites — no links or logins needed.</p>
                </div>
              )}
              <label className="field">
                <span>Room code</span>
                <input className="code-input" value={code} maxLength={8} placeholder="ABCDE"
                  onChange={e => setCode(e.target.value.toUpperCase())} />
              </label>
            </>
          )}
          {tab === 'quick' && (
            <div className="callout">
              <strong>Instant race</strong>
              <p>Three managers, four keys each and two bot rivals. Straight to the Ludo board.</p>
            </div>
          )}
          <div className="button-row">
            {tab === 'new' && <Button onClick={() => { saveProfile(); create({ ...profile, settings }) }}
              disabled={app.busy}>Create room →</Button>}
            {tab === 'join' && <Button onClick={() => {
              saveProfile()
              join(code.trim().toUpperCase(), profile.name, avatar, color)
              dispatch({ type: 'JOIN_CODE', code: null })
            }} disabled={app.busy || code.trim().length < 4}>Join room →</Button>}
            {tab === 'quick' && <Button onClick={() => {
              saveProfile()
              quick({ ...profile, settings: { ...settings, max_players: 3 } })
            }} disabled={app.busy}>Start quick play →</Button>}
          </div>
        </Panel>
        <Panel title="Continue a saved race" subtitle="Progress is saved on the server" icon="💾"
          action={<Button variant="subtle" small onClick={refreshSaved}>Refresh</Button>}>
          {saved.length === 0 ? (
            <div className="empty"><span>💾</span><strong>No saved races yet</strong>
              <p>Create a room and it will appear here.</p></div>
          ) : (
            <div className="saved-list">
              {saved.slice(0, 8).map(row => (
                <button key={row.room_id} type="button" className="saved-row" onClick={() => continueRoom(row)}>
                  <span className="saved-icon">{row.finished ? '🏆' : '🏏'}</span>
                  <span className="saved-info">
                    <strong>{row.winner_name || row.franchises.join(' vs ') || row.code}</strong>
                    <small>{row.code} · Turn {num(row.round)} · {row.franchises.length} managers</small>
                  </span>
                  <span className="saved-time">{timeAgo(row.updated_at)}</span>
                </button>
              ))}
            </div>
          )}
        </Panel>
      </div>
    </Modal>
  )
}

/* -------------------------------------------------------------------------- */
/*  Lobby                                                                      */
/* -------------------------------------------------------------------------- */

function LudoLobbyModal({ lobby }: { lobby: LudoLobby }) {
  const { app, dispatch, send } = useApp()
  const [count, setCount] = useState(2)
  const [copied, setCopied] = useState(false)
  const [ratingId, setRatingId] = useState('')
  const [rating, setRating] = useState(70)
  const members: LobbyMember[] = Array.isArray(lobby.members)
    ? lobby.members
    : Object.values((lobby.members || {}) as unknown as Record<string, LobbyMember>)
  const isHost = lobby.host_id === app.session?.playerId
    || members.some(member => member.is_host && member.id === app.session?.playerId)
  const maxPlayers = num(lobby.settings?.max_players) || 4
  const difficulty = txt(lobby.settings?.difficulty || lobby.settings?.ai_difficulty || 'medium')
  const settings = {
    ruleset: 9,
    game: 'ludo-cricket',
    max_players: maxPlayers,
    difficulty,
    ai_difficulty: difficulty,
  }
  const players: PlayerData[] = (lobby.gamedata?.players || app.gamedata?.players || []) as PlayerData[]
  const playersKey = players.map(player => player.id).join('|')

  useEffect(() => {
    if (ratingId || !players.length) return
    setRatingId(players[0].id)
    setRating(num(players[0].overall))
  }, [playersKey, ratingId])

  const run = async (call: () => Promise<unknown>) => {
    if (!app.session) return
    dispatch({ type: 'BUSY', busy: true })
    try {
      const next = await call()
      if (next && typeof next === 'object') dispatch({ type: 'STATE', state: next as any })
    } catch (error: any) {
      dispatch({ type: 'ERROR', error: error?.message || 'Lobby update failed' })
    } finally {
      dispatch({ type: 'BUSY', busy: false })
    }
  }
  const patch = (next: Record<string, unknown>) =>
    run(() => api.updateSettings(lobby.code, app.session!.playerId, { ...settings, ...next }))
  const copyCode = () => {
    navigator.clipboard?.writeText(lobby.code).then(() => {
      setCopied(true)
      window.setTimeout(() => setCopied(false), 1800)
    }).catch(() => dispatch({ type: 'ERROR', error: `Room code: ${lobby.code}` }))
  }

  return (
    <Modal title="Ludo Cricket lobby" subtitle="Invite managers, add bots, then start the race" width="900px"
      onClose={() => {}}>
      <div className="ludo-lobby-grid">
        <Panel title="Managers" subtitle={`${members.length}/${maxPlayers} seats filled`} icon="🏏">
          <div className="ludo-code-display">
            <small>ROOM CODE</small>
            <strong>{lobby.code}</strong>
            <span>Share the code only — no links or logins needed.</span>
            <small className="ludo-invite-format">Invite format: ?code={lobby.code}&amp;join=1 (code only)</small>
            <Button variant="subtle" small onClick={copyCode}>{copied ? '✓ Copied code' : 'Copy code'}</Button>
          </div>
          <div className="member-list">
            {members.map(member => (
              <div key={member.id} className="member-row">
                <span className="ludo-lobby-avatar"
                  style={{ '--ludo': member.color || '#c8a24b' } as React.CSSProperties}>
                  {member.avatar || '🏏'}
                </span>
                <div className="member-name"><strong>{member.name}</strong>
                  <small>{member.is_bot ? `${member.difficulty || difficulty} AI manager` : 'Human manager'}</small></div>
                {member.is_host && <Badge tone="gold">HOST</Badge>}
                {member.is_bot && <Badge tone="blue">BOT</Badge>}
              </div>
            ))}
          </div>
        </Panel>
        <Panel title="Host settings" subtitle={isHost ? 'Only the host can edit these' : 'Waiting for the host'} icon="⚙️">
          <div className="two-col">
            <label className="field"><span>Max players</span>
              <select disabled={!isHost || app.busy} value={maxPlayers}
                onChange={e => patch({ max_players: Number(e.target.value) })}>
                {PLAYER_OPTIONS.map(option => <option key={option} value={option}>{option} managers</option>)}
              </select>
            </label>
            <label className="field"><span>AI difficulty</span>
              <select disabled={!isHost || app.busy} value={difficulty}
                onChange={e => patch({ difficulty: e.target.value, ai_difficulty: e.target.value })}>
                <option value="easy">Easy</option>
                <option value="medium">Medium</option>
                <option value="hard">Hard</option>
              </select>
            </label>
          </div>
          <div className="bot-setup">
            <label className="field"><span>How many bots?</span>
              <input type="number" min={1} max={Math.max(1, maxPlayers - members.length)} value={count}
                onChange={e => setCount(Math.max(1, Math.min(maxPlayers, num(e.target.value))))} />
            </label>
            <Button variant="subtle" block disabled={!isHost || app.busy || members.length >= maxPlayers}
              onClick={() => run(() => api.addBots(lobby.code, app.session!.playerId, count, difficulty))}>
              ＋ Add bots
            </Button>
          </div>
          <div className="ludo-rating-setup">
            <small>Host data edit · re-rate a real cricketer (board blocks stay fixed)</small>
            <select disabled={!isHost || app.busy || !players.length} value={ratingId}
              onChange={e => setRatingId(e.target.value)}>
              {!players.length && <option value="">No player data loaded</option>}
              {players.map(player => <option key={player.id} value={player.id}>{player.name}</option>)}
            </select>
            <div className="ludo-rating-row">
              <input type="number" min={1} max={99} disabled={!isHost || app.busy || !ratingId}
                value={rating} onChange={e => setRating(Math.max(1, Math.min(99, num(e.target.value))))} />
              <Button variant="subtle" disabled={!isHost || app.busy || !ratingId}
                onClick={() => send('admin_update', {
                  overrides: { players: { [ratingId]: { overall: rating } } },
                })}>Apply rating</Button>
            </div>
          </div>
          {isHost && (
            <div className="start-block">
              {members.length < 2 && <small>Add at least one more manager or bot.</small>}
              <Button variant="gold" block disabled={app.busy || members.length < 2}
                onClick={() => run(() => api.startRoom(lobby.code, app.session!.playerId))}>
                🏏 Start race
              </Button>
            </div>
          )}
        </Panel>
      </div>
    </Modal>
  )
}

/* -------------------------------------------------------------------------- */
/*  Finish                                                                     */
/* -------------------------------------------------------------------------- */

function LudoFinishModal({ state, standings, canRestart, onRestart }: {
  state: LudoState
  standings: LudoStanding[]
  canRestart: boolean
  onRestart: () => void
}) {
  const championId = state.winner_id || standings[0]?.id
  const champion = standings.find(row => String(row.id) === String(championId))
  const championManager = championId ? state.managers?.[String(championId)] : undefined
  const championName = champion?.name || championManager?.name || 'Champion'
  const homeCount = num(champion?.keys_home)

  return (
    <Modal title="Race complete" subtitle="Four keys home, without going broke" width="760px" onClose={() => {}}>
      <div className="ludo-champion">
        <span>🏆</span>
        <small>CHAMPION</small>
        <h2>{championName}</h2>
        <p>{homeCount}/4 keys home · {num(champion?.runs)} runs · {num(champion?.fc)} FC</p>
      </div>
      <div className="ludo-table-scroll">
        <table className="data-table ludo-table ludo-result-table">
          <thead><tr><th>#</th><th>MANAGER</th><th>KEYS HOME</th><th>RUNS</th><th>FC</th><th>WK</th></tr></thead>
          <tbody>
            {standings.map(row => (
              <tr key={row.id} className={String(row.id) === String(championId) ? 'champion' : ''}>
                <td><span className={`rank ${num(row.rank) === 1 ? 'rank-1' : ''}`}>{num(row.rank)}</span></td>
                <td><span className="team-color" style={{ background: row.color }} />{row.name}</td>
                <td><b>{num(row.keys_home)}/4</b></td>
                <td>{num(row.runs)}</td>
                <td>{num(row.fc)}</td>
                <td>{num(row.wickets)}</td>
              </tr>
            ))}
            {standings.length === 0 && (
              <tr><td colSpan={6}><Empty title="No final table" text="Standings arrive with the final snapshot." /></td></tr>
            )}
          </tbody>
        </table>
      </div>
      <div className="ludo-modal-foot">
        <small>{canRestart ? 'Play again starts a fresh race for every manager.'
          : 'Only the host can start a new race.'}</small>
        <Button variant="gold" onClick={onRestart} disabled={!canRestart}>Play again</Button>
      </div>
    </Modal>
  )
}
