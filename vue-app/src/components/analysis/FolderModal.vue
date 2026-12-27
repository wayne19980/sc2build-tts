<template>
  <div class="modal-backdrop" @mousedown.self="$emit('close')">
    <div class="modal-card">
      <header class="modal-head">
        <h3>{{ title }}</h3>
        <button class="close-btn" @click="$emit('close')">×</button>
      </header>

      <div class="modal-body">
        <template v-if="mode === 'create'">
          <div class="segmented-row">
            <button
              type="button"
              :class="{ active: createKind === 'child' }"
              :disabled="!parentOptions.length"
              @click="createKind = 'child'"
            >
              新建子目录
            </button>
            <button
              type="button"
              :class="{ active: createKind === 'root' }"
              @click="createKind = 'root'"
            >
              添加/新建根目录
            </button>
          </div>

          <template v-if="createKind === 'child'">
            <label class="field">
              <span>父目录</span>
              <select v-model.number="parentId">
                <option v-for="item in parentOptions" :key="item.id" :value="item.id">
                  {{ '　'.repeat(item.depth) }}{{ item.name }}
                </option>
              </select>
            </label>
            <label class="field">
              <span>子目录名称</span>
              <input
                ref="nameInputRef"
                v-model="folderName"
                placeholder="例如：TvP、GSL、2026-04"
                @keyup.enter="submit"
              />
            </label>
          </template>

          <template v-else>
            <label class="field">
              <span>目录磁盘路径</span>
              <div class="path-input-row">
                <input
                  ref="nameInputRef"
                  v-model="folderPath"
                  placeholder="D:\Replays\SC2"
                  @keyup.enter="submit"
                />
                <button v-if="isDesktop" type="button" class="btn" @click="browseRoot">
                  浏览
                </button>
              </div>
            </label>
            <div class="hint">如果路径不存在，将自动在磁盘上创建该目录。</div>
          </template>
        </template>

        <template v-else-if="mode === 'edit'">
          <label class="field">
            <span>目录名称</span>
            <input
              ref="nameInputRef"
              v-model="folderName"
              placeholder="输入新目录名"
              @keyup.enter="submit"
            />
          </label>
          <label class="field">
            <span>所在父目录（可选移动）</span>
            <select v-model="moveParentId">
              <option :value="null">保持当前层级</option>
              <option v-for="item in validMoveParents" :key="item.id" :value="item.id">
                {{ '　'.repeat(item.depth) }}{{ item.name }}
              </option>
            </select>
          </label>
          <div class="hint">
            会同步重命名/移动磁盘上的真实目录，并更新其下所有子目录和录像路径。
          </div>
        </template>

        <template v-else-if="mode === 'delete'">
          <p class="confirm-text">
            确定删除目录 <strong>「{{ folder?.name }}」</strong> 吗？
          </p>
          <div class="path-preview" :title="folder?.path">{{ folder?.path }}</div>
          <label class="check-row">
            <input v-model="recursive" type="checkbox" :disabled="deleteFiles" />
            <span>同时从库中移除下属子目录记录</span>
          </label>
          <label class="check-row danger">
            <input v-model="deleteFiles" type="checkbox" />
            <span>同时永久删除磁盘上的真实目录和全部录像文件</span>
          </label>
          <div v-if="deleteFiles" class="warn-text">
            注意：磁盘文件删除后无法恢复！
          </div>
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
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import type { FolderInfo, FolderTreeNode } from '../../types-analysis'
import { isFolderDescendant } from '../../utils/replay'
import { isTauriRuntime, pickDirectory } from '../../composables/useTauri'

const props = defineProps<{
  mode: 'create' | 'edit' | 'delete'
  folders: FolderInfo[]
  treeOptions: FolderTreeNode[]
  folder?: FolderInfo | null
  initialParentId?: number | null
  busy?: boolean
  error?: string
}>()

const emit = defineEmits<{
  (event: 'close'): void
  (
    event: 'create',
    payload: { parent_id?: number; name?: string; path?: string },
  ): void
  (event: 'edit', payload: { folderId: number; name: string; parent_id?: number }): void
  (
    event: 'delete',
    payload: { folderId: number; deleteFiles: boolean; recursive: boolean },
  ): void
}>()

