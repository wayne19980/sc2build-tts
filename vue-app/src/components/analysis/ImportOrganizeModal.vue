<template>
  <div class="modal-backdrop" @mousedown.self="onClose">
    <div class="modal-card">
      <header class="modal-head">
        <div>
          <h3>{{ headingTitle }}</h3>
          <div class="subhead">
            共 {{ items.length }} 个文件
            <template v-if="classifying"> · 正在快速识别类型与命名…</template>
            <template v-else-if="phase === 'configure'">
              · 已选 {{ selectedCount }} 个，可按分类一键重命名并归档
            </template>
            <template v-else-if="phase === 'review'">
              · 完成：成功 {{ doneCount }} · 已存在 {{ skippedCount }} · 失败 {{ errorCount }}
            </template>
          </div>
        </div>
        <button class="close-btn" :disabled="busy" @click="onClose">×</button>
      </header>

      <div v-if="phase === 'configure'" class="modal-body">
        <div class="config-grid">
          <label v-if="hasDiskPaths" class="field">
            <span>执行模式</span>
            <select v-model="runMode">
              <option value="organize-only">仅重命名并移动（不深度分析，默认）</option>
              <option value="import-and-parse">重命名、移动并深度分析入库</option>
            </select>
          </label>
          <div v-else class="field">
            <span>执行模式</span>
            <div class="static-note">浏览器拖入将保存副本到目标目录并解析入库</div>
          </div>

          <label v-if="hasDiskPaths" class="field">
            <span>文件操作</span>
            <select v-model="fileAction">
              <option value="move">移动到目标目录</option>
              <option value="copy">复制到目标目录（保留原文件）</option>
              <option value="none">保持原位仅重命名</option>
            </select>
          </label>

          <label class="field">
            <span>命名模板</span>
            <div class="template-btns">
              <button
                type="button"
                :class="{ active: nameMode === 'pretty' }"
                @click="applyNameMode('pretty')"
              >
                prettyPrint
              </button>
              <button
                type="button"
                :class="{ active: nameMode === 'matchup' }"
                @click="applyNameMode('matchup')"
              >
                对抗简洁
              </button>
              <button
                type="button"
                :class="{ active: nameMode === 'original' }"
                @click="applyNameMode('original')"
              >
                保持原名
              </button>
            </div>
          </label>
        </div>

        <div class="batch-bar">
          <label class="check-all">
            <input
              type="checkbox"
              :checked="
                visibleItems.length > 0 &&
                visibleItems.every((item) => item.selected)
              "
              @change="toggleSelectAll(($event.target as HTMLInputElement).checked)"
            />
            <span>{{ categoryFilter ? `全选当前 (${visibleItems.length})` : '全选' }}</span>
          </label>

          <div class="batch-target">
            <span>批量设为：</span>
            <select v-model="batchDestKey" @change="applyBatchDest">
              <option value="">选择目录…</option>
              <option
                v-for="opt in destinationOptions"
                :key="opt.key"
                :value="opt.key"
              >
                {{ opt.label }}
              </option>
            </select>
            <button
              v-if="hasClassified"
              type="button"
              class="mini-action-btn"
              @click="applyAutoClassifyAll"
            >
              按分类自动匹配
            </button>
            <button
              type="button"
              class="mini-action-btn"
              @click="$emit('create-folder')"
            >
              + 新建目录
            </button>
          </div>
        </div>

        <div v-if="categoryOptions.length > 1" class="region-filter-bar">
          <button
            type="button"
            :class="{ active: categoryFilter === '' }"
            @click="categoryFilter = ''"
          >
            全部 ({{ items.length }})
          </button>
          <button
            v-for="cat in categoryOptions"
            :key="cat.label"
            type="button"
            :class="{ active: categoryFilter === cat.label }"
            @click="categoryFilter = categoryFilter === cat.label ? '' : cat.label"
          >
            {{ cat.label }} ({{ cat.count }})
          </button>
        </div>

        <div class="result-list">
          <div
            v-for="item in visibleItems"
            :key="item.id"
            class="entry-row"
            :class="{ unchecked: !item.selected }"
          >
            <input
              v-model="item.selected"
              type="checkbox"
              class="entry-check"
            />
            <div class="entry-main">
              <div class="entry-top">
                <span
                  v-if="item.meta?.display_label || item.meta?.suggested_category"
                  class="cat-pill"
                  :class="catClass(item.meta.suggested_category)"
                >
                  {{ item.meta.display_label || item.meta.suggested_category }}
                </span>
                <span
                  v-if="item.meta?.matchup && item.meta.matchup !== '?'"
                  class="matchup-pill"
                >
                  {{ item.meta.matchup }}
                </span>
                <span class="orig-name" :title="item.path || item.sourceLabel">
                  原：{{ item.sourceLabel }}
                </span>
                <button
                  v-if="
                    item.meta?.suggested_category === 'Ladder 1v1' &&
                    unrankedOptionKey
                  "
                  type="button"
                  class="unranked-btn"
                  title="切换为 Unranked 1v1 目录"
                  @click="item.destKey = unrankedOptionKey"
                >
                  → Unranked
                </button>
              </div>
              <div class="entry-edit">
                <input
                  v-model="item.editStem"
                  class="rename-input"
                  placeholder="新文件名（不含 .SC2Replay）"
                />
                <select
                  v-model="item.destKey"
                  class="folder-select"
                  :disabled="hasDiskPaths && fileAction === 'none'"
                >
                  <option value="">（请选择目标目录）</option>
                  <option
                    v-for="opt in destinationOptions"
                    :key="opt.key"
                    :value="opt.key"
                  >
                    {{ opt.label }}
                  </option>
                </select>
              </div>
              <div v-if="item.meta?.error" class="row-error">
                识别失败：{{ item.meta.error }}
              </div>
            </div>
          </div>
        </div>

        <div v-if="error" class="error-box">{{ error }}</div>
      </div>

      <div v-else class="modal-body">
        <div v-if="phase === 'processing'" class="progress-banner">
          正在处理 {{ processedCount }} / {{ activeItems.length }} 个录像…
        </div>

        <div class="result-list">
          <div
            v-for="item in activeItems"
            :key="item.id"
            class="entry-row result-only"
            :class="item.status"
          >
            <div class="entry-top">
              <span class="status-pill" :class="item.status">
                {{ statusLabel(item.status) }}
              </span>
              <span
                v-if="item.meta?.suggested_category"
                class="cat-pill"
                :class="catClass(item.meta.suggested_category)"
              >
                {{ item.meta.suggested_category }}
              </span>
              <span class="result-meta" :title="item.resultPath || item.sourceLabel">
                {{ item.resultFileName || `${item.editStem}.SC2Replay` }}
                <template v-if="item.resultFolderLabel">
                  → {{ item.resultFolderLabel }}
                </template>
              </span>
              <button
                v-if="item.result?.game_id"
                type="button"
                class="open-btn"
                @click="$emit('open-game', item.result.game_id)"
              >
                打开复盘
              </button>
            </div>
            <div v-if="item.error" class="row-error">{{ item.error }}</div>
          </div>
        </div>

        <div v-if="error" class="error-box">{{ error }}</div>
      </div>

      <footer class="modal-foot">
        <template v-if="phase === 'configure'">
          <button type="button" class="btn" :disabled="busy" @click="onClose">
            取消
          </button>
          <button
            type="button"
            class="btn primary-btn"
            :disabled="!canStart"
            @click="startExecute"
          >
            {{
              runMode === 'organize-only' && hasDiskPaths
                ? `一键重命名并归类 (${selectedCount})`
                : `归类并解析入库 (${selectedCount})`
            }}
          </button>
        </template>
        <template v-else-if="phase === 'processing'">
          <button type="button" class="btn" disabled>处理中…</button>
        </template>
        <template v-else>
          <button type="button" class="btn primary-btn" @click="onClose">
            完成
          </button>
        </template>
      </footer>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { api } from '../../api'
