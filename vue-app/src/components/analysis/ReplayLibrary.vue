<template>
  <div class="library">
    <header class="library-head">
      <div class="head-left">
        <div class="eyebrow">Replay Library</div>
        <div class="title-row">
          <h2>{{ folderName || '对局列表' }}</h2>
          <label
            v-if="hasSubfolders"
            class="subfolder-toggle"
            title="同时显示下属子目录里的录像"
          >
            <input
              type="checkbox"
              :checked="includeSubfolders"
              @change="$emit('toggle-subfolders', ($event.target as HTMLInputElement).checked)"
            />
            <span>含子目录</span>
          </label>
          <button
            class="organize-btn"
            :disabled="analyzingFolder || !replays.length"
            :title="
              includeSubfolders
                ? '批量重命名并整理当前目录及其子目录'
                : '批量重命名并整理当前目录'
            "
            @click="$emit('organize-folder')"
          >
            {{ includeSubfolders ? '整理本目录(含子)' : '整理本目录' }}
          </button>
          <button
            v-if="unanalyzedCount > 0"
            class="analyze-btn"
            :disabled="analyzingFolder"
            title="解析当前目录录像的兵种、科技与经济数据"
            @click="$emit('analyze-folder')"
          >
            {{
              analyzingFolder
                ? '正在深度分析…'
                : `深度分析本目录 (${analyzedCount}/${totalCount})`
            }}
          </button>
        </div>
      </div>

      <div class="head-right">
        <span class="library-count">
          {{
            filteredReplays.length === replays.length
              ? replays.length
              : `${filteredReplays.length} / ${replays.length}`
          }}
          <template v-if="truncated && totalCount > replays.length">
            / {{ totalCount }}
          </template>
          场
        </span>
        <span v-if="viewMode === 'cards'" class="phase-legend">
          <i class="phase-dot early" />前
          <i class="phase-dot mid" />中
          <i class="phase-dot late" />后
        </span>
        <div class="view-switch">
          <button
            :class="{ active: viewMode === 'cards' }"
            title="卡片视图（兵种与科技概览）"
            @click="viewMode = 'cards'"
          >
            卡片
          </button>
          <button
            :class="{ active: viewMode === 'files' }"
            title="文件浏览器视图（表格/排序/整理）"
            @click="viewMode = 'files'"
          >
            文件列表
          </button>
        </div>
      </div>
    </header>

    <div
      class="dropzone"
      :class="{ active: dropActive }"
      @dragover.prevent="onDropzoneDragOver"
      @dragleave="onDropzoneDragLeave"
      @drop.prevent="onDropzoneDrop"
      @click="$emit('pick-files')"
    >
      <input
        v-if="!isDesktop"
        ref="fileInputRef"
        type="file"
        accept=".SC2Replay,.sc2replay"
        multiple
        hidden
        @change="onFileInputChange"
      />
      <span class="dropzone-icon">＋</span>
      <span class="dropzone-text">
        拖入 <b>.SC2Replay</b> 到此处解析，或点击选择录像（支持多选、选目标目录、重命名整理）
      </span>
    </div>

    <div v-if="!loading && replays.length" class="library-filters">
      <div class="filter-row-primary">
        <div class="filter-group">
          <span class="filter-label">我方</span>
          <div class="filter-races">
            <button :class="{ active: !filterRace }" @click="setFilterRace(null)">
              全部
            </button>
            <button
              v-for="race in races"
              :key="race"
              :class="[race.toLowerCase(), { active: filterRace === race }]"
              @click="setFilterRace(filterRace === race ? null : race)"
            >
              {{ race }}
            </button>
          </div>
        </div>

        <div class="filter-group">
          <span class="filter-label">对抗</span>
          <div class="filter-matchups">
            <button
              :class="{ active: !filterMatchup }"
              @click="filterMatchup = null"
            >
              全部
            </button>
            <button
              v-for="mu in matchupOptions"
              :key="mu"
              :class="{ active: filterMatchup === mu }"
              @click="filterMatchup = filterMatchup === mu ? null : mu"
            >
              {{ mu }}
            </button>
          </div>
        </div>

        <input
          v-model="filterId"
          class="filter-id"
          placeholder="搜索 玩家 / 地图 / 文件名 / ID"
        />
      </div>

      <div class="filter-row-secondary">
        <div v-if="filterRace" class="filter-target">
          <button
            :class="{ active: itemFilterTarget === 'self' }"
            @click="itemFilterTarget = 'self'"
          >
            我方单位
          </button>
          <button
            :class="{ active: itemFilterTarget === 'opponent' }"
            @click="itemFilterTarget = 'opponent'"
          >
            对手单位
          </button>
          <button
            :class="{ active: itemFilterTarget === 'either' }"
            @click="itemFilterTarget = 'either'"
          >
            双方
          </button>
        </div>

        <div ref="pickerRef" class="filter-picker">
          <button
            class="filter-picker-button"
            :class="{ active: selectedItems.length }"
            @click="filtersOpen = !filtersOpen"
          >
            <span>
              详细筛选：兵种 / 科技 / 建筑
              <template v-if="itemPickerRace"> ({{ itemPickerRace }})</template>
            </span>
            <span v-if="selectedItems.length" class="filter-count-badge">
              {{ selectedItems.length }}
            </span>
            <span class="filter-caret">▾</span>
          </button>

          <div v-if="filtersOpen" class="filter-panel" @click.stop>
            <div class="filter-columns">
              <section
                v-for="column in filterColumns"
                :key="column.key"
                class="filter-column"
              >
                <div class="filter-column-title">{{ column.title }}</div>
                <div class="filter-option-grid">
                  <button
                    v-for="item in column.items"
                    :key="item.key"
                    class="filter-option"
                    :class="{ selected: selectedItems.includes(item.key) }"
                    :title="`${displayName(item)} · ${item.race}`"
                    @click="toggleFilterItem(item.key)"
                  >
                    <img :src="itemIconUrl(item)" :alt="item.name" draggable="false" />
                  </button>
                </div>
              </section>
            </div>
            <footer class="filter-panel-footer">
              <span class="filter-hint">
                匹配任一已选项
                <template v-if="filterRace">
                  · 范围：{{
                    itemFilterTarget === 'self'
                      ? '我方'
                      : itemFilterTarget === 'opponent'
                        ? '对手'
                        : '双方'
                  }}
                </template>
              </span>
              <button
                v-if="selectedItems.length"
                class="filter-panel-clear"
                @click="selectedItems = []"
              >
                清空
              </button>
              <button class="filter-panel-done" @click="filtersOpen = false">完成</button>
            </footer>
          </div>
        </div>

        <div v-if="selectedItems.length" class="filter-selected">
          <button
            v-for="item in selectedCatalogItems"
            :key="item.key"
            class="filter-selected-chip"
            :title="displayName(item)"
            @click="toggleFilterItem(item.key)"
          >
            <img :src="itemIconUrl(item)" :alt="item.name" draggable="false" />
            <span class="selected-remove">×</span>
          </button>
        </div>

        <button v-if="hasFilters" class="filter-clear" @click="clearFilters">清除筛选</button>
      </div>
    </div>

    <div v-if="loading" class="library-empty">正在读取对局…</div>
    <div v-else-if="replays.length === 0" class="library-empty">
      这个文件夹还没有导入录像，拖入 .SC2Replay 即可开始解析
    </div>
    <div v-else-if="filteredReplays.length === 0" class="library-empty">
      没有符合筛选条件的对局
    </div>

    <!-- Card View -->
    <div v-else-if="viewMode === 'cards'" class="replay-list">
      <div
        v-for="replay in sortedReplays"
        :key="replayKey(replay)"
        class="replay-card"
        draggable="true"
        @click="$emit('open', replay, filterRace)"
        @dragstart="onDragReplayStart($event, replay)"
        @dragend="$emit('drag-replay-end')"
      >
        <div class="replay-map">
          <div class="map-top-row">
            <span class="matchup-badge" :class="matchupBadgeClass(replay)">
              {{ replayMatchup(replay) }}
            </span>
            <span class="map-duration">{{ formatClock(replay.duration_sec || 0) }}</span>
            <span
              v-if="replay.is_analyzed === false"
              class="shallow-badge"
              title="点击将自动深度分析并打开科技树"
            >
              浅扫描
            </span>
            <div class="card-actions" @click.stop>
              <button
                class="card-action-btn"
                title="重命名 / 移动"
                @click="$emit('edit-replay', replay)"
              >
                ✎
              </button>
              <button
                class="card-action-btn"
                title="在文件管理器中定位"
                @click="$emit('reveal-replay', replay)"
              >
                ↗
              </button>
              <button
                class="card-action-btn danger"
                title="删除录像"
                @click="$emit('delete-replay', replay)"
              >
                ×
              </button>
            </div>
          </div>
          <div class="map-name" :title="replay.map_name || 'Unknown Map'">
            {{ replay.map_name || 'Unknown Map' }}
          </div>
          <div class="map-meta">
            <span v-if="includeSubfolders" class="folder-tag">{{ replay.folder_name }}</span>
            <span v-if="replay.played_at">{{ formatShortDate(replay.played_at) }}</span>
            <span v-if="replay.winner" class="winner">胜 {{ replay.winner }}</span>
          </div>
          <div class="map-file" :title="replay.file_name">{{ replay.file_name }}</div>
        </div>

        <div
          v-for="player in orderedPlayers(replay)"
          :key="player.id"
          class="player-summary"
          :class="{ perspective: filterRace && raceFromName(player.race) === filterRace }"
        >
          <div class="player-head">
            <span class="race-badge" :class="raceClass(player.race)">
              {{ raceLetter(player.race) }}
            </span>
            <span class="player-name">{{ player.name }}</span>
            <span class="player-result" :class="{ win: player.is_winner }">
              {{ player.is_winner ? 'WIN' : player.result || '—' }}
            </span>
          </div>

          <template v-if="replay.is_analyzed === false">
            <div class="shallow-hint">点击自动深度分析兵种与科技树</div>
          </template>
          <template v-else>
            <div class="summary-line units-line">
              <span class="summary-label">兵种</span>
              <div class="chip-row">
                <span
                  v-for="unit in unitPreview(player)"
                  :key="unit.key"
                  class="unit-chip"
                  :title="unit.name"
                >
                  <img v-if="unit.icon" :src="unit.icon" :alt="unit.name" draggable="false" />
                  <span class="chip-count">{{ unit.count }}</span>
                </span>
                <span v-if="unitPreview(player).length === 0" class="none">—</span>
              </div>
            </div>

            <div class="summary-line tech-line">
              <span class="summary-label">科技</span>
              <div class="tech-groups">
                <div v-for="phase in phases" :key="phase.key" class="tech-phase">
                  <span class="phase-label" :class="phase.key">{{ phase.short }}</span>
                  <div class="tech-icons">
                    <span
                      v-for="tech in phaseTech(player, phase.key)"
                      :key="tech.tech"
                      class="tech-chip"
                      :title="`${techName(tech.tech)} ${formatClock(tech.t_sec)}`"
                    >
                      <img
                        v-if="techIcon(tech.tech)"
                        :src="techIcon(tech.tech)"
                        :alt="techName(tech.tech)"
                        draggable="false"
                      />
                    </span>
                    <span v-if="phaseTech(player, phase.key).length === 0" class="none">—</span>
                  </div>
                </div>
              </div>
            </div>
          </template>
        </div>
      </div>
    </div>

    <!-- File Browser Table View -->
    <div v-else class="file-browser">
      <table class="file-table">
        <thead>
          <tr>
            <th class="sortable" @click="toggleSort('file_name')">
              文件名 <span class="sort-arrow">{{ sortIndicator('file_name') }}</span>
            </th>
            <th class="sortable col-mu" @click="toggleSort('matchup')">
              对抗 <span class="sort-arrow">{{ sortIndicator('matchup') }}</span>
            </th>
            <th class="sortable col-map" @click="toggleSort('map_name')">
              地图 <span class="sort-arrow">{{ sortIndicator('map_name') }}</span>
            </th>
            <th class="col-players">选手</th>
            <th v-if="includeSubfolders" class="col-folder">目录</th>
            <th class="sortable col-dur" @click="toggleSort('duration_sec')">
              时长 <span class="sort-arrow">{{ sortIndicator('duration_sec') }}</span>
            </th>
            <th class="col-size">大小</th>
            <th class="sortable col-date" @click="toggleSort('played_at')">
              日期 <span class="sort-arrow">{{ sortIndicator('played_at') }}</span>
            </th>
            <th class="col-actions">操作</th>
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="replay in sortedReplays"
            :key="replayKey(replay)"
            class="file-row"
            draggable="true"
            @dblclick="$emit('open', replay, filterRace)"
            @dragstart="onDragReplayStart($event, replay)"
            @dragend="$emit('drag-replay-end')"
          >
            <td class="cell-file" :title="replay.file_path || replay.file_name">
              <span class="file-icon">▣</span>
              <span class="file-text">{{ replay.file_name }}</span>
            </td>
            <td class="col-mu">
              <span class="matchup-badge" :class="matchupBadgeClass(replay)">
                {{ replayMatchup(replay) }}
              </span>
            </td>
            <td class="col-map" :title="replay.map_name || ''">
              {{ replay.map_name || 'Unknown Map' }}
            </td>
            <td class="col-players">
              <span
                v-for="(player, idx) in orderedPlayers(replay)"
                :key="player.id"
                class="table-player"
              >
                <span v-if="idx > 0" class="table-vs">vs</span>
                <span class="mini-race" :class="raceClass(player.race)">
                  {{ raceLetter(player.race) }}
                </span>
                <span :class="{ 'table-winner': player.is_winner }">{{ player.name }}</span>
              </span>
            </td>
            <td v-if="includeSubfolders" class="col-folder">{{ replay.folder_name }}</td>
            <td class="col-dur">{{ formatClock(replay.duration_sec || 0) }}</td>
            <td class="col-size">{{ formatFileSize(replay.file_size) }}</td>
            <td class="col-date">{{ formatShortDate(replay.played_at) }}</td>
            <td class="col-actions" @click.stop>
              <button
                class="row-btn"
                title="打开复盘"
                @click="$emit('open', replay, filterRace)"
              >
                打开
              </button>
              <button
                class="row-btn"
                title="重命名 / 移动"
                @click="$emit('edit-replay', replay)"
              >
                改名
              </button>
              <button
                class="row-btn"
                title="在文件管理器中定位"
                @click="$emit('reveal-replay', replay)"
              >
                定位
              </button>
              <button
                class="row-btn danger"
                title="删除"
                @click="$emit('delete-replay', replay)"
              >
                删
              </button>
            </td>
          </tr>
        </tbody>
      </table>
      <div class="file-browser-hint">
        提示：双击行打开复盘；拖动任意行或卡片到左侧目录可快速移动文件。
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import type {
  FolderReplay,
  FolderReplayPlayer,
  ItemFilterTarget,
  LibraryViewMode,
  Race,
} from '../../types-analysis'
import {
  AUTO_SPAWNED_UNITS,
  WORKER_UNITS,
  catalog,
  type CatalogItem,
  formatClock,
  iconUrl,
  itemIconUrl,
  raceFromName,
  resolveItem,
} from '../../data/catalog'
import {
  flipMatchupForRace,
  formatFileSize,
  formatShortDate,
  gameMatchup,
  matchesPerspectiveAndMatchup,
  matchupsForRace,
  opponentRaceFor,
} from '../../utils/replay'
import { useLanguage } from '../../composables/useLanguage'
import { useSettings } from '../../composables/useSettings'
import { isTauriRuntime } from '../../composables/useTauri'

