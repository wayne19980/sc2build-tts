import type {
  AccountTreeResult,
  EventItem,
  FolderContentsResult,
  FolderInfo,
  FolderReplay,
  GameDetail,
  GameSummary,
  ImportFileAction,
  ImportFileResult,
  ImportJob,
  ImportMode,
  ListFsReplaysResult,
  PlayerStat,
  ReplayClassifyItem,
  Sc2AccountFolder,
  SiblingFolder,
  TechTiming,
  UnitLifecycle,
  UpdateGameResult,
} from './types-analysis'

const API_BASE = (import.meta.env.VITE_API_BASE as string | undefined) || 'http://127.0.0.1:8765'

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, {
    headers: { 'Content-Type': 'application/json', ...(init?.headers || {}) },
    ...init,
  })
  if (!response.ok) {
    const raw = await response.text()
    let message = raw
    try {
      const parsed = JSON.parse(raw) as { detail?: string }
      if (parsed.detail) message = parsed.detail
    } catch {
      // keep raw text
    }
    throw new Error(message || `${response.status} ${response.statusText}`)
  }
  return (await response.json()) as T
}

export const api = {
  base: API_BASE,
  health: () => request<{ status: string; schema: string; migrations: string[] }>('/api/health'),
  folders: () => request<FolderInfo[]>('/api/folders'),
  createFolder: (payload: { path?: string; parent_id?: number; name?: string }) =>
    request<FolderInfo>('/api/folders', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  updateFolder: (
    folderId: number,
    payload: { name?: string; parent_id?: number | null },
  ) =>
    request<FolderInfo>(`/api/folders/${folderId}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),
  games: (folderId?: number) =>
    request<GameSummary[]>(`/api/games${folderId ? `?folder_id=${folderId}` : ''}`),
  folderReplays: (folderId: number, includeSubfolders = false) =>
    request<FolderReplay[]>(
      `/api/folders/${folderId}/replays${includeSubfolders ? '?include_subfolders=true' : ''}`,
    ),
  game: (gameId: number) => request<GameDetail>(`/api/games/${gameId}`),
  updateGame: (
    gameId: number,
    payload: { file_name?: string; folder_id?: number },
  ) =>
    request<UpdateGameResult>(`/api/games/${gameId}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),
  deleteGame: (gameId: number, deleteFile = false) =>
    request<{ deleted: number; deleted_file: boolean }>(
      `/api/games/${gameId}?delete_file=${deleteFile ? 'true' : 'false'}`,
      { method: 'DELETE' },
    ),
  revealGame: (gameId: number) =>
    request<{ revealed: string }>(`/api/games/${gameId}/reveal`, { method: 'POST' }),
  listFsReplays: (
    path: string,
    options?: { recursive?: boolean; libraryRoot?: string },
  ) => {
    const params = new URLSearchParams({ path })
    if (options?.recursive) params.set('recursive', 'true')
    if (options?.libraryRoot) params.set('library_root', options.libraryRoot)
    return request<ListFsReplaysResult>(`/api/fs/list-replays?${params.toString()}`)
  },
  sc2Accounts: (path?: string) =>
    request<{
      root_path: string
      accounts: Sc2AccountFolder[]
    }>(`/api/fs/sc2-accounts${path ? `?path=${encodeURIComponent(path)}` : ''}`),
  accountTree: (path: string) =>
    request<AccountTreeResult>(
      `/api/fs/account-tree?path=${encodeURIComponent(path)}`,
    ),
  folderContents: (path: string, includeSubfolders = false, limit = 150) =>
    request<FolderContentsResult>(
      `/api/fs/folder-contents?path=${encodeURIComponent(path)}&include_subfolders=${includeSubfolders ? 'true' : 'false'}&limit=${limit}`,
    ),
  revealPath: (path: string) =>
    request<{ revealed: string }>('/api/fs/reveal-path', {
      method: 'POST',
      body: JSON.stringify({ path }),
    }),
  deleteFile: (path: string) =>
    request<{ deleted: string }>('/api/fs/delete-file', {
      method: 'POST',
      body: JSON.stringify({ path }),
    }),
  classifyImports: (paths: string[], baseDir?: string) =>
    request<{ sibling_folders: SiblingFolder[]; items: ReplayClassifyItem[] }>(
      '/api/imports/classify',
      {
        method: 'POST',
        body: JSON.stringify({ paths, base_dir: baseDir ?? null }),
      },
    ),
  organizeFile: (payload: {
    path: string
    target_path?: string | null
    folder_id?: number | null
    file_action?: ImportFileAction
    new_name?: string | null
  }) =>
    request<{
      path: string
      file_name: string
      folder_id: number | null
      target_dir: string
    }>('/api/fs/organize-file', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  timeline: (gameId: number, playerId?: number) =>
    request<EventItem[]>(
      `/api/games/${gameId}/timeline${playerId ? `?player_id=${playerId}` : ''}`,
    ),
  buildings: (gameId: number, playerId?: number) =>
    request<EventItem[]>(
      `/api/games/${gameId}/buildings${playerId ? `?player_id=${playerId}` : ''}`,
    ),
  tech: (gameId: number, playerId?: number) =>
    request<TechTiming[]>(
      `/api/games/${gameId}/tech${playerId ? `?player_id=${playerId}` : ''}`,
    ),
  units: (gameId: number, playerId?: number) =>
    request<UnitLifecycle[]>(
      `/api/games/${gameId}/units${playerId ? `?player_id=${playerId}` : ''}`,
    ),
  stats: (gameId: number, playerId?: number) =>
    request<PlayerStat[]>(
      `/api/games/${gameId}/stats${playerId ? `?player_id=${playerId}` : ''}`,
    ),
  createImport: (path: string, mode: ImportMode = 'group') =>
    request<ImportJob>('/api/imports', {
      method: 'POST',
      body: JSON.stringify({ path, mode }),
    }),
  importFile: (
    path: string,
    options?: { folder_id?: number | null; file_action?: ImportFileAction; new_name?: string },
  ) =>
    request<ImportFileResult>('/api/imports/file', {
      method: 'POST',
      body: JSON.stringify({
        path,
        folder_id: options?.folder_id ?? null,
        file_action: options?.file_action ?? 'none',
        new_name: options?.new_name || null,
      }),
    }),
  importRawFile: async (
    file: File,
    folderId?: number | null,
  ): Promise<ImportFileResult> => {
    const params = new URLSearchParams({ file_name: file.name })
    if (folderId != null) params.set('folder_id', String(folderId))
    const response = await fetch(`${API_BASE}/api/imports/raw?${params.toString()}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/octet-stream' },
      body: file,
    })
    if (!response.ok) {
      const raw = await response.text()
      let message = raw
      try {
        const parsed = JSON.parse(raw) as { detail?: string }
        if (parsed.detail) message = parsed.detail
      } catch {
        // keep raw text
      }
      throw new Error(message || `${response.status} ${response.statusText}`)
    }
    return (await response.json()) as ImportFileResult
  },
  deleteFolder: (
    folderId: number,
    options?: { deleteFiles?: boolean; recursive?: boolean },
  ) =>
    request<{ deleted: number; deleted_ids: number[]; deleted_files: boolean }>(
      `/api/folders/${folderId}?delete_files=${options?.deleteFiles ? 'true' : 'false'}&recursive=${options?.recursive ? 'true' : 'false'}`,
      { method: 'DELETE' },
    ),
  imports: () => request<ImportJob[]>('/api/imports'),
  importJob: (id: string) => request<ImportJob>(`/api/imports/${id}`),
}
