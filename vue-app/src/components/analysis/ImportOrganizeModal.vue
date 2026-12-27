<template>
  <div class="modal-backdrop" @mousedown.self="onClose">
    <div class="modal-card">
      <header class="modal-head">
        <div>
          <h3>导入并整理录像</h3>
          <div class="subhead">
            共 {{ items.length }} 个文件
            <template v-if="phase === 'review'"> · 解析完成，可重命名或调整目标目录</template>
          </div>
        </div>
        <button class="close-btn" :disabled="busy" @click="onClose">×</button>
      </header>

      <div v-if="phase === 'configure'" class="modal-body">
        <div class="config-grid">
          <label class="field">
            <span>目标文件夹</span>
            <div class="folder-select-row">
              <select v-model.number="targetFolderId">
                <option :value="null" disabled>请选择目标目录…</option>
                <option v-for="item in treeOptions" :key="item.id" :value="item.id">
                  {{ '　'.repeat(item.depth) }}{{ item.name }}
                </option>
              </select>
              <button type="button" class="btn" @click="$emit('create-folder')">
                + 新建
              </button>
            </div>
          </label>

          <label v-if="hasDiskPaths" class="field">
            <span>文件处理方式</span>
            <select v-model="fileAction">
              <option value="move">移动到目标目录（推荐整理）</option>
              <option value="copy">复制到目标目录（保留原文件）</option>
              <option value="none">保持原位仅入库</option>
            </select>
          </label>
          <div v-else class="field">
            <span>文件处理方式</span>
            <div class="static-note">浏览器拖入将保存副本到目标目录并解析</div>
          </div>
        </div>

        <div class="pending-list">
          <div v-for="item in items" :key="item.id" class="pending-row">
            <span class="pending-badge">REC</span>
            <span class="pending-name" :title="item.sourceLabel">{{ item.sourceLabel }}</span>
          </div>
        </div>

        <div v-if="error" class="error-box">{{ error }}</div>
      </div>

      <div v-else class="modal-body">
        <div v-if="phase === 'importing'" class="progress-banner">
          正在解析 {{ processedCount }} / {{ items.length }} 个录像…
        </div>
        <div v-else class="review-toolbar">
          <span class="review-stats">
            成功 {{ importedCount }} · 已存在 {{ skippedCount }} · 失败 {{ errorCount }}
          </span>
          <button
            v-if="hasEditableItems"
            type="button"
            class="smart-btn"
            @click="applySmartNameAll"
          >
            全部智能命名
          </button>
        </div>

        <div class="result-list">
          <div
            v-for="item in items"
            :key="item.id"
            class="result-row"
            :class="item.status"
          >
            <div class="result-top">
              <span class="status-pill" :class="item.status">
                {{ statusLabel(item.status) }}
              </span>
              <span v-if="item.result?.player_details?.length" class="matchup-pill">
                {{ matchupFor(item) }}
              </span>
              <span class="result-meta">
                <template v-if="item.result">
                  {{ item.result.map_name || 'Unknown Map' }} ·
                  {{ formatPlayers(item) }} ·
                  {{ formatClock(item.result.duration_sec || 0) }}
                </template>
                <template v-else>{{ item.sourceLabel }}</template>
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

            <div v-if="item.status === 'error'" class="row-error">{{ item.error }}</div>

            <div v-else-if="item.result?.game_id && phase === 'review'" class="result-edit">
              <input
                v-model="item.editStem"
                class="rename-input"
                placeholder="新文件名（不含 .SC2Replay）"
              />
              <button
                type="button"
                class="smart-btn small"
                title="按对抗/选手/地图/日期生成"
                @click="applySmartName(item)"
              >
                智能
              </button>
              <select v-model.number="item.editFolderId" class="folder-select">
                <option v-for="folder in treeOptions" :key="folder.id" :value="folder.id">
                  {{ '　'.repeat(folder.depth) }}{{ folder.name }}
                </option>
              </select>
            </div>
          </div>
        </div>

        <div v-if="error" class="error-box">{{ error }}</div>
      </div>

      <footer class="modal-foot">
        <template v-if="phase === 'configure'">
          <button type="button" class="btn" @click="onClose">取消</button>
          <button
            type="button"
            class="btn primary-btn"
            :disabled="!canStartImport"
            @click="startImport"
          >
            开始解析并导入
          </button>
        </template>
        <template v-else-if="phase === 'importing'">
          <button type="button" class="btn" disabled>处理中…</button>
        </template>
        <template v-else>
          <button type="button" class="btn" @click="onClose">完成关闭</button>
          <button
            v-if="hasDirtyEdits"
            type="button"
            class="btn primary-btn"
            :disabled="applying"
            @click="applyEdits"
          >
            {{ applying ? '应用中…' : '应用重命名/移动' }}
          </button>
        </template>
      </footer>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { api } from '../../api'
import type {
  FolderTreeNode,
  ImportFileAction,
  ImportFileResult,
  Race,
} from '../../types-analysis'
import { formatClock } from '../../data/catalog'
import { gameMatchup, smartReplayName, stripReplayExt } from '../../utils/replay'