const props = defineProps<{
  replays: FolderReplay[]
  folderName: string
  loading: boolean
  hasSubfolders: boolean
  includeSubfolders: boolean
  perspectiveRace: Race | null
  totalCount?: number
  truncated?: boolean
  analyzingFolder?: boolean
}>()

const emit = defineEmits<{
  (event: 'open', replay: FolderReplay, preferredRace: Race | null): void
  (event: 'update:perspectiveRace', race: Race | null): void
  (event: 'toggle-subfolders', value: boolean): void
  (event: 'edit-replay', replay: FolderReplay): void
  (event: 'delete-replay', replay: FolderReplay): void
  (event: 'reveal-replay', replay: FolderReplay): void
  (event: 'drag-replay-start', replay: FolderReplay): void
  (event: 'drag-replay-end'): void
  (event: 'pick-files'): void
  (event: 'drop-browser-files', files: File[]): void
  (event: 'analyze-folder'): void
  (event: 'organize-folder'): void
}>()

const totalCount = computed(() => props.totalCount ?? props.replays.length)
const analyzedCount = computed(
  () => props.replays.filter((r) => r.is_analyzed !== false).length,
)
const unanalyzedCount = computed(() =>
  Math.max(0, totalCount.value - analyzedCount.value),
)

function replayKey(replay: FolderReplay): string {
  return replay.file_path || `game-${replay.game_id}`
}

