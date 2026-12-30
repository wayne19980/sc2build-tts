<template>
  <div class="modal-backdrop" @mousedown.self="$emit('close')">
    <div class="modal-card">
      <header class="modal-head">
        <h3>{{ title }}</h3>
        <button class="close-btn" @click="$emit('close')">×</button>
      </header>

      <div class="modal-body">
        <template v-if="mode === 'edit' && replay">
          <div class="meta-strip">
            <span class="matchup-pill">{{ matchupText }}</span>
            <span class="meta-map">{{ replay.map_name || 'Unknown Map' }}</span>
            <button type="button" class="smart-btn" @click="applyPrettyName">
              prettyPrint
            </button>
            <button type="button" class="smart-btn" @click="applySmartName">
              对抗简洁
            </button>
          </div>
          <label class="field">
            <span>文件名（自动保留 .SC2Replay 后缀）</span>
            <input
              ref="nameInputRef"
              v-model="fileNameStem"
              placeholder="输入新文件名"
              @keyup.enter="submit"
            />
          </label>
          <label class="field">
            <span>所属目录</span>
            <select v-model.number="targetFolderId">
              <option v-for="item in treeOptions" :key="item.id" :value="item.id">
                {{ '　'.repeat(item.depth) }}{{ item.name }}
              </option>
            </select>
          </label>
          <div class="preview-line">
            将保存为：<code>{{ previewName }}</code>
          </div>
          <div class="hint">
            会同步重命名或移动磁盘上的真实 .SC2Replay 文件。
          </div>
        </template>

        <template v-else-if="mode === 'delete' && replay">
          <p class="confirm-text">
            确定删除录像 <strong>「{{ replay.file_name }}」</strong> 吗？
          </p>
          <div v-if="replay.file_path" class="path-preview">{{ replay.file_path }}</div>
          <label class="check-row danger">
            <input v-model="deleteFile" type="checkbox" />
            <span>同时永久删除磁盘上的 .SC2Replay 文件</span>
          </label>
        </template>

        <div v-if="error" class="error-box">{{ error }}</div>
      </div>

      <footer class="modal-foot">
        <button type="button" class="btn" @click="$emit('close')">取消</button>
        <button
          type="button"
          class="btn"
          :class="mode === 'delete' ? 'danger-btn' : 'primary-btn'"
          :disabled="busy || !canSubmit"
          @click="submit"
        >
          {{ busy ? '处理中…' : submitLabel }}
        </button>
      </footer>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onMounted, ref } from 'vue'
import type { FolderReplay, FolderTreeNode, Race } from '../../types-analysis'
import { gameMatchup, prettyReplayName, smartReplayName, stripReplayExt } from '../../utils/replay'

const props = defineProps<{
  mode: 'edit' | 'delete'
  replay: FolderReplay | null
  treeOptions: FolderTreeNode[]
  perspectiveRace?: Race | null
  busy?: boolean
  error?: string
}>()

const emit = defineEmits<{
  (event: 'close'): void
  (
    event: 'edit',
    payload: { gameId: number; file_name: string; folder_id: number },
  ): void
  (event: 'delete', payload: { gameId: number; deleteFile: boolean }): void
}>()

const nameInputRef = ref<HTMLInputElement | null>(null)
const fileNameStem = ref(stripReplayExt(props.replay?.file_name || ''))
const targetFolderId = ref<number>(props.replay?.folder_id ?? props.treeOptions[0]?.id ?? 0)
const deleteFile = ref(false)

const title = computed(() => (props.mode === 'edit' ? '重命名 / 移动录像' : '删除录像'))
const submitLabel = computed(() =>
  props.mode === 'edit' ? '保存' : deleteFile.value ? '删除并删文件' : '移出录像库',
)

const matchupText = computed(() =>
  props.replay ? gameMatchup(props.replay.player_details, props.perspectiveRace || null) : '?',
)

const previewName = computed(() => `${fileNameStem.value.trim() || 'replay'}.SC2Replay`)

const canSubmit = computed(() => {
  if (!props.replay) return false
  if (props.mode === 'edit') return Boolean(fileNameStem.value.trim() && targetFolderId.value)
  return true
})