export interface PendingImportEntry {
  id: string
  path?: string
  file?: File
  sourceLabel: string
  status: 'pending' | 'importing' | 'imported' | 'skipped' | 'error'
  result?: ImportFileResult
  editStem: string
  editFolderId: number | null
  origStem: string
  origFolderId: number | null
  error?: string
}

const props = defineProps<{
  entries: PendingImportEntry[]
  treeOptions: FolderTreeNode[]
  defaultFolderId: number | null
  perspectiveRace?: Race | null
}>()

const emit = defineEmits<{
  (event: 'close'): void
  (event: 'done', targetFolderId: number | null): void
  (event: 'create-folder'): void
  (event: 'open-game', gameId: number): void
}>()

const items = ref<PendingImportEntry[]>(props.entries.map((entry) => ({ ...entry })))
const phase = ref<'configure' | 'importing' | 'review'>('configure')
const targetFolderId = ref<number | null>(
  props.defaultFolderId ?? props.treeOptions[0]?.id ?? null,
)
const fileAction = ref<ImportFileAction>(
  (localStorage.getItem('sc2-drop-action') as ImportFileAction) || 'move',
)
const applying = ref(false)
const error = ref('')

watch(
  () => props.defaultFolderId,
  (next) => {
    if (next != null && targetFolderId.value == null) targetFolderId.value = next
  },
)

watch(
  () => props.treeOptions,
  (options) => {
    if (targetFolderId.value == null && options.length) {
      targetFolderId.value = options[0].id
    }
  },
)

watch(fileAction, (value) => {
  localStorage.setItem('sc2-drop-action', value)
})

const hasDiskPaths = computed(() => items.value.every((item) => Boolean(item.path)))
const busy = computed(() => phase.value === 'importing' || applying.value)
const processedCount = computed(
  () =>
    items.value.filter(
      (item) =>
        item.status === 'imported' ||
        item.status === 'skipped' ||
        item.status === 'error',
    ).length,
)
const importedCount = computed(
  () => items.value.filter((item) => item.status === 'imported').length,
)
const skippedCount = computed(
  () => items.value.filter((item) => item.status === 'skipped').length,
)
const errorCount = computed(
  () => items.value.filter((item) => item.status === 'error').length,
)
const hasEditableItems = computed(() =>
  items.value.some((item) => Boolean(item.result?.game_id)),
)
const hasDirtyEdits = computed(() =>
  items.value.some(
    (item) =>
      Boolean(item.result?.game_id) &&
      (item.editStem.trim() !== item.origStem ||
        item.editFolderId !== item.origFolderId),
  ),
)
const canStartImport = computed(() => {
  if (!items.value.length) return false
  if (hasDiskPaths.value && fileAction.value === 'none') return true
  return targetFolderId.value != null
})

function statusLabel(status: PendingImportEntry['status']): string {
  if (status === 'imported') return '已导入'
  if (status === 'skipped') return '已存在'
  if (status === 'error') return '失败'
  if (status === 'importing') return '解析中'
  return '待解析'
}

function matchupFor(item: PendingImportEntry): string {
  return gameMatchup(item.result?.player_details || [], props.perspectiveRace || null)
}

function formatPlayers(item: PendingImportEntry): string {
  const players = item.result?.player_details || []
  return players
    .slice(0, 2)
    .map((p) => (p.is_winner ? `${p.name}★` : p.name))
    .join(' vs ')
}

function applySmartName(item: PendingImportEntry) {
  if (!item.result) return
  item.editStem = stripReplayExt(
    smartReplayName(item.result, props.perspectiveRace || null),
  )
}

function applySmartNameAll() {
  for (const item of items.value) {
    if (item.result?.game_id) applySmartName(item)
  }
}

async function startImport() {
  if (!canStartImport.value) return
  error.value = ''
  phase.value = 'importing'

  for (const item of items.value) {
    item.status = 'importing'
    try {
      const result = item.path
        ? await api.importFile(item.path, {
            folder_id:
              fileAction.value === 'none' ? targetFolderId.value : targetFolderId.value,
            file_action: fileAction.value,
          })
        : await api.importRawFile(item.file!, targetFolderId.value)

      item.result = result
      item.status = result.already_exists ? 'skipped' : 'imported'
      item.origStem = stripReplayExt(result.file_name || item.sourceLabel)
      item.editStem = item.origStem
      item.origFolderId = result.folder_id ?? targetFolderId.value
      item.editFolderId = item.origFolderId
    } catch (exc) {
      item.status = 'error'
      item.error = exc instanceof Error ? exc.message : String(exc)
    }
  }

  phase.value = 'review'
  emit('done', targetFolderId.value)
}