import type {
  FolderTreeNode,
  ImportFileAction,
  ImportFileResult,
  Race,
  ReplayClassifyItem,
  SiblingFolder,
} from '../../types-analysis'
import { smartReplayName, stripReplayExt } from '../../utils/replay'

export interface PendingImportEntry {
  id: string
  path?: string
  file?: File
  sourceLabel: string
  status: 'pending' | 'processing' | 'done' | 'skipped' | 'error'
  selected: boolean
  meta?: ReplayClassifyItem
  editStem: string
  destKey: string
  result?: ImportFileResult
  resultFileName?: string
  resultFolderLabel?: string
  resultPath?: string
  error?: string
  // legacy fields kept optional for clean callers
  editFolderId?: number | null
  origStem?: string
  origFolderId?: number | null
}

const props = defineProps<{
  entries: PendingImportEntry[]
  treeOptions: FolderTreeNode[]
  defaultFolderId: number | null
  perspectiveRace?: Race | null
  siblingFolders?: SiblingFolder[]
  sourceTitle?: string
  scopeRootPath?: string
}>()

const emit = defineEmits<{
  (event: 'close'): void
  (event: 'done', targetFolderId: number | null): void
  (event: 'create-folder'): void
  (event: 'open-game', gameId: number): void
}>()

type RunMode = 'organize-only' | 'import-and-parse'
type NameMode = 'pretty' | 'matchup' | 'original'