const { displayName } = useLanguage()
const { settings } = useSettings()
const isDesktop = isTauriRuntime()

const viewMode = ref<LibraryViewMode>(
  localStorage.getItem('sc2-library-view') === 'files' ? 'files' : 'cards',
)
watch(viewMode, (mode) => {
  localStorage.setItem('sc2-library-view', mode)
})

const races: Race[] = ['T', 'P', 'Z']
const filterId = ref('')
const filterRace = ref<Race | null>(props.perspectiveRace)
const filterMatchup = ref<string | null>(localStorage.getItem('sc2-filter-matchup') || null)
const itemFilterTarget = ref<ItemFilterTarget>('self')
const selectedItems = ref<string[]>([])
const filtersOpen = ref(false)
const pickerRef = ref<HTMLElement | null>(null)
const fileInputRef = ref<HTMLInputElement | null>(null)
const dropActive = ref(false)

type SortKey = 'file_name' | 'matchup' | 'map_name' | 'duration_sec' | 'played_at'
const sortKey = ref<SortKey>('played_at')
const sortDir = ref<'asc' | 'desc'>('desc')

watch(
  () => props.perspectiveRace,
  (next) => {
    filterRace.value = next
  },
)

watch(filterMatchup, (val) => {
  if (val) localStorage.setItem('sc2-filter-matchup', val)
  else localStorage.removeItem('sc2-filter-matchup')
})