async function applyEdits() {
  applying.value = true
  error.value = ''
  const errors: string[] = []
  let lastFolderId = targetFolderId.value

  for (const item of items.value) {
    if (!item.result?.game_id) continue
    const nextStem = item.editStem.trim()
    const nextFolderId = item.editFolderId
    const changed = nextStem !== item.origStem || nextFolderId !== item.origFolderId
    if (!changed) continue

    try {
      const updated = await api.updateGame(item.result.game_id, {
        file_name: `${nextStem}.SC2Replay`,
        folder_id: nextFolderId ?? undefined,
      })
      item.origStem = stripReplayExt(updated.file_name)
      item.editStem = item.origStem
      item.origFolderId = updated.folder_id
      item.editFolderId = updated.folder_id
      item.result = {
        ...item.result,
        file_name: updated.file_name,
        file_path: updated.file_path,
        folder_id: updated.folder_id,
      }
      lastFolderId = updated.folder_id
    } catch (exc) {
      errors.push(`${item.sourceLabel}: ${exc instanceof Error ? exc.message : String(exc)}`)
    }
  }

  applying.value = false
  if (errors.length) {
    error.value = errors.join('；')
  }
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
  width: min(760px, calc(100vw - 32px));
  max-height: calc(100vh - 64px);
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
  padding: 14px 18px;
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
  gap: 12px;
  padding: 16px 18px;
  overflow: auto;
  min-height: 0;
}

.config-grid {
  display: grid;
  grid-template-columns: 1.2fr 1fr;
  gap: 12px;
}

.field {
  display: flex;
  flex-direction: column;
  gap: 5px;
  color: #8ca6c8;
  font-size: 11px;
}

.field select {
  height: 32px;
  padding: 0 8px;
  border: 1px solid #1f395b;
  border-radius: 6px;
  background: #060c17;
  color: #dcecff;
  font-size: 12px;
  outline: none;
}

.folder-select-row {
  display: flex;
  gap: 6px;
}

.folder-select-row select {
  flex: 1;
  min-width: 0;
}

.static-note {
  height: 32px;
  display: flex;
  align-items: center;
  padding: 0 10px;
  border: 1px solid #162a45;
  border-radius: 6px;
  background: #060c17;
  color: #7c98ba;
  font-size: 11px;
}

.pending-list,
.result-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
  max-height: 360px;
  overflow: auto;
}

.pending-row {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 7px 10px;
  border: 1px solid #162a45;
  border-radius: 7px;
  background: #060d18;
}

.pending-badge {
  padding: 2px 5px;
  border-radius: 4px;
  background: #173659;
  color: #7ab8f5;
  font-size: 9px;
  font-weight: 700;
}

.pending-name {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 12px;
  color: #bdd4ed;
}

.progress-banner {
  padding: 10px 12px;
  border: 1px solid #245080;
  border-radius: 7px;
  background: rgba(29, 87, 148, 0.2);
  color: #a9d2ff;
  font-size: 12px;
}

.review-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.review-stats {
  color: #8ca6c8;
  font-size: 12px;
}

.result-row {
  display: flex;
  flex-direction: column;
  gap: 7px;
  padding: 9px 11px;
  border: 1px solid #162a45;
  border-radius: 8px;
  background: #060d18;
}

.result-row.error {
  border-color: rgba(224, 92, 92, 0.45);
}

.result-top {
  display: flex;
  align-items: center;
  gap: 7px;
  min-width: 0;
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

.status-pill.imported {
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

.matchup-pill {
  flex: none;
  padding: 2px 6px;
  border-radius: 4px;
  background: rgba(61, 127, 196, 0.22);
  color: #8cc4ff;
  font-size: 10px;
  font-weight: 700;
}

.result-meta {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 12px;
  color: #c8dcf2;
}

.open-btn {
  flex: none;
  height: 24px;
  padding: 0 8px;
  border: 1px solid #2b598a;
  border-radius: 5px;
  background: transparent;
  color: #8dc2fa;
  font-size: 11px;
  cursor: pointer;
}

.open-btn:hover {
  background: #173a61;
  color: #fff;
}

.result-edit {
  display: flex;
  gap: 6px;
  align-items: center;
}

.rename-input {
  flex: 1;
  min-width: 0;
  height: 28px;
  padding: 0 8px;
  border: 1px solid #1f395b;
  border-radius: 5px;
  background: #040912;
  color: #dcecff;
  font-size: 11px;
  outline: none;
}

.rename-input:focus {
  border-color: #3d7fc4;
}

.folder-select {
  width: 170px;
  height: 28px;
  padding: 0 6px;
  border: 1px solid #1f395b;
  border-radius: 5px;
  background: #040912;
  color: #dcecff;
  font-size: 11px;
}

.smart-btn {
  height: 26px;
  padding: 0 9px;
  border: 1px solid #2e67a3;
  border-radius: 5px;
  background: rgba(29, 87, 148, 0.28);
  color: #a9d2ff;
  font-size: 11px;
  cursor: pointer;
}

.smart-btn.small {
  height: 28px;
  padding: 0 8px;
}

.smart-btn:hover {
  background: rgba(29, 87, 148, 0.55);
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