const items = ref<PendingImportEntry[]>(
  props.entries.map((entry) => ({
    ...entry,
    selected: entry.selected ?? true,
    editStem: entry.editStem || stripReplayExt(entry.sourceLabel),
    destKey: entry.destKey || '',
  })),
)
const localSiblings = ref<SiblingFolder[]>(props.siblingFolders ? [...props.siblingFolders] : [])
const classifying = ref(false)
const phase = ref<'configure' | 'processing' | 'review'>('configure')
const runMode = ref<RunMode>(
  localStorage.getItem('sc2-organize-run-mode-v2') === 'import-and-parse'
    ? 'import-and-parse'
    : 'organize-only',
)
const fileAction = ref<ImportFileAction>(
  (localStorage.getItem('sc2-drop-action') as ImportFileAction) || 'move',
)
const nameMode = ref<NameMode>(
  (localStorage.getItem('sc2-organize-name-mode') as NameMode) || 'pretty',
)
const batchDestKey = ref('')
const categoryFilter = ref('')
const error = ref('')

const categoryOptions = computed(() => {
  const counts = new Map<string, { label: string; count: number }>()
  for (const item of items.value) {
    const label = item.meta?.suggested_category || '未识别'
    const cur = counts.get(label)
    if (cur) cur.count += 1
    else counts.set(label, { label, count: 1 })
  }
  return [...counts.values()]
})

const visibleItems = computed(() => {
  if (!categoryFilter.value) return items.value
  return items.value.filter(
    (item) => (item.meta?.suggested_category || '未识别') === categoryFilter.value,
  )
})

const hasDiskPaths = computed(() => items.value.every((item) => Boolean(item.path)))
const hasClassified = computed(() => items.value.some((item) => Boolean(item.meta)))
const busy = computed(() => phase.value === 'processing' || classifying.value)
const activeItems = computed(() => items.value.filter((item) => item.selected))
const selectedCount = computed(() => activeItems.value.length)

const processedCount = computed(
  () =>
    activeItems.value.filter(
      (item) =>
        item.status === 'done' || item.status === 'skipped' || item.status === 'error',
    ).length,
)
const doneCount = computed(
  () => activeItems.value.filter((item) => item.status === 'done').length,
)
const skippedCount = computed(
  () => activeItems.value.filter((item) => item.status === 'skipped').length,
)
const errorCount = computed(
  () => activeItems.value.filter((item) => item.status === 'error').length,
)

const headingTitle = computed(() => props.sourceTitle || '导入并整理录像')

interface DestOption {
  key: string
  label: string
  folderId?: number
  diskPath?: string
  name: string
}