const matchupOptions = computed(() => matchupsForRace(filterRace.value))

// Keep matchup compatible when switching perspective race.
function setFilterRace(next: Race | null) {
  filterRace.value = next
  emit('update:perspectiveRace', next)
  if (filterMatchup.value) {
    filterMatchup.value = flipMatchupForRace(filterMatchup.value, next)
  }
}

const itemPickerRace = computed<Race | null>(() => {
  if (!filterRace.value) return null
  if (itemFilterTarget.value === 'self') return filterRace.value
  if (itemFilterTarget.value === 'opponent') {
    return opponentRaceFor(filterRace.value, filterMatchup.value)
  }
  return null
})

watch(itemPickerRace, (race) => {
  if (!race) return
  selectedItems.value = selectedItems.value.filter((key) => catalog[key]?.race === race)
})

const filterColumns = computed(() => {
  const targetRace = itemPickerRace.value
  const items = Object.values(catalog).filter(
    (item) =>
      (item.kind === 'unit' || item.kind === 'upgrade' || item.kind === 'building') &&
      (!targetRace || item.race === targetRace),
  )
  const sort = (left: CatalogItem, right: CatalogItem) =>
    displayName(left).localeCompare(displayName(right), 'zh')
  return [
    { key: 'unit', title: '兵种', items: items.filter((item) => item.kind === 'unit').sort(sort) },
    {
      key: 'tech',
      title: '科技',
      items: items.filter((item) => item.kind === 'upgrade').sort(sort),
    },
    {
      key: 'building',
      title: '建筑',
      items: items.filter((item) => item.kind === 'building').sort(sort),
    },
  ]
})

const selectedCatalogItems = computed(() =>
  selectedItems.value
    .map((key) => catalog[key])
    .filter((item): item is CatalogItem => Boolean(item)),
)

const hasFilters = computed(
  () =>
    Boolean(
      filterId.value.trim() ||
        filterRace.value ||
        filterMatchup.value ||
        selectedItems.value.length,
    ),
)

function toggleFilterItem(key: string) {
  const index = selectedItems.value.indexOf(key)
  if (index === -1) selectedItems.value = [...selectedItems.value, key]
  else selectedItems.value = selectedItems.value.filter((item) => item !== key)
}

function clearFilters() {
  filterId.value = ''
  filterRace.value = null
  filterMatchup.value = null
  itemFilterTarget.value = 'self'
  selectedItems.value = []
  emit('update:perspectiveRace', null)
}

function handleOutsideClick(event: MouseEvent) {
  if (!filtersOpen.value) return
  if (pickerRef.value?.contains(event.target as Node)) return
  filtersOpen.value = false
}

function handleKeydown(event: KeyboardEvent) {
  if (event.key === 'Escape') filtersOpen.value = false
}

onMounted(() => {
  document.addEventListener('click', handleOutsideClick)
  document.addEventListener('keydown', handleKeydown)
})

onBeforeUnmount(() => {
  document.removeEventListener('click', handleOutsideClick)
  document.removeEventListener('keydown', handleKeydown)
})

function openBrowserFilePicker() {
  fileInputRef.value?.click()
}
defineExpose({ openBrowserFilePicker })

function onDropzoneDragOver(event: DragEvent) {
  if (event.dataTransfer?.types.includes('Files')) {
    dropActive.value = true
  }
}

function onDropzoneDragLeave() {
  dropActive.value = false
}

function onDropzoneDrop(event: DragEvent) {
  dropActive.value = false
  if (isDesktop) return // Tauri native drag-drop listener handles OS file paths
  const files = Array.from(event.dataTransfer?.files || []).filter((file) =>
    file.name.toLowerCase().endsWith('.sc2replay'),
  )
  if (files.length) emit('drop-browser-files', files)
}

function onFileInputChange(event: Event) {
  const input = event.target as HTMLInputElement
  const files = Array.from(input.files || []).filter((file) =>
    file.name.toLowerCase().endsWith('.sc2replay'),
  )
  if (files.length) emit('drop-browser-files', files)
  input.value = ''
}

function onDragReplayStart(event: DragEvent, replay: FolderReplay) {
  if (replay.game_id) {
    event.dataTransfer?.setData('application/x-sc2-game-id', String(replay.game_id))
  }
  if (replay.file_path) {
    event.dataTransfer?.setData('application/x-sc2-file-path', replay.file_path)
  }
  if (event.dataTransfer) event.dataTransfer.effectAllowed = 'move'
  emit('drag-replay-start', replay)
}

function playerHasItem(player: FolderReplayPlayer, key: string): boolean {
  const item = catalog[key]
  if (!item) return false
  if (item.kind === 'unit') {
    return player.units.some((unit) => resolveItem(unit.unit)?.key === key)
  }
  if (item.kind === 'upgrade') {
    return (['early', 'mid', 'late'] as const).some((phase) =>
      player.tech[phase].some((tech) => resolveItem(tech.tech)?.key === key),
    )
  }
  return (player.buildings || []).some((building) => resolveItem(building.building)?.key === key)
}