const isDesktop = isTauriRuntime()
const nameInputRef = ref<HTMLInputElement | null>(null)

const createKind = ref<'child' | 'root'>(props.treeOptions.length ? 'child' : 'root')
const parentId = ref<number | null>(
  props.initialParentId ?? props.treeOptions[0]?.id ?? null,
)
const folderName = ref(props.mode === 'edit' ? props.folder?.name || '' : '')
const folderPath = ref('')
const moveParentId = ref<number | null>(null)
const deleteFiles = ref(false)
const recursive = ref(false)

watch(deleteFiles, (checked) => {
  if (checked) recursive.value = true
})

const parentOptions = computed(() => props.treeOptions)

const validMoveParents = computed(() => {
  if (!props.folder) return []
  return props.treeOptions.filter(
    (item) =>
      item.id !== props.folder!.id &&
      !isFolderDescendant(item.id, props.folder!.id, props.folders),
  )
})

const title = computed(() => {
  if (props.mode === 'create') return '新建目录'
  if (props.mode === 'edit') return '重命名 / 移动目录'
  return '删除目录'
})

const submitLabel = computed(() => {
  if (props.mode === 'create') return '创建'
  if (props.mode === 'edit') return '保存'
  return deleteFiles.value ? '删除并清理磁盘' : '移出录像库'
})

const canSubmit = computed(() => {
  if (props.mode === 'create') {
    if (createKind.value === 'child') return Boolean(parentId.value && folderName.value.trim())
    return Boolean(folderPath.value.trim())
  }
  if (props.mode === 'edit') {
    return Boolean(props.folder && folderName.value.trim())
  }
  return Boolean(props.folder)
})

onMounted(() => {
  void nextTick(() => {
    nameInputRef.value?.focus()
    if (props.mode === 'edit') nameInputRef.value?.select()
  })
})

async function browseRoot() {
  const picked = await pickDirectory()
  if (picked) folderPath.value = picked
}

function submit() {
  if (!canSubmit.value || props.busy) return
  if (props.mode === 'create') {
    if (createKind.value === 'child' && parentId.value != null) {
      emit('create', { parent_id: parentId.value, name: folderName.value.trim() })
    } else {
      emit('create', { path: folderPath.value.trim() })
    }
  } else if (props.mode === 'edit' && props.folder) {
    emit('edit', {
      folderId: props.folder.id,
      name: folderName.value.trim(),
      parent_id: moveParentId.value ?? undefined,
    })
  } else if (props.mode === 'delete' && props.folder) {
    emit('delete', {
      folderId: props.folder.id,
      deleteFiles: deleteFiles.value,
      recursive: recursive.value || deleteFiles.value,
    })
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
  width: min(460px, calc(100vw - 32px));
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

.segmented-row {
  display: grid;
  grid-template-columns: 1fr 1fr;
  border: 1px solid #1d3352;
  border-radius: 7px;
  overflow: hidden;
}

.segmented-row button {
  height: 30px;
  border: 0;
  background: #060d18;
  color: #7f9ab9;
  font-size: 12px;
  cursor: pointer;
}

.segmented-row button.active {
  background: #173a61;
  color: #eaf4ff;
  font-weight: 600;
}

.segmented-row button:disabled {
  opacity: 0.4;
  cursor: not-allowed;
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

.path-input-row {
  display: flex;
  gap: 6px;
}

.path-input-row input {
  flex: 1;
  min-width: 0;
}

.hint {
  color: #607d9e;
  font-size: 11px;
  line-height: 1.4;
}

.confirm-text {
  margin: 0;
  font-size: 13px;
  color: #dcecff;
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
  color: #b7cde6;
  cursor: pointer;
}

.check-row.danger {
  color: #f0a4a4;
}

.warn-text {
  padding: 6px 9px;
  border: 1px solid rgba(224, 92, 92, 0.35);
  border-radius: 6px;
  background: rgba(224, 92, 92, 0.1);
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
