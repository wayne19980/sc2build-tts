import type { FolderInfo, FolderTreeNode, Race } from '../types-analysis'
import { raceFromName } from '../data/catalog'

const CANONICAL_ORDER: Record<Race, number> = { T: 0, P: 1, Z: 2 }

export const MERGED_MATCHUPS = ['TvT', 'TvP', 'TvZ', 'PvP', 'PvZ', 'ZvZ'] as const

export function matchupsForRace(race: Race | null): string[] {
  if (!race) return [...MERGED_MATCHUPS]
  if (race === 'T') return ['TvT', 'TvP', 'TvZ']
  if (race === 'P') return ['PvP', 'PvT', 'PvZ']
  return ['ZvZ', 'ZvT', 'ZvP']
}

export function parseMatchup(matchup: string): [Race, Race] | null {
  const match = /^([PTZ])v([PTZ])$/i.exec(matchup.trim())
  if (!match) return null
  return [match[1].toUpperCase() as Race, match[2].toUpperCase() as Race]
}

export function flipMatchupForRace(matchup: string | null, nextRace: Race | null): string | null {
  if (!matchup) return null
  const pair = parseMatchup(matchup)
  if (!pair) return null
  if (!nextRace) {
    const sorted = [...pair].sort((a, b) => CANONICAL_ORDER[a] - CANONICAL_ORDER[b])
    return `${sorted[0]}v${sorted[1]}`
  }
  if (pair[0] === nextRace) return `${pair[0]}v${pair[1]}`
  if (pair[1] === nextRace) return `${pair[1]}v${pair[0]}`
  return null
}

export function opponentRaceFor(
  perspectiveRace: Race | null,
  matchup: string | null,
): Race | null {
  if (!matchup) return null
  const pair = parseMatchup(matchup)
  if (!pair) return null
  if (!perspectiveRace) return null
  if (pair[0] === perspectiveRace) return pair[1]
  if (pair[1] === perspectiveRace) return pair[0]
  return null
}

interface MinimalPlayer {
  race: string | null
  name?: string
  is_winner?: boolean
}

export function gameMatchup(
  players: MinimalPlayer[],
  perspectiveRace: Race | null = null,
): string {
  const pair = players.slice(0, 2).map((player) => raceFromName(player.race))
  if (pair.length < 2 || !pair[0] || !pair[1]) return '?'
  const [r1, r2] = pair
  if (perspectiveRace) {
    if (r1 === perspectiveRace) return `${r1}v${r2}`
    if (r2 === perspectiveRace) return `${r2}v${r1}`
  }
  const sorted = [r1, r2].sort((a, b) => CANONICAL_ORDER[a] - CANONICAL_ORDER[b])
  return `${sorted[0]}v${sorted[1]}`
}

export function matchesPerspectiveAndMatchup(
  players: MinimalPlayer[],
  perspectiveRace: Race | null,
  matchup: string | null,
): boolean {
  const pair = players.slice(0, 2).map((player) => raceFromName(player.race))
  if (perspectiveRace && !pair.includes(perspectiveRace)) {
    return false
  }
  if (!matchup) return true
  const expected = parseMatchup(matchup)
  if (!expected) return true
  if (pair.length < 2 || !pair[0] || !pair[1]) return false
  const [a, b] = expected
  const [p1, p2] = pair
  if (perspectiveRace) {
    const opp = a === perspectiveRace ? b : a
    return (
      (p1 === perspectiveRace && p2 === opp) ||
      (p2 === perspectiveRace && p1 === opp)
    )
  }
  return (p1 === a && p2 === b) || (p1 === b && p2 === a)
}