const filteredReplays = computed(() => {
  const query = filterId.value.trim().toLowerCase()
  const race = filterRace.value
  const matchup = filterMatchup.value
  const itemKeys = selectedItems.value
  const target = itemFilterTarget.value

  if (!query && !race && !matchup && itemKeys.length === 0) return props.replays

  return props.replays.filter((replay) => {
    const players = replay.player_details
    if (!matchesPerspectiveAndMatchup(players, race, matchup)) return false

    if (query) {
      const textHit =
        String(replay.game_id).includes(query) ||
        replay.file_name.toLowerCase().includes(query) ||
        (replay.map_name || '').toLowerCase().includes(query) ||
        players.some((player) => player.name.toLowerCase().includes(query))
      if (!textHit) return false
    }

    if (itemKeys.length > 0) {
      const candidatePlayers =
        !race || target === 'either'
          ? players
          : target === 'self'
            ? players.filter((player) => raceFromName(player.race) === race)
            : players.filter((player) => raceFromName(player.race) !== race)
      const hasAny = candidatePlayers.some((player) =>
        itemKeys.some((key) => playerHasItem(player, key)),
      )
      if (!hasAny) return false
    }

    return true
  })
})

function toggleSort(key: SortKey) {
  if (sortKey.value === key) {
    sortDir.value = sortDir.value === 'asc' ? 'desc' : 'asc'
  } else {
    sortKey.value = key
    sortDir.value = key === 'played_at' || key === 'duration_sec' ? 'desc' : 'asc'
  }
}

function sortIndicator(key: SortKey): string {
  if (sortKey.value !== key) return ''
  return sortDir.value === 'asc' ? '▲' : '▼'
}

const sortedReplays = computed(() => {
  const list = [...filteredReplays.value]
  if (viewMode.value !== 'files') return list
  const dir = sortDir.value === 'asc' ? 1 : -1
  list.sort((a, b) => {
    if (sortKey.value === 'file_name') {
      return a.file_name.localeCompare(b.file_name, 'zh') * dir
    }
    if (sortKey.value === 'map_name') {
      return (a.map_name || '').localeCompare(b.map_name || '', 'zh') * dir
    }
    if (sortKey.value === 'matchup') {
      return replayMatchup(a).localeCompare(replayMatchup(b)) * dir
    }
    if (sortKey.value === 'duration_sec') {
      return ((a.duration_sec || 0) - (b.duration_sec || 0)) * dir
    }
    const ta = a.played_at ? new Date(a.played_at).getTime() : 0
    const tb = b.played_at ? new Date(b.played_at).getTime() : 0
    return (ta - tb) * dir
  })
  return list
})

function orderedPlayers(replay: FolderReplay): FolderReplayPlayer[] {
  const list = replay.player_details.slice(0, 2)
  if (filterRace.value && list.length === 2) {
    const r0 = raceFromName(list[0].race)
    const r1 = raceFromName(list[1].race)
    if (r0 !== filterRace.value && r1 === filterRace.value) {
      return [list[1], list[0]]
    }
  }
  return list
}

function replayMatchup(replay: FolderReplay): string {
  return gameMatchup(replay.player_details, filterRace.value)
}

function matchupBadgeClass(replay: FolderReplay): string {
  const mu = replayMatchup(replay)
  if (mu.startsWith('T')) return 'mu-t'
  if (mu.startsWith('P')) return 'mu-p'
  if (mu.startsWith('Z')) return 'mu-z'
  return ''
}

const phases = [
  { key: 'early' as const, short: '前' },
  { key: 'mid' as const, short: '中' },
  { key: 'late' as const, short: '后' },
]

function raceLetter(race: string | null): string {
  return raceFromName(race) || '?'
}

function raceClass(race: string | null): string {
  return (raceFromName(race) || '').toLowerCase()
}

function unitPreview(player: FolderReplayPlayer) {
  const grouped = new Map<string, { key: string; count: number; name: string; icon: string }>()
  for (const unit of player.units) {
    const item = resolveItem(unit.unit)
    if (!item || item.kind !== 'unit') continue
    if (AUTO_SPAWNED_UNITS.has(item.key) || AUTO_SPAWNED_UNITS.has(unit.unit)) continue
    if (!settings.showLibraryWorkers && WORKER_UNITS.has(item.key)) continue
    const current = grouped.get(item.key)
    if (current) {
      current.count += unit.count
      continue
    }
    grouped.set(item.key, {
      key: item.key,
      count: unit.count,
      name: displayName(item, unit.unit),
      icon: iconUrl(item.abbr),
    })
  }
  return [...grouped.values()]
}

function phaseTech(player: FolderReplayPlayer, phase: 'early' | 'mid' | 'late') {
  return player.tech[phase].filter((tech) => resolveItem(tech.tech))
}

function techIcon(tech: string): string {
  const item = resolveItem(tech)
  return item ? itemIconUrl(item) : ''
}

function techName(tech: string): string {
  return displayName(resolveItem(tech), tech)
}
</script>

<style scoped>
.library {
  flex: 1;
  min-height: 0;
  overflow: auto;
  padding: 16px 22px 24px;
  scrollbar-width: thin;
  scrollbar-color: #31527a transparent;
}

.library-head {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 16px;
  margin-bottom: 10px;
}

.eyebrow {
  color: #5f7d9f;
  font-size: 10px;
  letter-spacing: 0.14em;
  text-transform: uppercase;
}

.title-row {
  display: flex;
  align-items: center;
  gap: 12px;
}

.library-head h2 {
  margin: 2px 0 0;
  color: #dcecff;
  font-size: 21px;
  font-weight: 700;
}

.organize-btn,
.analyze-btn {
  margin-top: 4px;
  height: 24px;
  padding: 0 9px;
  border: 1px solid #2c67a8;
  border-radius: 5px;
  background: rgba(29, 87, 148, 0.3);
  color: #a9d2ff;
  font-size: 11px;
  cursor: pointer;
}