onMounted(() => {
  void nextTick(() => {
    if (props.mode === 'edit') {
      nameInputRef.value?.focus()
      nameInputRef.value?.select()
    }
  })
})

function applyPrettyName() {
  if (!props.replay) return
  fileNameStem.value = stripReplayExt(
    prettyReplayName({
      map_name: props.replay.map_name,
      played_at: props.replay.played_at,
      game_type: props.replay.game_type,
      player_details: props.replay.player_details,
    }),
  )
}

function applySmartName() {
  if (!props.replay) return
  fileNameStem.value = stripReplayExt(
    smartReplayName(props.replay, props.perspectiveRace || null),
  )
}

function submit() {
  if (!props.replay || !canSubmit.value || props.busy) return
  if (props.mode === 'edit') {
    emit('edit', {
      gameId: props.replay.game_id,
      file_name: previewName.value,
      folder_id: targetFolderId.value,
    })
  } else {
    emit('delete', { gameId: props.replay.game_id, deleteFile: deleteFile.value })
  }
}
</script>

<style scoped>
.modal-backdrop {
  position: fixed;
  inset: 0;
  z-index: 90;
  display: grid;
  place-items: center;
  background: rgba(2, 6, 14, 0.72);
  backdrop-filter: blur(3px);
}

.modal-card {
  width: min(500px, calc(100vw - 32px));
  border: 1px solid #24466f;
  border-radius: 12px;
  background: #081220;
  box-shadow: 0 24px 64px rgba(0, 0, 0, 0.65);
  color: #dcecff;
}

.modal-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 13px 16px;
  border-bottom: 1px solid #162a45;
}

.modal-head h3 {
  margin: 0;
  font-size: 14px;
  font-weight: 700;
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

.close-btn:hover {
  background: #102036;
  color: #fff;
}

.modal-body {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 16px;
}

.meta-strip {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 7px 9px;
  border: 1px solid #162a45;
  border-radius: 7px;
  background: #060c17;
}

.matchup-pill {
  padding: 2px 6px;
  border-radius: 4px;
  background: rgba(61, 127, 196, 0.22);
  color: #8cc4ff;
  font-size: 11px;
  font-weight: 700;
}

.meta-map {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: #bdd4ed;
  font-size: 12px;
}

.smart-btn {
  height: 24px;
  padding: 0 8px;
  border: 1px solid #2e67a3;
  border-radius: 5px;
  background: rgba(29, 87, 148, 0.28);
  color: #a9d2ff;
  font-size: 11px;
  cursor: pointer;
}

.smart-btn:hover {
  background: rgba(29, 87, 148, 0.55);
  color: #fff;
}

.field {
  display: flex;
  flex-direction: column;
  gap: 5px;
  color: #8ca6c8;
  font-size: 11px;
}

.field input,
.field select {
  height: 32px;
  padding: 0 9px;
  border: 1px solid #1f395b;
  border-radius: 6px;
  background: #060c17;
  color: #dcecff;
  font-size: 12px;
  outline: none;
}

.field input:focus,
.field select:focus {
  border-color: #3d7fc4;
}

.preview-line {
  font-size: 11px;
  color: #6d89aa;
  word-break: break-all;
}

.preview-line code {
  color: #9ecbff;
  font-family: ui-monospace, Consolas, monospace;
}

.hint {
  color: #607d9e;
  font-size: 11px;
}

.confirm-text {
  margin: 0;
  font-size: 13px;
  word-break: break-all;
}

.path-preview {
  padding: 6px 9px;
  border-radius: 6px;
  background: #060c17;
  border: 1px solid #162a45;
  color: #7a96b8;
  font-size: 11px;
  word-break: break-all;
}

.check-row {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 12px;
  color: #f0a4a4;
  cursor: pointer;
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
  padding: 12px 16px;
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

.danger-btn {
  border-color: #b84242;
  background: #8f2d2d;
  color: #fff;
}

.danger-btn:hover:not(:disabled) {
  background: #a83737;
}
</style>