export function normalizePathKey(path: string): string {
  return path.replace(/\//g, '\\').replace(/\\+$/, '').toLowerCase()
}

function isStrictSubpath(childPath: string, parentPath: string): boolean {
  const child = normalizePathKey(childPath)
  const parent = normalizePathKey(parentPath)
  if (!child || !parent || child === parent) return false
  return child.startsWith(`${parent}\\`)
}

export function buildFolderTree(folders: FolderInfo[]): FolderTreeNode[] {
  const sorted = [...folders].sort((a, b) => {
    const diff = normalizePathKey(a.path).length - normalizePathKey(b.path).length
    if (diff !== 0) return diff
    return a.name.localeCompare(b.name, 'zh')
  })

  const nodesById = new Map<number, FolderTreeNode>()
  for (const folder of sorted) {
    nodesById.set(folder.id, {
      ...folder,
      parentId: null,
      depth: 0,
      hasChildren: false,
      subtreeCount: folder.game_count,
      children: [],
    })
  }

  const roots: FolderTreeNode[] = []
  for (const folder of sorted) {
    const node = nodesById.get(folder.id)!
    let bestParent: FolderTreeNode | null = null
    let bestLen = -1
    for (const candidate of sorted) {
      if (candidate.id === folder.id) continue
      if (isStrictSubpath(folder.path, candidate.path)) {
        const len = normalizePathKey(candidate.path).length
        if (len > bestLen) {
          bestLen = len
          bestParent = nodesById.get(candidate.id) || null
        }
      }
    }
    if (bestParent) {
      node.parentId = bestParent.id
      bestParent.children.push(node)
      bestParent.hasChildren = true
    } else {
      roots.push(node)
    }
  }

  const finalize = (nodes: FolderTreeNode[], depth: number) => {
    nodes.sort((a, b) => a.name.localeCompare(b.name, 'zh'))
    for (const node of nodes) {
      node.depth = depth
      finalize(node.children, depth + 1)
      node.subtreeCount =
        node.game_count + node.children.reduce((sum, child) => sum + child.subtreeCount, 0)
    }
  }
  finalize(roots, 0)
  return roots
}

export function flattenFolderTree(
  nodes: FolderTreeNode[],
  expandedIds?: Set<number>,
): FolderTreeNode[] {
  const result: FolderTreeNode[] = []
  const walk = (list: FolderTreeNode[]) => {
    for (const node of list) {
      result.push(node)
      if (node.children.length && (!expandedIds || expandedIds.has(node.id))) {
        walk(node.children)
      }
    }
  }
  walk(nodes)
  return result
}

export function isFolderDescendant(
  candidateId: number,
  ancestorId: number,
  folders: FolderInfo[],
): boolean {
  const candidate = folders.find((f) => f.id === candidateId)
  const ancestor = folders.find((f) => f.id === ancestorId)
  if (!candidate || !ancestor) return false
  return isStrictSubpath(candidate.path, ancestor.path)
}

export function sanitizeFilenameSegment(value: string): string {
  return value
    .replace(/[<>:"/\\|?*\x00-\x1f]/g, '')
    .replace(/\s+/g, ' ')
    .trim()
    .replace(/[. ]+$/, '')
}

export function stripReplayExt(fileName: string): string {
  return fileName.replace(/\.sc2replay$/i, '')
}

export function formatPrettyTimestamp(iso: string | null | undefined): string {
  if (!iso) return 'UnknownDate'
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return 'UnknownDate'
  // Match prettyPrinter.py (UTC+8)
  const utc8 = new Date(date.getTime() + 8 * 3600 * 1000)
  const y = utc8.getUTCFullYear()
  const m = String(utc8.getUTCMonth() + 1).padStart(2, '0')
  const d = String(utc8.getUTCDate()).padStart(2, '0')
  const hh = String(utc8.getUTCHours()).padStart(2, '0')
  const mm = String(utc8.getUTCMinutes()).padStart(2, '0')
  const ss = String(utc8.getUTCSeconds()).padStart(2, '0')
  return `${y}-${m}-${d} ${hh}-${mm}-${ss}`
}

export function prettyReplayName(input: {
  map_name?: string | null
  played_at?: string | null
  game_type?: string | null
  category?: string | null
  player_details?: MinimalPlayer[]
}): string {
  const players = (input.player_details || []).slice(0, 2)
  const teams = players
    .map((player) => {
      const letter = raceFromName(player.race) || 'U'
      return `${sanitizeFilenameSegment(player.name || 'Player')}(${letter})`
    })
    .join(' vs ')
  const ts = formatPrettyTimestamp(input.played_at)
  const parts = [
    ts,
    input.category || '',
    input.game_type || '',
    teams,
    input.map_name ? `on ${sanitizeFilenameSegment(input.map_name)}` : '',
  ].filter(Boolean)
  const stem = sanitizeFilenameSegment(parts.join(' ')) || 'replay'
  return `${stem}.SC2Replay`
}

export function smartReplayName(
  input: {
    map_name?: string | null
    played_at?: string | null
    player_details?: MinimalPlayer[]
  },
  perspectiveRace: Race | null = null,
): string {
  const players = [...(input.player_details || [])].slice(0, 2)
  if (perspectiveRace && players.length === 2) {
    const r0 = raceFromName(players[0].race)
    const r1 = raceFromName(players[1].race)
    if (r0 !== perspectiveRace && r1 === perspectiveRace) {
      players.reverse()
    }
  }
  const matchup = gameMatchup(players, perspectiveRace)
  const playerPart = players
    .map((player) => {
      const name = sanitizeFilenameSegment(player.name || 'Player')
      return player.is_winner ? `${name}(W)` : name
    })
    .join('_vs_')
  const mapPart = sanitizeFilenameSegment((input.map_name || '').replace(/\s+LE$/i, ''))
  const datePart = input.played_at ? input.played_at.slice(0, 10).replace(/-/g, '') : ''

  const parts = [
    matchup !== '?' ? matchup : '',
    playerPart,
    mapPart,
    datePart,
  ].filter(Boolean)
  const stem = sanitizeFilenameSegment(parts.join('_')) || 'replay'
  return `${stem}.SC2Replay`
}

export function formatShortDate(iso: string | null | undefined): string {
  if (!iso) return '—'
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return '—'
  const y = date.getFullYear()
  const m = String(date.getMonth() + 1).padStart(2, '0')
  const d = String(date.getDate()).padStart(2, '0')
  return `${y}-${m}-${d}`
}

export function formatFileSize(bytes: number | null | undefined): string {
  if (!bytes || bytes <= 0) return '—'
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}