.organize-btn {
  border-color: #355880;
  background: rgba(18, 41, 68, 0.6);
  color: #bcd6f2;
}

.organize-btn:hover:not(:disabled),
.analyze-btn:hover:not(:disabled) {
  background: rgba(29, 87, 148, 0.58);
  color: #fff;
}

.organize-btn:disabled,
.analyze-btn:disabled {
  opacity: 0.5;
  cursor: default;
}

.shallow-badge {
  padding: 1px 5px;
  border-radius: 3px;
  background: rgba(255, 192, 120, 0.16);
  color: #ffc078;
  font-size: 9px;
  font-weight: 600;
}

.shallow-hint {
  padding: 8px 0 2px;
  color: #5d7a9d;
  font-size: 11px;
}

.subfolder-toggle {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  margin-top: 4px;
  padding: 2px 8px;
  border: 1px solid #1d3352;
  border-radius: 5px;
  background: rgba(8, 16, 28, 0.72);
  color: #88a8cc;
  font-size: 11px;
  cursor: pointer;
}

.head-right {
  display: flex;
  align-items: center;
  gap: 12px;
  color: #6f89ad;
  font-size: 11px;
}

.view-switch {
  display: flex;
  border: 1px solid #1d3352;
  border-radius: 6px;
  overflow: hidden;
  background: #070d18;
}

.view-switch button {
  height: 26px;
  padding: 0 10px;
  border: 0;
  background: transparent;
  color: #7d98b9;
  font-size: 11px;
  cursor: pointer;
}

.view-switch button + button {
  border-left: 1px solid #1d3352;
}

.view-switch button.active {
  background: #173a61;
  color: #eaf4ff;
  font-weight: 600;
}

.dropzone {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  margin-bottom: 10px;
  padding: 8px 14px;
  border: 1px dashed #284b74;
  border-radius: 8px;
  background: rgba(11, 24, 42, 0.55);
  color: #7fa2c9;
  font-size: 11px;
  cursor: pointer;
  transition: border-color 140ms ease, background 140ms ease, color 140ms ease;
}

.dropzone:hover,
.dropzone.active {
  border-color: #58a6ff;
  background: rgba(31, 79, 134, 0.25);
  color: #dcecff;
}

.dropzone-icon {
  display: grid;
  place-items: center;
  width: 18px;
  height: 18px;
  border-radius: 4px;
  background: rgba(88, 166, 255, 0.16);
  color: #7ec0ff;
  font-size: 13px;
  font-weight: 700;
}

.dropzone-text b {
  color: #b7d9ff;
}

.library-filters {
  display: flex;
  flex-direction: column;
  gap: 7px;
  margin-bottom: 12px;
  padding: 9px 11px;
  border: 1px solid #162a45;
  border-radius: 8px;
  background: rgba(8, 16, 28, 0.72);
}