const destinationOptions = computed<DestOption[]>(() => {
  const options: DestOption[] = []
  const seenPaths = new Set<string>()
  const norm = (p: string) => p.replace(/\//g, '\\').replace(/\\+$/, '').toLowerCase()
  const scopePrefix = props.scopeRootPath ? norm(props.scopeRootPath) : ''
  const inScope = (p: string) => {
    if (!scopePrefix) return true
    const n = norm(p)
    return n === scopePrefix || n.startsWith(`${scopePrefix}\\`)
  }
  for (const folder of props.treeOptions) {
    if (!inScope(folder.path)) continue
    seenPaths.add(norm(folder.path))
    options.push({
      key: `db:${folder.id}`,
      label: `${'　'.repeat(folder.depth)}${folder.name}`,
      folderId: folder.id,
      diskPath: folder.path,
      name: folder.name,
    })
  }
  for (const sib of localSiblings.value) {
    const n = norm(sib.path)
    if (seenPaths.has(n)) continue
    if (!inScope(sib.path)) continue
    options.push({
      key: `fs:${sib.path}`,
      label: `📁 ${sib.name}`,
      folderId: sib.folder_id ?? undefined,
      diskPath: sib.path,
      name: sib.name,
    })
  }
  return options
})

const unrankedOptionKey = computed(() => {
  const match = destinationOptions.value.find((opt) =>
    opt.name.toLowerCase().includes('unranked'),
  )
  return match?.key || ''
})

const canStart = computed(() => {
  if (classifying.value || !activeItems.value.length) return false
  if (hasDiskPaths.value && fileAction.value === 'none') return true
  return activeItems.value.every((item) => Boolean(item.destKey))
})

function destKeyForMeta(meta?: ReplayClassifyItem): string {
  if (meta?.suggested_folder_id != null) {
    const dbKey = `db:${meta.suggested_folder_id}`
    if (destinationOptions.value.some((opt) => opt.key === dbKey)) return dbKey
  }
  if (meta?.suggested_disk_path) {
    const norm = meta.suggested_disk_path.replace(/\//g, '\\').replace(/\\+$/, '').toLowerCase()
    const match = destinationOptions.value.find(
      (opt) =>
        opt.diskPath?.replace(/\//g, '\\').replace(/\\+$/, '').toLowerCase() === norm,
    )
    if (match) return match.key
  }
  if (props.defaultFolderId != null) {
    const defKey = `db:${props.defaultFolderId}`
    if (destinationOptions.value.some((opt) => opt.key === defKey)) return defKey
  }
  return destinationOptions.value[0]?.key || ''
}

function stemForMode(item: PendingImportEntry, mode: NameMode): string {
  if (mode === 'original') return stripReplayExt(item.sourceLabel)
  if (mode === 'matchup' && item.meta?.player_details?.length) {
    return stripReplayExt(
      smartReplayName(item.meta, props.perspectiveRace || null),
    )
  }
  if (item.meta?.pretty_name) return stripReplayExt(item.meta.pretty_name)
  return stripReplayExt(item.sourceLabel)
}

function applyNameMode(mode: NameMode) {
  nameMode.value = mode
  localStorage.setItem('sc2-organize-name-mode', mode)
  for (const item of items.value) {
    item.editStem = stemForMode(item, mode)
  }
}

function applyAutoClassifyAll() {
  for (const item of items.value) {
    item.destKey = destKeyForMeta(item.meta)
  }
}

function applyBatchDest() {
  if (!batchDestKey.value) return
  for (const item of items.value) {
    if (item.selected) item.destKey = batchDestKey.value
  }
}

function toggleSelectAll(checked: boolean) {
  for (const item of visibleItems.value) {
    item.selected = checked
  }
}

function catClass(cat: string): string {
  const lower = cat.toLowerCase()
  if (lower.includes('a.i')) return 'cat-ai'
  if (lower.includes('archon')) return 'cat-archon'
  if (lower.includes('ladder')) return 'cat-ladder'
  if (lower.includes('private')) return 'cat-private'
  if (lower.includes('arcade') || lower.includes('ffa')) return 'cat-arcade'
  if (lower.includes('team')) return 'cat-team'
  if (lower.includes('co-op')) return 'cat-coop'
  return ''
}

function statusLabel(status: PendingImportEntry['status']): string {
  if (status === 'done') return '已完成'
  if (status === 'skipped') return '已存在'
  if (status === 'error') return '失败'
  if (status === 'processing') return '处理中'
  return '待处理'
}

onMounted(async () => {
  // Pre-fill destinations for any already-classified entries (from scan).
  if (items.value.some((item) => item.meta)) {
    for (const item of items.value) {
      item.editStem = stemForMode(item, nameMode.value)
      item.destKey = destKeyForMeta(item.meta)
    }
    return
  }

  // Otherwise auto-classify dropped disk paths in <0.5s.
  const diskPaths = items.value.map((item) => item.path).filter((p): p is string => Boolean(p))
  if (diskPaths.length) {
    classifying.value = true
    try {
      const firstParent = diskPaths[0].replace(/[\\/][^\\/]+$/, '')
      const res = await api.classifyImports(diskPaths, firstParent)
      if (res.sibling_folders?.length && !localSiblings.value.length) {
        localSiblings.value = res.sibling_folders
      }
      const byPath = new Map(res.items.map((m) => [m.path.toLowerCase(), m]))
      for (const item of items.value) {
        const meta = item.path ? byPath.get(item.path.toLowerCase()) : undefined
        if (meta) item.meta = meta
        item.editStem = stemForMode(item, nameMode.value)
        item.destKey = destKeyForMeta(meta)
      }
    } catch {
      for (const item of items.value) {
        item.destKey = destKeyForMeta(undefined)
      }
    } finally {
      classifying.value = false
    }
  } else {
    for (const item of items.value) {
      item.destKey = destKeyForMeta(undefined)
    }
  }
})

async function startExecute() {
  if (!canStart.value) return
  localStorage.setItem('sc2-organize-run-mode-v2', runMode.value)
  localStorage.setItem('sc2-drop-action', fileAction.value)
  error.value = ''
  phase.value = 'processing'

  const createdFolderCache = new Map<string, number>()
  let lastFolderId: number | null = props.defaultFolderId

  for (const item of activeItems.value) {
    item.status = 'processing'
    const opt = destinationOptions.value.find((o) => o.key === item.destKey)
    const desiredFileName = `${item.editStem.trim() || stripReplayExt(item.sourceLabel)}.SC2Replay`
    item.resultFolderLabel = opt?.name || ''

    try {
      if (item.path && runMode.value === 'organize-only') {
        const res = await api.organizeFile({
          path: item.path,
          folder_id: opt?.folderId ?? null,
          target_path: opt?.diskPath ?? null,
          file_action: fileAction.value,
          new_name: desiredFileName,
        })
        item.resultFileName = res.file_name
        item.resultPath = res.path
        item.status = 'done'
        if (res.folder_id != null) lastFolderId = res.folder_id
      } else if (item.path) {
        let targetFolderId: number | null = opt?.folderId ?? null
        if (targetFolderId == null && opt?.diskPath && fileAction.value !== 'none') {
          const cached = createdFolderCache.get(opt.diskPath.toLowerCase())
          if (cached != null) {
            targetFolderId = cached
          } else {
            const created = await api.createFolder({ path: opt.diskPath })
            targetFolderId = created.id
            createdFolderCache.set(opt.diskPath.toLowerCase(), created.id)
          }
        }
        const res = await api.importFile(item.path, {
          folder_id: targetFolderId,
          file_action: fileAction.value,
          new_name: desiredFileName,
        })
        item.result = res
        item.resultFileName = res.file_name || desiredFileName
        item.resultPath = res.file_path
        item.status = res.already_exists ? 'skipped' : 'done'
        if (res.folder_id != null) lastFolderId = res.folder_id
      } else if (item.file) {
        let targetFolderId: number | null = opt?.folderId ?? null
        if (targetFolderId == null && opt?.diskPath) {
          const created = await api.createFolder({ path: opt.diskPath })
          targetFolderId = created.id
        }
        const res = await api.importRawFile(item.file, targetFolderId)
        item.result = res
        item.resultFileName = res.file_name || desiredFileName
        item.resultPath = res.file_path
        item.status = res.already_exists ? 'skipped' : 'done'
        if (res.folder_id != null) lastFolderId = res.folder_id
      }
    } catch (exc) {
      item.status = 'error'
      item.error = exc instanceof Error ? exc.message : String(exc)
    }
  }

  phase.value = 'review'
  emit('done', lastFolderId)
}

function onClose() {
  if (busy.value) return
  emit('close')
}
</script>

<style scoped>
.modal-backdrop {
  position: fixed;
  inset: 0;
  z-index: 85;
  display: grid;
  place-items: center;
  background: rgba(2, 6, 14, 0.74);
  backdrop-filter: blur(3px);
}

.modal-card {
  width: min(920px, calc(100vw - 32px));
  max-height: calc(100vh - 56px);
  display: flex;
  flex-direction: column;
  border: 1px solid #24466f;
  border-radius: 12px;
  background: #081220;
  box-shadow: 0 24px 64px rgba(0, 0, 0, 0.65);
  color: #dcecff;
}

.modal-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  padding: 13px 18px;
  border-bottom: 1px solid #162a45;
}

.modal-head h3 {
  margin: 0;
  font-size: 15px;
  font-weight: 700;
}

.subhead {
  margin-top: 2px;
  color: #6d89aa;
  font-size: 11px;
}

.close-btn {
  width: 26px;
  height: 26px;
  border: 0;
  border-radius: 6px;
  background: transparent;
  color: #7b98ba;
  font-size: 18px;
  line-height: 1;
  cursor: pointer;
}

.close-btn:hover:not(:disabled) {
  background: #102036;
  color: #fff;
}

.modal-body {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 14px 18px;
  overflow: auto;
  min-height: 0;
}

.config-grid {
  display: grid;
  grid-template-columns: 1.25fr 1fr auto;
  gap: 10px;
  align-items: end;
}

.field {
  display: flex;
  flex-direction: column;
  gap: 4px;
  color: #8ca6c8;
  font-size: 11px;
}

.field select {
  height: 30px;
  padding: 0 8px;
  border: 1px solid #1f395b;
  border-radius: 6px;
  background: #060c17;
  color: #dcecff;
  font-size: 11px;
  outline: none;
}

.template-btns {
  display: flex;
  border: 1px solid #1f395b;
  border-radius: 6px;
  overflow: hidden;
  background: #060c17;
}

.template-btns button {
  height: 28px;
  padding: 0 9px;
  border: 0;
  background: transparent;
  color: #7d98b9;
  font-size: 11px;
  cursor: pointer;
  white-space: nowrap;
}

.template-btns button + button {
  border-left: 1px solid #1f395b;
}

.template-btns button.active {
  background: #173a61;
  color: #eaf4ff;
  font-weight: 600;
}

.static-note {
  height: 30px;
  display: flex;
  align-items: center;
  padding: 0 10px;
  border: 1px solid #162a45;
  border-radius: 6px;
  background: #060c17;
  color: #7c98ba;
  font-size: 11px;
}

.batch-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 6px 10px;
  border: 1px solid #162a45;
  border-radius: 7px;
  background: #060d18;
  font-size: 11px;
  color: #8ca6c8;
}

.check-all {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  cursor: pointer;
}

.batch-target {
  display: flex;
  align-items: center;
  gap: 6px;
}

.batch-target select {
  height: 24px;
  padding: 0 6px;
  border: 1px solid #1f395b;
  border-radius: 5px;
  background: #040912;
  color: #dcecff;
  font-size: 11px;
}

.mini-action-btn {
  height: 24px;
  padding: 0 8px;
  border: 1px solid #2b598a;
  border-radius: 5px;
  background: rgba(29, 87, 148, 0.25);
  color: #a9d2ff;
  font-size: 11px;
  cursor: pointer;
}

.mini-action-btn:hover {
  background: rgba(29, 87, 148, 0.55);
  color: #fff;
}

.result-list {
  display: flex;
  flex-direction: column;
  gap: 5px;
  max-height: 410px;
  overflow: auto;
  scrollbar-width: thin;
  scrollbar-color: #31527a transparent;
}

.entry-row {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  padding: 8px 10px;
  border: 1px solid #162a45;
  border-radius: 8px;
  background: #060d18;
}

.entry-row.unchecked {
  opacity: 0.45;
}

.entry-row.error {
  border-color: rgba(224, 92, 92, 0.45);
}

.entry-row.result-only {
  flex-direction: column;
}

.entry-check {
  margin-top: 3px;
}

.entry-main {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.entry-top {
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
  width: 100%;
}

.cat-pill {
  flex: none;
  padding: 1px 6px;
  border-radius: 4px;
  font-size: 10px;
  font-weight: 700;
  background: #1b314e;
  color: #9ec4ea;
}

.cat-pill.cat-ai {
  background: rgba(134, 142, 150, 0.25);
  color: #ced4da;
}

.cat-pill.cat-archon {
  background: rgba(177, 151, 252, 0.22);
  color: #c5adff;
}

.cat-pill.cat-ladder {
  background: rgba(105, 219, 124, 0.2);
  color: #69db7c;
}

.cat-pill.cat-private {
  background: rgba(116, 192, 252, 0.2);
  color: #74c0fc;
}

.region-filter-bar {
  display: flex;
  flex-wrap: wrap;
  gap: 5px;
}

.region-filter-bar button {
  height: 24px;
  padding: 0 9px;
  border: 1px solid #1f395b;
  border-radius: 999px;
  background: #060d18;
  color: #88a6c9;
  font-size: 11px;
  cursor: pointer;
}

.region-filter-bar button.active {
  border-color: #3d7fc4;
  background: #173a61;
  color: #eaf4ff;
  font-weight: 600;
}

.region-pill {
  flex: none;
  padding: 1px 5px;
  border-radius: 4px;
  font-size: 10px;
  font-weight: 700;
  background: #1d2d42;
  color: #b9cee6;
}

.region-pill.reg-cn {
  background: rgba(235, 97, 97, 0.22);
  color: #ff9c9c;
}

.region-pill.reg-us {
  background: rgba(116, 192, 252, 0.2);
  color: #82c8ff;
}

.region-pill.reg-eu {
  background: rgba(105, 219, 124, 0.2);
  color: #7ee390;
}

.region-pill.reg-kr {
  background: rgba(177, 151, 252, 0.22);
  color: #c5adff;
}

.region-pill.reg-ptr {
  background: rgba(255, 192, 120, 0.2);
  color: #ffc078;
}

.cat-pill.cat-team {
  background: rgba(77, 171, 247, 0.2);
  color: #74c0fc;
}

.cat-pill.cat-coop {
  background: rgba(56, 217, 169, 0.2);
  color: #63e6be;
}

.cat-pill.cat-arcade {
  background: rgba(255, 192, 120, 0.2);
  color: #ffc078;
}

.matchup-pill {
  flex: none;
  padding: 1px 5px;
  border-radius: 4px;
  background: rgba(61, 127, 196, 0.22);
  color: #8cc4ff;
  font-size: 10px;
  font-weight: 700;
}

.orig-name {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: #6d89aa;
  font-size: 10px;
}

.unranked-btn {
  flex: none;
  height: 18px;
  padding: 0 6px;
  border: 1px solid #355880;
  border-radius: 4px;
  background: transparent;
  color: #92bce8;
  font-size: 10px;
  cursor: pointer;
}

.unranked-btn:hover {
  background: #173a61;
  color: #fff;
}

.entry-edit {
  display: flex;
  gap: 6px;
  align-items: center;
}

.rename-input {
  flex: 1;
  min-width: 0;
  height: 27px;
  padding: 0 8px;
  border: 1px solid #1f395b;
  border-radius: 5px;
  background: #040912;
  color: #dcecff;
  font-size: 11px;
  font-family: ui-monospace, Consolas, monospace;
  outline: none;
}

.rename-input:focus {
  border-color: #3d7fc4;
}

.folder-select {
  width: 175px;
  height: 27px;
  padding: 0 6px;
  border: 1px solid #1f395b;
  border-radius: 5px;
  background: #040912;
  color: #dcecff;
  font-size: 11px;
}

.progress-banner {
  padding: 10px 12px;
  border: 1px solid #245080;
  border-radius: 7px;
  background: rgba(29, 87, 148, 0.2);
  color: #a9d2ff;
  font-size: 12px;
}

.status-pill {
  flex: none;
  padding: 2px 6px;
  border-radius: 4px;
  font-size: 10px;
  font-weight: 700;
  background: #18304d;
  color: #9bb8d9;
}

.status-pill.done {
  background: rgba(105, 219, 124, 0.18);
  color: #69db7c;
}

.status-pill.skipped {
  background: rgba(210, 153, 34, 0.2);
  color: #e6b850;
}

.status-pill.error {
  background: rgba(224, 92, 92, 0.2);
  color: #ff8c8c;
}

.result-meta {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 11px;
  color: #c8dcf2;
}

.open-btn {
  flex: none;
  height: 22px;
  padding: 0 8px;
  border: 1px solid #2b598a;
  border-radius: 5px;
  background: transparent;
  color: #8dc2fa;
  font-size: 10px;
  cursor: pointer;
}

.open-btn:hover {
  background: #173a61;
  color: #fff;
}

.row-error {
  color: #ff9c9c;
  font-size: 11px;
}

.error-box {
  padding: 7px 10px;
  border: 1px solid rgba(224, 92, 92, 0.45);
  border-radius: 6px;
  background: rgba(224, 92, 92, 0.12);
  color: #ff9c9c;
  font-size: 11px;
}

.modal-foot {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  padding: 12px 18px;
  border-top: 1px solid #162a45;
}

.btn {
  height: 30px;
  padding: 0 12px;
  border: 1px solid #1f395b;
  border-radius: 6px;
  background: #0b1627;
  color: #9fb8d8;
  font-size: 12px;
  cursor: pointer;
}

.btn:hover:not(:disabled) {
  border-color: #3d7fc4;
  color: #eaf4ff;
}

.btn:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}

.primary-btn {
  border-color: #3d7fc4;
  background: #1d5794;
  color: #fff;
}

.primary-btn:hover:not(:disabled) {
  background: #2568ad;
}
</style>