.filter-row-primary,
.filter-row-secondary {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.filter-group {
  display: flex;
  align-items: center;
  gap: 5px;
}

.filter-label {
  color: #5d7b9e;
  font-size: 10px;
  font-weight: 600;
}

.filter-races,
.filter-matchups,
.filter-target {
  display: flex;
  border: 1px solid #1d3352;
  border-radius: 6px;
  overflow: hidden;
  background: #070d18;
}

.filter-races button,
.filter-matchups button,
.filter-target button {
  height: 26px;
  padding: 0 8px;
  border: 0;
  background: transparent;
  color: #6f89ad;
  font-size: 11px;
  font-weight: 600;
  cursor: pointer;
}

.filter-races button + button,
.filter-matchups button + button,
.filter-target button + button {
  border-left: 1px solid #1d3352;
}

.filter-races button.active,
.filter-matchups button.active,
.filter-target button.active {
  background: #173a61;
  color: #eaf4ff;
}

.filter-races button.p.active {
  background: rgba(105, 219, 124, 0.2);
  color: #69db7c;
}

.filter-races button.t.active {
  background: rgba(116, 192, 252, 0.2);
  color: #74c0fc;
}

.filter-races button.z.active {
  background: rgba(177, 151, 252, 0.2);
  color: #b197fc;
}

.filter-id {
  flex: 1;
  min-width: 190px;
  max-width: 280px;
  margin-left: auto;
  height: 26px;
  padding: 0 9px;
  border: 1px solid #1d3352;
  border-radius: 6px;
  background: #070d18;
  color: #b8d0ea;
  font-size: 11px;
  outline: none;
}

.filter-id::placeholder {
  color: #4f6b8c;
}

.filter-id:focus {
  border-color: #2f6caf;
}

.filter-picker {
  position: relative;
}

.filter-picker-button {
  display: flex;
  align-items: center;
  gap: 6px;
  height: 26px;
  padding: 0 9px;
  border: 1px solid #1d3352;
  border-radius: 6px;
  background: #070d18;
  color: #8fb0d4;
  font-size: 11px;
  cursor: pointer;
}

.filter-picker-button:hover,
.filter-picker-button.active {
  border-color: #3d7fc4;
  color: #d8ebff;
}

.filter-count-badge {
  display: grid;
  min-width: 16px;
  height: 16px;
  padding: 0 4px;
  place-items: center;
  border-radius: 999px;
  background: #245a94;
  color: #eaf4ff;
  font-size: 9px;
  font-weight: 700;
}

.filter-caret {
  color: #5f7d9f;
  font-size: 9px;
}

.filter-panel {
  position: absolute;
  top: calc(100% + 6px);
  left: 0;
  z-index: 30;
  width: min(760px, calc(100vw - 380px));
  min-width: 540px;
  border: 1px solid #24466f;
  border-radius: 10px;
  background: #08111f;
  box-shadow: 0 18px 46px rgba(0, 0, 0, 0.6);
}

.filter-columns {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 14px;
  max-height: 330px;
  padding: 12px;
  overflow: auto;
  scrollbar-width: thin;
  scrollbar-color: #31527a transparent;
}

.filter-column {
  min-width: 0;
}

.filter-column-title {
  margin-bottom: 6px;
  color: #7ca5cf;
  font-size: 10px;
  font-weight: 700;
  letter-spacing: 0.12em;
}

.filter-option-grid {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
}

.filter-option {
  position: relative;
  width: 30px;
  height: 30px;
  padding: 0;
  border: 1px solid #1d3352;
  border-radius: 5px;
  background: #0b1424;
  cursor: pointer;
  opacity: 0.62;
  transition: opacity 120ms ease, border-color 120ms ease, box-shadow 120ms ease;
}

.filter-option:hover {
  opacity: 1;
  border-color: #2f6caf;
}

.filter-option.selected {
  opacity: 1;
  border-color: #58a6ff;
  box-shadow: 0 0 8px rgba(88, 166, 255, 0.5);
}

.filter-option img {
  display: block;
  width: 100%;
  height: 100%;
  object-fit: contain;
  border-radius: 4px;
}

.filter-panel-footer {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 8px;
  padding: 8px 12px;
  border-top: 1px solid #162a45;
}

.filter-hint {
  margin-right: auto;
  color: #4f6b8c;
  font-size: 10px;
}

.filter-panel-clear,
.filter-panel-done {
  height: 26px;
  padding: 0 9px;
  border: 1px solid #1d3352;
  border-radius: 5px;
  background: transparent;
  color: #8fb0d4;
  font-size: 10px;
  cursor: pointer;
}

.filter-panel-done {
  border-color: #3d7fc4;
  background: #173a61;
  color: #eaf4ff;
}

.filter-selected {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px;
}

.filter-selected-chip {
  position: relative;
  width: 26px;
  height: 26px;
  padding: 0;
  border: 1px solid #3d7fc4;
  border-radius: 5px;
  background: #0b1424;
  cursor: pointer;
}

.filter-selected-chip img {
  display: block;
  width: 100%;
  height: 100%;
  object-fit: contain;
  border-radius: 4px;
}

.selected-remove {
  position: absolute;
  top: -5px;
  right: -5px;
  display: grid;
  width: 12px;
  height: 12px;
  place-items: center;
  border-radius: 50%;
  background: #243c5e;
  color: #dbe9fb;
  font-size: 9px;
  line-height: 1;
}

.filter-clear {
  margin-left: auto;
  height: 26px;
  padding: 0 9px;
  border: 1px solid #1d3352;
  border-radius: 6px;
  background: transparent;
  color: #7f9ab9;
  font-size: 10px;
  cursor: pointer;
}

.filter-clear:hover {
  border-color: #3d7fc4;
  color: #e8f4ff;
}

.phase-legend {
  display: flex;
  align-items: center;
  gap: 4px;
}

.phase-dot {
  width: 7px;
  height: 7px;
  border-radius: 2px;
  margin-left: 5px;
}

.phase-dot.early {
  background: #69db7c;
}

.phase-dot.mid {
  background: #d29922;
}

.phase-dot.late {
  background: #b197fc;
}

.replay-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.replay-card {
  display: grid;
  grid-template-columns: 205px minmax(0, 1fr) minmax(0, 1fr);
  gap: 14px;
  width: 100%;
  padding: 10px 12px;
  border: 1px solid #16263d;
  border-radius: 9px;
  background: rgba(8, 15, 28, 0.75);
  color: inherit;
  text-align: left;
  cursor: pointer;
  transition: border-color 140ms ease, background 140ms ease;
}

.replay-card:hover {
  border-color: #2f6caf;
  background: rgba(14, 29, 48, 0.9);
}

.replay-map {
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 3px;
  padding-right: 10px;
  border-right: 1px solid #142238;
}

.map-top-row {
  display: flex;
  align-items: center;
  gap: 6px;
}

.matchup-badge {
  display: inline-block;
  padding: 1px 6px;
  border-radius: 4px;
  background: #1a2d47;
  color: #a7c4e6;
  font-size: 10px;
  font-weight: 700;
  letter-spacing: 0.04em;
}

.matchup-badge.mu-t {
  background: rgba(116, 192, 252, 0.18);
  color: #74c0fc;
}

.matchup-badge.mu-p {
  background: rgba(105, 219, 124, 0.18);
  color: #69db7c;
}

.matchup-badge.mu-z {
  background: rgba(177, 151, 252, 0.18);
  color: #b197fc;
}

.map-duration {
  color: #6f89ad;
  font-size: 10px;
}

.card-actions {
  display: flex;
  gap: 2px;
  margin-left: auto;
  opacity: 0;
  transition: opacity 120ms ease;
}

.replay-card:hover .card-actions {
  opacity: 1;
}

.card-action-btn {
  width: 20px;
  height: 20px;
  padding: 0;
  border: 1px solid transparent;
  border-radius: 4px;
  background: transparent;
  color: #7fa2c9;
  font-size: 11px;
  line-height: 1;
  cursor: pointer;
}

.card-action-btn:hover {
  border-color: #2f6caf;
  background: #10243d;
  color: #fff;
}

.card-action-btn.danger:hover {
  border-color: #b84242;
  background: rgba(184, 66, 66, 0.25);
  color: #ff9c9c;
}

.map-name {
  color: #dcecff;
  font-size: 14px;
  font-weight: 600;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.map-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  color: #6f89ad;
  font-size: 10px;
}

.folder-tag {
  padding: 0 5px;
  border-radius: 3px;
  background: #12243b;
  color: #82b4ea;
}

.winner {
  color: #d9b45b;
}

.map-file {
  color: #4b688a;
  font-size: 9px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.player-summary {
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 5px;
}

.player-summary.perspective .player-name {
  color: #fff;
}

.player-head {
  display: flex;
  align-items: center;
  gap: 6px;
}

.race-badge {
  width: 18px;
  height: 18px;
  display: grid;
  place-items: center;
  border-radius: 4px;
  background: #1a2b44;
  color: #9fb8d8;
  font-size: 10px;
  font-weight: 700;
}

.race-badge.p,
.mini-race.p {
  background: rgba(105, 219, 124, 0.22);
  color: #69db7c;
}

.race-badge.t,
.mini-race.t {
  background: rgba(116, 192, 252, 0.22);
  color: #74c0fc;
}

.race-badge.z,
.mini-race.z {
  background: rgba(177, 151, 252, 0.22);
  color: #b197fc;
}

.player-name {
  color: #dcecff;
  font-size: 13px;
  font-weight: 600;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.player-result {
  margin-left: auto;
  color: #5f7d9f;
  font-size: 10px;
}

.player-result.win {
  color: #d9b45b;
}

.summary-line {
  display: flex;
  align-items: flex-start;
  gap: 7px;
  min-width: 0;
}

.summary-label {
  flex: none;
  width: 26px;
  padding-top: 3px;
  color: #4f6b8c;
  font-size: 10px;
}

.chip-row,
.tech-icons {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 4px;
  min-width: 0;
}

.unit-chip,
.tech-chip {
  position: relative;
  display: inline-flex;
  align-items: center;
  border: 1px solid #1d3352;
  border-radius: 5px;
  background: #0b1424;
}

.unit-chip {
  width: 36px;
  height: 36px;
  padding: 0;
  border-color: #2c5480;
}

.unit-chip img {
  width: 100%;
  height: 100%;
  object-fit: contain;
  border-radius: 4px;
}

.chip-count {
  position: absolute;
  right: 2px;
  bottom: 2px;
  color: #fff;
  font-size: 11px;
  font-weight: 700;
  line-height: 1;
  text-shadow:
    0 0 2px #000,
    0 0 4px #000,
    0 1px 2px #000;
}

.tech-groups {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
  min-width: 0;
}

.tech-phase {
  display: flex;
  align-items: flex-start;
  gap: 4px;
}

.phase-label {
  padding-top: 3px;
  font-size: 9px;
  font-weight: 700;
}

.phase-label.early {
  color: #69db7c;
}

.phase-label.mid {
  color: #d29922;
}

.phase-label.late {
  color: #b197fc;
}

.tech-chip {
  padding: 1px;
}

.tech-chip img {
  width: 24px;
  height: 24px;
  object-fit: contain;
  border-radius: 3px;
}

.none {
  color: #3d5575;
  font-size: 10px;
  padding-top: 3px;
}

/* File Browser Table View */
.file-browser {
  border: 1px solid #16263d;
  border-radius: 9px;
  background: rgba(7, 13, 24, 0.85);
  overflow: auto;
}

.file-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 12px;
}

.file-table thead th {
  position: sticky;
  top: 0;
  padding: 8px 10px;
  border-bottom: 1px solid #1b314e;
  background: #0b1526;
  color: #7895b8;
  font-size: 10px;
  font-weight: 600;
  text-align: left;
  letter-spacing: 0.06em;
  white-space: nowrap;
  user-select: none;
}

.file-table thead th.sortable {
  cursor: pointer;
}

.file-table thead th.sortable:hover {
  color: #dcecff;
}

.sort-arrow {
  margin-left: 3px;
  font-size: 8px;
  color: #58a6ff;
}

.file-row {
  border-bottom: 1px solid #101e33;
  cursor: pointer;
  transition: background 110ms ease;
}

.file-row:hover {
  background: rgba(24, 52, 86, 0.45);
}

.file-row td {
  padding: 7px 10px;
  color: #bdd4ed;
  white-space: nowrap;
}

.cell-file {
  max-width: 300px;
  overflow: hidden;
  text-overflow: ellipsis;
}

.file-icon {
  margin-right: 6px;
  color: #5889be;
  font-size: 10px;
}

.file-text {
  color: #dcecff;
  font-weight: 500;
}

.col-map {
  max-width: 150px;
  overflow: hidden;
  text-overflow: ellipsis;
}

.col-players {
  max-width: 240px;
  overflow: hidden;
  text-overflow: ellipsis;
}

.table-player {
  display: inline-flex;
  align-items: center;
  gap: 4px;
}

.table-vs {
  margin: 0 5px;
  color: #4f6b8c;
  font-size: 10px;
}

.mini-race {
  display: inline-grid;
  place-items: center;
  width: 15px;
  height: 15px;
  border-radius: 3px;
  font-size: 9px;
  font-weight: 700;
}

.table-winner {
  color: #e6c675;
  font-weight: 600;
}

.col-folder {
  color: #7ab4f0;
  font-size: 11px;
}

.col-dur,
.col-size,
.col-date {
  color: #7a96b8;
  font-size: 11px;
  font-variant-numeric: tabular-nums;
}

.col-actions {
  text-align: right;
}

.row-btn {
  height: 22px;
  padding: 0 6px;
  margin-left: 3px;
  border: 1px solid #1f395b;
  border-radius: 4px;
  background: #0b1627;
  color: #9bb8d9;
  font-size: 10px;
  cursor: pointer;
}

.row-btn:hover {
  border-color: #3d7fc4;
  background: #173a61;
  color: #fff;
}

.row-btn.danger:hover {
  border-color: #b84242;
  background: rgba(184, 66, 66, 0.3);
  color: #ff9c9c;
}

.file-browser-hint {
  padding: 7px 12px;
  color: #4f6b8c;
  font-size: 10px;
}

.library-empty {
  padding: 40px;
  text-align: center;
  color: #5f7d9f;
  font-size: 13px;
  border: 1px dashed #1d3352;
  border-radius: 10px;
}

@media (max-width: 1100px) {
  .replay-card {
    grid-template-columns: 165px minmax(0, 1fr) minmax(0, 1fr);
    gap: 9px;
  }
}
</style>
