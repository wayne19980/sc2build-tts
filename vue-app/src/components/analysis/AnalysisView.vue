<template>
  <div class="analysis-root">
    <aside class="sidebar" :class="{ collapsed: sidebarCollapsed }">
      <div class="sidebar-inner">
        <div class="sidebar-bar" title="点击收起侧栏" @click="sidebarCollapsed = true">
          <span class="sidebar-bar-title">录像库</span>
          <button
            class="icon-button collapse-button"
            title="收起侧栏"
            @click.stop="sidebarCollapsed = true"
          >
            «
          </button>
        </div>
        <section class="sidebar-section account-section">
          <div class="section-heading">
            <span>游戏账号</span>
            <div class="heading-actions">
              <button
                class="icon-button"
                title="选择 StarCraft II 根目录"
                @click="pickSc2Root"
              >
                ⋯
              </button>
              <button
                class="icon-button"
                title="刷新账号列表"
                @click="discoverAccounts(true)"
              >
                ↻
              </button>
            </div>
          </div>

          <div v-if="sc2Accounts.length" ref="accountPickerRef" class="account-picker">
            <button
              type="button"
              class="account-trigger"
              :class="{ open: accountPickerOpen }"
              @click="accountPickerOpen = !accountPickerOpen"
            >
              <span
                class="acc-region-badge"
                :class="`reg-${(activeAccount?.region_code || '').toLowerCase()}`"
              >
                {{ activeAccount?.region_label || '账号' }}
              </span>
              <span class="acc-trigger-info">
                <strong class="acc-trigger-name">{{ activeAccountDisplayName }}</strong>
                <span class="acc-trigger-id">{{ activeAccount?.account_id || '' }}</span>
              </span>
              <span
                v-if="activeAccountRootCount > 0"
                class="acc-pending-pill"
                title="根目录待整理录像数"
              >
                {{ activeAccountRootCount }}
              </span>
              <span class="acc-caret">▾</span>
            </button>

            <div v-if="accountPickerOpen" class="account-menu" @click.stop>
              <div
                v-for="acc in activeMenuAccounts"
                :key="acc.path"
                class="account-option"
                :class="{ active: isSamePathKey(acc.path, activeAccountPath) }"
                @click="selectAccount(acc.path)"
              >
                <span
                  class="acc-region-badge"
                  :class="`reg-${(acc.region_code || '').toLowerCase()}`"
                >
                  {{ acc.region_label }}
                </span>
                <div class="acc-option-main">
                  <template v-if="editingAliasPath === acc.path">
                    <input
                      v-model="editingAliasText"
                      class="acc-alias-input"
                      placeholder="输入备注名"
                      @click.stop
                      @keyup.enter="saveAccountAlias(acc.path)"
                      @keyup.esc="editingAliasPath = null"
                    />
                  </template>
                  <template v-else>
                    <div class="acc-option-name">{{ accountDisplayName(acc) }}</div>
                    <div class="acc-option-sub">
                      <span>{{ acc.account_id }}</span>
                      <span v-if="acc.subfolder_count">· {{ acc.subfolder_count }}目录</span>
                    </div>
                  </template>
                </div>
                <span
                  v-if="acc.root_replay_count > 0"
                  class="acc-pending-pill"
                  title="待整理"
                >
                  {{ acc.root_replay_count }}
                </span>
                <button
                  type="button"
                  class="acc-alias-btn"
                  title="设置备注别名"
                  @click.stop="startEditAlias(acc)"
                >
                  {{ editingAliasPath === acc.path ? '✓' : '✎' }}
                </button>
              </div>

              <button
                v-if="emptyAccountCount > 0"
                type="button"
                class="account-empty-toggle"
                @click="showEmptyAccounts = !showEmptyAccounts"
              >
                {{
                  showEmptyAccounts
                    ? `隐藏空账号 (${emptyAccountCount})`
                    : `显示空账号 (${emptyAccountCount})`
                }}
              </button>
            </div>
          </div>

          <div v-else class="empty-hint">
            {{
              loadingAccounts
                ? '正在扫描账号…'
                : '未发现账号，点击右上角 ⋯ 选择 StarCraft II 目录'
            }}
          </div>

          <div class="scan-status-strip" :class="scanStatusKind">
            <span class="scan-dot" />
            <span class="scan-text">{{ scanStatusText }}</span>
          </div>
          <div v-if="staleBackendWarning" class="stale-warning">
            检测到旧版后端进程，请重启 <code>pnpm dev</code> / 桌面端以加载最新接口。
          </div>
        </section>

        <section class="sidebar-section folders-section">
          <div class="section-heading">
            <span>目录树</span>
            <div class="heading-actions">
              <button
                class="icon-button"
                title="新建目录"
                @click="openCreateDiskFolder(activeDiskPath || activeAccountPath)"
              >
                +
              </button>
              <button
                class="icon-button"
                title="刷新目录树"
                @click="refreshActiveTree"
              >
                ↻
              </button>
            </div>
          </div>
          <div class="folder-list">
            <div
              v-for="node in visibleDiskNodes"
              :key="node.path"
              class="folder-row"
              :class="{
                active: isSamePathKey(node.path, activeDiskPath),
                'drop-target': isSamePathKey(node.path, dragOverDiskPath),
              }"
              :style="{ paddingLeft: `${8 + node.depth * 13}px` }"
              :title="node.path"
              @click="selectDiskNode(node)"
              @dragover.prevent="onDiskDragOver($event, node)"
              @dragleave="onDiskDragLeave(node)"
              @drop.prevent="onDiskDrop($event, node)"
            >
              <button
                v-if="node.has_children"
                class="folder-caret"
                :title="expandedDiskPaths.has(node.path) ? '折叠' : '展开'"
                @click.stop="toggleDiskExpand(node.path)"
              >
                {{ expandedDiskPaths.has(node.path) ? '▾' : '▸' }}
              </button>
              <span v-else class="folder-caret-spacer" />
              <span class="folder-glyph" :class="{ root: node.is_root }">
                {{ node.is_root ? '★' : node.has_children ? '▤' : '▪' }}
              </span>
              <span class="folder-name">{{ node.name }}</span>
              <span
                class="folder-count"
                :class="{
                  pending: node.is_root && node.direct_count > 0,
                  analyzed: !node.is_root && node.analyzed_count > 0 && node.analyzed_count >= node.direct_count,
                }"
                :title="
                  node.analyzed_count > 0
                    ? `已深度分析 ${node.analyzed_count} / 共 ${node.direct_count}`
                    : `${node.direct_count} 个录像`
                "
              >
                <template v-if="node.is_root">
                  {{ node.direct_count }}
                </template>
                <template v-else-if="node.analyzed_count > 0">
                  {{ node.analyzed_count }}/{{ node.direct_count }}
                </template>
                <template v-else-if="node.has_children && node.subtree_count !== node.direct_count">
                  {{ node.direct_count }}/{{ node.subtree_count }}
                </template>
                <template v-else>{{ node.direct_count }}</template>
              </span>
              <div class="folder-actions" @click.stop>
                <button
                  class="folder-action"
                  title="新建子目录"
                  @click="openCreateDiskFolder(node.path)"
                >
                  +
                </button>
                <button
                  v-if="!node.is_root"
                  class="folder-action"
                  title="重命名 / 移动"
                  @click="openEditDiskNode(node)"
                >
                  ✎
                </button>
                <button
                  v-if="!node.is_root"
                  class="folder-action danger"
                  title="删除目录"
                  @click="openDeleteDiskNode(node)"
                >
                  ×
                </button>
              </div>
            </div>
            <div v-if="!visibleDiskNodes.length" class="empty-hint">
              {{ loadingTree ? '正在读取目录树…' : '选择上方账号后将自动扫描目录' }}
            </div>
          </div>
        </section>

        <section class="sidebar-section import-section">
          <div class="section-heading"><span>当前账号操作</span></div>
          <div class="import-buttons">
            <button
              class="primary-button"
              :disabled="!activeAccountPath || scanningInbox"
              @click="scanCurrentAccountInbox"
            >
              {{
                scanningInbox
                  ? '扫描中…'
                  : activeAccountRootCount > 0
                    ? `整理待整理录像 (${activeAccountRootCount})`
                    : '整理本账号根目录'
              }}
            </button>
            <button
              class="ghost-button file-button"
              :disabled="!activeDiskPath || importing"
              @click="analyzeActiveFolder"
            >
              {{ importing ? '分析中…' : '深度分析当前目录' }}
            </button>
            <button
              v-if="isDesktop"
              class="ghost-button file-button"
              :disabled="importing"
              @click="chooseReplay"
            >
              选择录像文件
            </button>
          </div>
          <div v-if="importJob" class="import-status">
            <div class="import-line">
              <span>{{ importJob.phase }}</span>
              <span>{{ importJob.processed }}/{{ importJob.total }}</span>
            </div>
            <div class="progress-track">
              <div class="progress-fill" :style="{ width: `${importJob.progress}%` }" />
            </div>
            <div class="import-meta">
              +{{ importJob.imported }} · ={{ importJob.skipped }} · !{{ importJob.errors.length }}
            </div>
          </div>
          <div v-if="error" class="error-text">{{ error }}</div>
        </section>
      </div>
    </aside>

    <button
      v-if="sidebarCollapsed"
      class="sidebar-expand"
      title="展开侧栏"
      @click="sidebarCollapsed = false"
    >
      »
    </button>

    <main class="main-panel">
      <div v-if="backendStarting" class="backend-status">
        <span class="status-dot" />
        {{ english ? 'Starting local database (first launch may take a minute)…' : '正在启动本地数据库（首次启动可能需要一分钟）…' }}
      </div>
      <template v-if="activeGame">
        <header class="game-header">
          <button class="back-button" @click="backToLibrary">← 对局列表</button>
          <div class="header-folder" :title="activeGame.game.folder_name">
            {{ activeGame.game.folder_name }}
          </div>
          <h1 class="header-map" :title="activeGame.game.map_name || 'Unknown Map'">
            {{ activeGame.game.map_name || 'Unknown Map' }}
          </h1>

          <div class="player-tabs">
            <template v-for="(player, index) in activeGame.players" :key="player.id">
              <span v-if="index > 0" class="versus">vs</span>
              <button
                class="player-tab"
                :class="{ active: player.id === activePlayerId, winner: player.is_winner }"
                @click="selectPlayer(player.id)"
              >
                <span class="race-icon" :class="raceClass(player.race)">
                  {{ raceLetter(player.race) }}
                </span>
                <span class="player-tab-name">{{ player.name }}</span>
                <template v-if="!splitView">
                  <span v-if="player.is_winner" class="crown">★</span>
                  <SupplyBreakdown :supply="playerSupplyInfo.get(player.id)" />
                </template>
              </button>
            </template>
          </div>

          <button
            v-if="activeGame.players.length >= 2"
            class="split-switch"
            :class="{ active: splitView }"
            :title="splitView ? '关闭分屏' : '开启分屏'"
            @click="splitView = !splitView"
          >
            <span class="split-switch-track"><span class="split-switch-knob" /></span>
            <span class="split-switch-label">分屏</span>
          </button>

          <div class="header-metrics">
            <div class="segmented">
              <button
                :class="{ active: countMode === 'cumulative' }"
                @click="countMode = 'cumulative'"
              >
                累计
              </button>
              <button :class="{ active: countMode === 'alive' }" @click="countMode = 'alive'">
                存活
              </button>
            </div>
          </div>
        </header>

        <div v-if="!splitView || isDesktop" class="tree-toolbar">
          <div class="toolbar-actions">
            <div class="segmented" v-if="!splitView">
              <button
                :class="{ active: singleViewMode === 'canvas' }"
                @click="singleViewMode = 'canvas'"
              >
                全景
              </button>
              <button
                :class="{ active: singleViewMode === 'flow' }"
                @click="singleViewMode = 'flow'"
              >
                自适应
              </button>
            </div>
          </div>
        </div>

        <div class="tree-stage" :class="{ split: splitView }">
          <template v-if="splitView && (activeGame?.players.length ?? 0) >= 2">
            <PlayerTreePanel
              v-for="player in activeGame?.players.slice(0, 2)"
              :key="player.id"
              :production="productionTasksFor(player.id)"
              :player="player"
              :time="time"
              :count-mode="countMode"
              :buildings="buildings"
              :units="units"
              :tech="tech"
              :orders="orders"
              :speed="speed"
              :supply="playerSupplyInfo.get(player.id)"
            />
          </template>
          <ScaledTree
            v-else-if="race"
            :race="race"
            :player-id="activePlayerId || 0"
            :time="time"
            :count-mode="countMode"
            :buildings="playerBuildings"
            :units="playerUnits"
            :tech="playerTech"
            :orders="orders"
            :production="productionTasksFor(activePlayerId || 0)"
            :view-mode="singleViewMode"
          />
        </div>

        <ConstructionStrip :strips="constructionStrips" />

        <UpgradeStrip v-if="race" :rows="upgradeRows" :time="time" />

        <footer class="timeline-bar">
          <button
            class="transport-button"
            :title="playing ? '暂停' : '播放'"
            :aria-label="playing ? '暂停' : '播放'"
            @click="togglePlay"
          >
            <svg v-if="playing" viewBox="0 0 16 16" aria-hidden="true">
              <rect x="4" y="3" width="3" height="10" rx="1" />
              <rect x="9" y="3" width="3" height="10" rx="1" />
            </svg>
            <svg v-else viewBox="0 0 16 16" aria-hidden="true">
              <path d="M5 3.2v9.6L12.5 8z" />
            </svg>
          </button>
          <button class="transport-button" title="重置" aria-label="重置" @click="resetTime">
            <svg viewBox="0 0 16 16" aria-hidden="true">
              <path
                d="M8 3a5 5 0 1 1-4.6 3"
                fill="none"
                stroke="currentColor"
                stroke-width="1.6"
                stroke-linecap="round"
              />
              <path
                d="M3 2v3.6h3.6"
                fill="none"
                stroke="currentColor"
                stroke-width="1.6"
                stroke-linecap="round"
                stroke-linejoin="round"
              />
            </svg>
          </button>
          <input
            v-model.number="time"
            class="timeline-slider"
            type="range"
            min="0"
            :max="duration"
            step="0.1"
            @input="pause"
          />
          <div class="speed-group">
            <button
              v-for="option in [1, 2, 4, 8, 16, 24]"
              :key="option"
              :class="{ active: speed === option }"
              @click="speed = option"
            >
              {{ option }}x
            </button>
          </div>
          <span class="timeline-time">{{ formatClock(time) }} / {{ formatClock(duration) }}</span>
          <div class="playback-controls">
            <button
              v-if="isDesktop"
              class="transport-button"
              :class="{ active: overlayEnabled }"
              title="Overlay 与语音播报 (Ctrl+Shift+O)"
              aria-label="Overlay 与语音播报"
              @click="toggleOverlay"
            >
              <svg viewBox="0 0 16 16" aria-hidden="true">
                <rect x="6" y="2" width="4" height="7" rx="2" />
                <path
                  d="M4 7.5a4 4 0 0 0 8 0M8 11.5V14"
                  fill="none"
                  stroke="currentColor"
                  stroke-width="1.4"
                  stroke-linecap="round"
                />
              </svg>
            </button>
            <div ref="overlaySettingsRef" class="overlay-settings-picker">
              <button
                class="transport-button"
                :class="{ active: overlaySettingsOpen }"
                title="播放设置"
                aria-label="播放设置"
                @click="overlaySettingsOpen = !overlaySettingsOpen"
              >
                <svg viewBox="0 0 16 16" aria-hidden="true">
                  <circle
                    cx="8"
                    cy="8"
                    r="2.3"
                    fill="none"
                    stroke="currentColor"
                    stroke-width="1.4"
                  />
                  <path
                    d="M8 1.8v1.7M8 12.5v1.7M1.8 8h1.7M12.5 8h1.7M3.6 3.6l1.2 1.2M11.2 11.2l1.2 1.2M12.4 3.6l-1.2 1.2M4.8 11.2l-1.2 1.2"
                    fill="none"
                    stroke="currentColor"
                    stroke-width="1.4"
                    stroke-linecap="round"
                  />
                </svg>
              </button>
              <div v-if="overlaySettingsOpen" class="overlay-settings-panel" @click.stop>
                <div class="overlay-setting-row">
                  <span>时钟模式</span>
                  <div class="segmented clock-mode">
                    <button
                      :class="{ active: clockMode === 'replay' }"
                      @click="clockMode = 'replay'"
                    >
                      回放 1:1
                    </button>
                    <button :class="{ active: clockMode === 'live' }" @click="clockMode = 'live'">
                      实战 ×1.02
                    </button>
                  </div>
                </div>
                <template v-if="isDesktop">
                  <label class="overlay-setting-row">
                    <span>语音速度</span>
                    <b>{{ voiceRate.toFixed(1) }}x</b>
                    <input v-model.number="voiceRate" type="range" min="0.8" max="2.5" step="0.1" />
                  </label>
                  <label class="overlay-setting-row">
                    <span>播报农民</span>
                    <input
                      v-model="voiceIncludeWorkers"
                      class="overlay-setting-check"
                      type="checkbox"
                    />
                  </label>
                  <label class="overlay-setting-row">
                    <span>透明度</span>
                    <b>{{ Math.round(overlayOpacity * 100) }}%</b>
                    <input
                      v-model.number="overlayOpacity"
                      type="range"
                      min="0.1"
                      max="1"
                      step="0.01"
                    />
                  </label>
                  <label class="overlay-setting-row">
                    <span>位置</span>
                    <select v-model="overlayAnchor">
                      <option value="top-center">顶部居中</option>
                      <option value="top-left">左上</option>
                      <option value="top-right">右上</option>
                      <option value="bottom-left">左下</option>
                      <option value="bottom-right">右下</option>
                    </select>
                  </label>
                  <label class="overlay-setting-row">
                    <span>显示器</span>
                    <select v-model.number="overlayMonitor">
                      <option :value="-2">主显示器</option>
                      <option :value="-1">跟随主窗口</option>
                      <option v-for="(monitor, index) in monitors" :key="index" :value="index">
                        {{ monitor.name }} · {{ monitor.width }}×{{ monitor.height }}
                      </option>
                    </select>
                  </label>
                </template>
                <div v-if="overlayError" class="overlay-error-text">{{ overlayError }}</div>
              </div>
            </div>
          </div>
        </footer>
      </template>

      <ReplayLibrary
        v-else
        ref="libraryRef"
        :replays="replays"
        :folder-name="activeFolderName"
        :loading="replaysLoading"
        :has-subfolders="activeDiskHasChildren"
        :include-subfolders="includeSubfolders"
        :perspective-race="perspectiveRace"
        :total-count="folderTotalCount"
        :truncated="folderTruncated"
        :analyzing-folder="importing"
        @open="selectGame"
        @update:perspective-race="setPerspectiveRace"
        @toggle-subfolders="setIncludeSubfolders"
        @edit-replay="openEditReplay"
        @delete-replay="openDeleteReplay"
        @reveal-replay="revealReplay"
        @drag-replay-start="draggingReplay = $event"
        @drag-replay-end="onDragReplayEnd"
        @pick-files="chooseReplayFiles"
        @drop-browser-files="onDropBrowserFiles"
        @analyze-folder="analyzeActiveFolder"
      />
    </main>

    <div v-if="osDragging" class="os-drop-overlay">
      <div class="os-drop-card">
        <div class="os-drop-icon">＋</div>
        <div class="os-drop-title">释放 .SC2Replay 或文件夹以导入整理</div>
        <div class="os-drop-sub">支持一次拖入多个录像，导入前可选择目标目录</div>
      </div>
    </div>

    <div v-if="toastMessage" class="toast-banner" :class="toastKind">
      {{ toastMessage }}
    </div>

    <FolderModal
      v-if="folderModalState"
      :mode="folderModalState.mode"
      :folders="folders"
      :tree-options="accountDbFolderOptions"
      :folder="folderModalState.folder"
      :initial-parent-id="folderModalState.parentId"
      :busy="modalBusy"
      :error="modalError"
      @close="closeFolderModal"
      @create="handleCreateFolder"
      @edit="handleEditFolder"
      @delete="handleDeleteFolder"
    />

    <ReplayActionModal
      v-if="replayModalState"
      :mode="replayModalState.mode"
      :replay="replayModalState.replay"
      :tree-options="accountDbFolderOptions"
      :perspective-race="perspectiveRace"
      :busy="modalBusy"
      :error="modalError"
      @close="closeReplayModal"
      @edit="handleEditReplay"
      @delete="handleDeleteReplay"
    />

    <ImportOrganizeModal
      v-if="pendingImportEntries"
      :entries="pendingImportEntries"
      :tree-options="accountDbFolderOptions"
      :default-folder-id="activeFolderId"
      :perspective-race="perspectiveRace"
      :sibling-folders="pendingSiblingFolders"
      :source-title="pendingSourceTitle"
      :scope-root-path="activeAccountPath || undefined"
      @close="closeImportOrganizeModal"
      @done="handleImportOrganizeDone"
      @create-folder="openCreateDiskFolder(activeAccountPath)"
      @open-game="openGameById"
    />

  </div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { api } from '../../api'
import type {
  ConstructionGroupView,
  ConstructionStripView,
  DiskTreeNode,
  EventItem,
  FolderInfo,
  FolderReplay,
  FolderTreeNode,
  GameDetail,
  GameSummary,
  ImportJob,
  ImportMode,
  OverlayAnchor,
  OverlayState,
  PlayerInfo,
  PlayerStat,
  ProductionTaskView,
  Race,
  Sc2AccountFolder,
  SiblingFolder,
  SupplyInfo,
  TechTiming,
  UnitLifecycle,
  UpgradeStripRow,
} from '../../types-analysis'
import { AUTO_SPAWNED_UNITS, formatClock, itemIconUrl, raceFromName, resolveItem } from '../../data/catalog'
import { buildFolderTree, flattenFolderTree } from '../../utils/replay'
import {
  DEFAULT_UNIT_SECONDS,
  MORPH_SECONDS,
  ORDER_BUILD_SECONDS,
  UNIT_SECONDS,
} from '../../data/production'
import {
  closeOverlayWindow,
  emitOverlayState,
  hideOverlayWindow,
  isTauriRuntime,
  listMonitors,
  listenOverlayEvent,
  openOverlayWindow,
  pickDirectory,
  pickReplayFiles,
  positionOverlayWindow,
  registerOverlayShortcut,
  listenDragDropEvents,
  type DragDropPayload,
  type OverlayMonitor,
} from '../../composables/useTauri'
import { useVoiceReader } from '../../composables/useVoiceReader'
import { SC2_FASTER_REAL_FACTOR } from '../../utils'
import { useLanguage } from '../../composables/useLanguage'
import ConstructionStrip from './ConstructionStrip.vue'
import FolderModal from './FolderModal.vue'
import ImportOrganizeModal, { type PendingImportEntry } from './ImportOrganizeModal.vue'
import ReplayActionModal from './ReplayActionModal.vue'
import ReplayLibrary from './ReplayLibrary.vue'
import ScaledTree from './ScaledTree.vue'
import PlayerTreePanel from './PlayerTreePanel.vue'
import SupplyBreakdown from './SupplyBreakdown.vue'
import UpgradeStrip from './UpgradeStrip.vue'

const folders = ref<FolderInfo[]>([])
const sc2Accounts = ref<Sc2AccountFolder[]>([])
const activeAccountPath = ref(localStorage.getItem('sc2-active-account-path') || '')
const loadingAccounts = ref(false)
const accountPickerOpen = ref(false)
const accountPickerRef = ref<HTMLElement | null>(null)
const showEmptyAccounts = ref(false)
const staleBackendWarning = ref(false)
const scanError = ref('')
const lastScanSummary = ref('')
const accountAliases = ref<Record<string, string>>(loadAccountAliases())
const editingAliasPath = ref<string | null>(null)
const editingAliasText = ref('')

function loadAccountAliases(): Record<string, string> {
  try {
    const raw = JSON.parse(localStorage.getItem('sc2-account-aliases') || '{}')
    return raw && typeof raw === 'object' ? raw : {}
  } catch {
    return {}
  }
}

function accountDisplayName(acc: Sc2AccountFolder): string {
  const alias = accountAliases.value[normKey(acc.path)]
  if (alias) return alias
  if (acc.player_name) return acc.player_name
  return acc.handle ? acc.handle : acc.account_id || '未知账号'
}

const activeAccountDisplayName = computed(() =>
  activeAccount.value ? accountDisplayName(activeAccount.value) : '选择账号',
)

const nonEmptyAccounts = computed(() =>
  sc2Accounts.value.filter(
    (acc) => acc.root_replay_count > 0 || acc.subfolder_count > 0,
  ),
)
const emptyAccountCount = computed(
  () => sc2Accounts.value.length - nonEmptyAccounts.value.length,
)
const activeMenuAccounts = computed(() =>
  showEmptyAccounts.value || !nonEmptyAccounts.value.length
    ? sc2Accounts.value
    : nonEmptyAccounts.value,
)

const scanStatusKind = computed(() => {
  if (scanError.value) return 'err'
  if (loadingAccounts.value || loadingTree.value) return 'busy'
  if (diskTree.value.length) return 'ok'
  return 'idle'
})

const scanStatusText = computed(() => {
  if (scanError.value) return scanError.value
  if (loadingAccounts.value) return '正在识别星际2账号与游戏ID…'
  if (loadingTree.value) return '正在浅扫当前账号目录树…'
  if (lastScanSummary.value) return lastScanSummary.value
  return '选择账号后自动浅扫目录树'
})

function startEditAlias(acc: Sc2AccountFolder) {
  if (editingAliasPath.value === acc.path) {
    saveAccountAlias(acc.path)
    return
  }
  editingAliasPath.value = acc.path
  editingAliasText.value =
    accountAliases.value[normKey(acc.path)] || acc.player_name || ''
}

function saveAccountAlias(path: string) {
  const key = normKey(path)
  const text = editingAliasText.value.trim()
  const next = { ...accountAliases.value }
  if (text) next[key] = text
  else delete next[key]
  accountAliases.value = next
  localStorage.setItem('sc2-account-aliases', JSON.stringify(next))
  editingAliasPath.value = null
}

async function selectAccount(path: string) {
  accountPickerOpen.value = false
  editingAliasPath.value = null
  if (isSamePathKey(path, activeAccountPath.value) && diskTree.value.length) return
  activeAccountPath.value = path
  await onAccountChange()
}

const diskTree = ref<DiskTreeNode[]>([])
const activeDiskPath = ref('')
const loadingTree = ref(false)
const expandedDiskPaths = ref<Set<string>>(new Set())
const folderTotalCount = ref(0)
const folderTruncated = ref(false)

const replays = ref<FolderReplay[]>([])
const replaysLoading = ref(false)
const activeFolderId = ref<number | null>(null)
const includeSubfolders = ref(localStorage.getItem('sc2-include-subfolders') === '1')
const expandedFolderIds = ref<Set<number>>(loadExpandedFolderIds())
const perspectiveRace = ref<Race | null>(loadPerspectiveRace())
const libraryRef = ref<InstanceType<typeof ReplayLibrary> | null>(null)

const draggingReplay = ref<FolderReplay | null>(null)
const dragOverDiskPath = ref<string | null>(null)
const osDragging = ref(false)

const modalBusy = ref(false)
const modalError = ref('')
const folderModalState = ref<{
  mode: 'create' | 'edit' | 'delete'
  folder?: FolderInfo | null
  parentId?: number | null
} | null>(null)
const replayModalState = ref<{
  mode: 'edit' | 'delete'
  replay: FolderReplay
} | null>(null)
const pendingImportEntries = ref<PendingImportEntry[] | null>(null)
const pendingSiblingFolders = ref<SiblingFolder[]>([])
const pendingSourceTitle = ref('')
const scanningInbox = ref(false)

const toastMessage = ref('')
const toastKind = ref<'ok' | 'err'>('ok')
let toastTimer: ReturnType<typeof setTimeout> | null = null

function loadExpandedFolderIds(): Set<number> {
  try {
    const raw = JSON.parse(localStorage.getItem('sc2-expanded-folders') || '[]')
    return new Set(Array.isArray(raw) ? raw.map(Number).filter(Number.isFinite) : [])
  } catch {
    return new Set()
  }
}

function saveExpandedFolderIds() {
  localStorage.setItem('sc2-expanded-folders', JSON.stringify([...expandedFolderIds.value]))
}

function loadPerspectiveRace(): Race | null {
  const raw = localStorage.getItem('sc2-filter-race')
  return raw === 'T' || raw === 'P' || raw === 'Z' ? raw : null
}

function setPerspectiveRace(race: Race | null) {
  perspectiveRace.value = race
  if (race) localStorage.setItem('sc2-filter-race', race)
  else localStorage.removeItem('sc2-filter-race')
}

function showToast(message: string, kind: 'ok' | 'err' = 'ok') {
  toastMessage.value = message
  toastKind.value = kind
  if (toastTimer) clearTimeout(toastTimer)
  toastTimer = setTimeout(() => {
    toastMessage.value = ''
  }, 3000)
}

function normKey(p: string | null | undefined): string {
  return (p || '').replace(/\//g, '\\').replace(/\\+$/, '').toLowerCase()
}

function isSamePathKey(a: string | null | undefined, b: string | null | undefined): boolean {
  if (!a || !b) return false
  return normKey(a) === normKey(b)
}

function formatAccountLabel(acc: Sc2AccountFolder): string {
  const name = acc.player_name ? `${acc.player_name} ` : ''
  const pending = acc.root_replay_count > 0 ? ` · ${acc.root_replay_count}待整理` : ''
  return `${acc.region_label} · ${name}(${acc.account_id})${pending}`
}

const activeAccount = computed(
  () => sc2Accounts.value.find((a) => isSamePathKey(a.path, activeAccountPath.value)) || null,
)
const activeAccountRootCount = computed(() => {
  const rootNode = diskTree.value.find((n) => n.is_root)
  return rootNode?.direct_count ?? activeAccount.value?.root_replay_count ?? 0
})

const visibleDiskNodes = computed(() => {
  const hiddenPrefixes: string[] = []
  const out: DiskTreeNode[] = []
  for (const node of diskTree.value) {
    const k = normKey(node.path)
    if (hiddenPrefixes.some((p) => k.startsWith(`${p}\\`))) continue
    out.push(node)
    if (!node.is_root && node.has_children && !expandedDiskPaths.value.has(node.path)) {
      hiddenPrefixes.push(k)
    }
  }
  return out
})

const activeDiskNode = computed(
  () => diskTree.value.find((n) => isSamePathKey(n.path, activeDiskPath.value)) || null,
)
const activeDiskHasChildren = computed(() => Boolean(activeDiskNode.value?.has_children))

const folderTree = computed(() => buildFolderTree(folders.value))
const allFolderOptions = computed(() => flattenFolderTree(folderTree.value))
const accountDbFolderOptions = computed(() => {
  if (!activeAccountPath.value) return allFolderOptions.value
  const prefix = normKey(activeAccountPath.value)
  return allFolderOptions.value.filter((f) => {
    const k = normKey(f.path)
    return k === prefix || k.startsWith(`${prefix}\\`)
  })
})

function toggleDiskExpand(path: string) {
  const next = new Set(expandedDiskPaths.value)
  if (next.has(path)) next.delete(path)
  else next.add(path)
  expandedDiskPaths.value = next
}

function setIncludeSubfolders(value: boolean) {
  includeSubfolders.value = value
  localStorage.setItem('sc2-include-subfolders', value ? '1' : '0')
  if (activeDiskPath.value) {
    void loadDiskContents(activeDiskPath.value)
  } else if (activeFolderId.value !== null) {
    void loadGames(activeFolderId.value)
  }
}

const activeGameId = ref<number | null>(null)
const activeGame = ref<GameDetail | null>(null)
const activePlayerId = ref<number | null>(null)
const splitView = ref(true)
const singleViewMode = ref<'canvas' | 'flow'>('canvas')
const sidebarCollapsed = ref(localStorage.getItem('sc2-sidebar-collapsed') === '1')
const { english, displayName } = useLanguage()

const buildings = ref<EventItem[]>([])
const units = ref<UnitLifecycle[]>([])
const tech = ref<TechTiming[]>([])
const timeline = ref<EventItem[]>([])
const playerStats = ref<PlayerStat[]>([])
let dragUnlisten: (() => void) | null = null

const time = ref(0)
const playing = ref(false)
const speed = ref(1)
const clockMode = ref<'replay' | 'live'>(
  localStorage.getItem('sc2-clock-mode') === 'live' ? 'live' : 'replay',
)
const countMode = ref<'cumulative' | 'alive'>('cumulative')
const error = ref('')
const backendStarting = ref(true)

const importPath = ref(localStorage.getItem('sc2-inbox-dir') || '')
const importMode = ref<ImportMode>(loadImportMode())
const importJob = ref<ImportJob | null>(null)
const importing = ref(false)

function loadImportMode(): ImportMode {
  const stored = localStorage.getItem('sc2-import-mode')
  return stored === 'current' || stored === 'merge' ? stored : 'group'
}
let importTimer: ReturnType<typeof setTimeout> | null = null

const isDesktop = isTauriRuntime()
const overlayEnabled = ref(false)
const overlayOpacity = ref(Number(localStorage.getItem('sc2-overlay-opacity-v4') || 0.7))
const overlayAnchor = ref<OverlayAnchor>(
  savedAnchor('sc2-overlay-anchor', 'top-center'),
)
const overlayMonitor = ref(Number(localStorage.getItem('sc2-overlay-monitor-v2') ?? -2))
const voiceIncludeWorkers = ref(localStorage.getItem('sc2-voice-include-workers') === '1')
const overlaySettingsOpen = ref(false)
const overlaySettingsRef = ref<HTMLElement | null>(null)
const monitors = ref<OverlayMonitor[]>([])
const overlayError = ref('')
let overlayUnlisten: (() => void) | null = null
let overlayShortcutUnregister: (() => Promise<void>) | null = null
let overlaySyncTimer: number | null = null

const {
  rate: voiceRate,
  lang: voiceLang,
  loadDisplaySteps,
  start: voiceStart,
  stop: voiceStop,
  sync: voiceSync,
} = useVoiceReader()

function voiceRateKey(isEnglish: boolean) {
  return isEnglish ? 'sc2-voice-rate-en' : 'sc2-voice-rate-zh'
}

function loadVoiceRate(isEnglish: boolean) {
  const stored = localStorage.getItem(voiceRateKey(isEnglish))
  if (stored) return Number(stored)
  return isEnglish ? 1.5 : 2.0
}

watch(
  english,
  (value) => {
    voiceLang.value = value ? 'en-US' : 'zh-CN'
    voiceRate.value = loadVoiceRate(value)
    if (overlayEnabled.value) {
      refreshVoiceSteps()
      voiceStart()
      syncVoiceToTimeline()
    }
  },
  { immediate: true },
)

watch(voiceRate, (value) => {
  localStorage.setItem(voiceRateKey(voiceLang.value === 'en-US'), String(value))
})

let animationFrame: number | null = null
let lastFrame = 0

const duration = computed(() => {
  const gameDuration = activeGame.value?.game.duration_sec || 0
  if (gameDuration > 0) return gameDuration
  const maxEvent = Math.max(0, ...brandedTimes.value)
  return maxEvent
})

const brandedTimes = computed(() => [
  ...playerBuildings.value.map((event) => event.t_sec),
  ...playerUnits.value.map((unit) => unit.died_t_sec || unit.born_t_sec),
])

const activeFolderName = computed(() => {
  if (activeDiskNode.value) {
    return activeDiskNode.value.is_root
      ? `${activeAccount.value?.region_label || ''} · 待整理根目录`
      : activeDiskNode.value.name
  }
  return folders.value.find((folder) => folder.id === activeFolderId.value)?.name || ''
})

const selectedPlayer = computed<PlayerInfo | null>(() => {
  if (!activeGame.value || activePlayerId.value === null) return null
  return activeGame.value.players.find((player) => player.id === activePlayerId.value) || null
})

const race = computed(() => raceFromName(selectedPlayer.value?.race))

const playerBuildings = computed(() =>
  buildings.value.filter((event) => event.player_id === activePlayerId.value),
)
const playerUnits = computed(() =>
  units.value.filter((unit) => unit.player_id === activePlayerId.value),
)
const playerTech = computed(() =>
  tech.value.filter((timing) => timing.player_id === activePlayerId.value),
)
const orders = computed(() => timeline.value.filter((event) => event.kind === 'order'))

/** Supply used / cap per player at the current timeline position. */
const playerSupplyInfo = computed<Map<number, SupplyInfo>>(() => {
  const info = new Map<number, SupplyInfo>()
  const first = new Map<number, PlayerStat>()
  const latest = new Map<number, PlayerStat>()
  for (const stat of playerStats.value) {
    if (!first.has(stat.player_id)) first.set(stat.player_id, stat)
    if (stat.t_sec > time.value) continue
    const previous = latest.get(stat.player_id)
    if (!previous || stat.t_sec >= previous.t_sec) latest.set(stat.player_id, stat)
  }
  for (const [playerId, stat] of first) {
    if (!latest.has(playerId)) latest.set(playerId, stat)
  }
  for (const [playerId, stat] of latest) {
    const used = Math.round(stat.supply_used ?? 0)
    const made = Math.round(stat.supply_made ?? 0)
    if (made <= 0) continue
    const workers = Math.min(used, Math.round(stat.workers ?? 0))
    info.set(playerId, {
      used,
      made,
      workers,
      army: Math.max(0, used - workers),
    })
  }
  return info
})

/** Players shown by the split view, or just the selected player. */
const visiblePlayers = computed<PlayerInfo[]>(() => {
  const players = activeGame.value?.players || []
  if (splitView.value && players.length >= 2) return players.slice(0, 2)
  const current = selectedPlayer.value
  return current ? [current] : []
})

interface ProductionTask {
  key: string
  name: string
  icon: string
  start: number
  done: number | null
}

const unitProductionTasks = computed(() => {
  const starts = new Map<number, number>()
  for (const event of timeline.value) {
    if (event.kind !== 'unit_training_start') continue
    const unitId = Number(event.payload?.unit_id)
    if (Number.isFinite(unitId)) starts.set(unitId, event.t_sec)
  }

  const result = new Map<number, ProductionTask[]>()
  for (const unit of units.value) {
    if (unit.is_building) continue
    const item = resolveItem(unit.first_type)
    if (!item || item.kind !== 'unit') continue
    if (AUTO_SPAWNED_UNITS.has(item.key) && item.key !== 'Interceptor') continue
    if (AUTO_SPAWNED_UNITS.has(unit.first_type) && unit.first_type !== 'Interceptor') continue
    const fallback = UNIT_SECONDS[item.key] ?? DEFAULT_UNIT_SECONDS
    const start = starts.get(unit.unit_id) ?? Math.max(0, unit.born_t_sec - fallback)
    const tasks = result.get(unit.player_id) || []
    tasks.push({
      key: item.key,
      name: displayName(item, unit.first_type),
      icon: itemIconUrl(item),
      start,
      done: unit.born_t_sec,
    })
    result.set(unit.player_id, tasks)
  }
  return result
})

const morphProductionTasks = computed(() => {
  const result = new Map<number, ProductionTask[]>()
  for (const unit of units.value) {
    if (unit.is_building) continue
    let previous = ''
    for (const morph of unit.morphs) {
      if (morph.from === morph.to) continue
      const seconds = MORPH_SECONDS[morph.to]
      if (!seconds) continue
      const item = resolveItem(morph.to)
      if (!item || item.kind !== 'unit') continue
      const signature = `${item.key}:${morph.t_sec}`
      if (signature === previous) continue
      previous = signature
      const tasks = result.get(unit.player_id) || []
      tasks.push({
        key: item.key,
        name: displayName(item, morph.to),
        icon: itemIconUrl(item),
        start: Math.max(0, morph.t_sec - seconds),
        done: morph.t_sec,
      })
      result.set(unit.player_id, tasks)
    }
  }
  return result
})

function constructionGroupsFor(playerId: number): ConstructionGroupView[] {
  const now = time.value
  const groups = new Map<
    string,
    {
      key: string
      name: string
      icon: string
      count: number
      maxProgress: number
      indeterminate: boolean
      start: number
    }
  >()

  const add = (task: {
    key: string
    name: string
    icon: string
    start: number
    progress: number
    indeterminate: boolean
  }) => {
    const group = groups.get(task.key) || {
      key: task.key,
      name: task.name,
      icon: task.icon,
      count: 0,
      maxProgress: 0,
      indeterminate: false,
      start: task.start,
    }
    group.count += 1
    group.maxProgress = Math.max(group.maxProgress, task.progress)
    group.indeterminate = group.indeterminate || task.indeterminate
    group.start = Math.min(group.start, task.start)
    groups.set(task.key, group)
  }

  const buildingTasks = new Map<number, { name: string; start: number; done?: number }>()
  for (const event of buildings.value) {
    if (event.player_id !== playerId) continue
    const unitId = Number(event.payload?.unit_id)
    if (!Number.isFinite(unitId)) continue
    if (event.kind === 'build_start') {
      buildingTasks.set(unitId, { name: event.name, start: event.t_sec })
    } else if (event.kind === 'build_done' || event.kind === 'unit_born') {
      const task = buildingTasks.get(unitId)
      if (task && task.done === undefined) task.done = event.t_sec
    } else if (event.kind === 'unit_died' && event.t_sec <= now) {
      buildingTasks.delete(unitId)
    }
  }

  for (const task of buildingTasks.values()) {
    if (task.start > now) continue
    if (task.done !== undefined && task.done <= now) continue
    const item = resolveItem(task.name)
    if (!item) continue
    if (item.kind !== 'building' && item.kind !== 'unit') continue
    if (AUTO_SPAWNED_UNITS.has(item.key) && item.key !== 'Interceptor') continue
    const progress =
      task.done !== undefined && task.done > task.start
        ? Math.min(1, Math.max(0, (now - task.start) / (task.done - task.start)))
        : 0
    add({
      key: item.key,
      name: displayName(item, task.name),
      icon: itemIconUrl(item),
      start: task.start,
      progress,
      indeterminate: task.done === undefined,
    })
  }

  const addProductionTask = (task: ProductionTask) => {
    if (task.start > now) return
    if (task.done !== null && task.done <= now) return
    const progress =
      task.done !== null && task.done > task.start
        ? Math.min(1, Math.max(0, (now - task.start) / (task.done - task.start)))
        : 0
    add({
      key: task.key,
      name: task.name,
      icon: task.icon,
      start: task.start,
      progress,
      indeterminate: task.done === null,
    })
  }

  for (const task of unitProductionTasks.value.get(playerId) || []) {
    addProductionTask(task)
  }
  for (const task of morphProductionTasks.value.get(playerId) || []) {
    addProductionTask(task)
  }

  // Building morphs (Orbital Command, Planetary Fortress, Lair, Hive,
  // Greater Spire). Buildings have no unit lifecycle rows.
  for (const event of buildings.value) {
    if (event.player_id !== playerId) continue
    if (event.kind !== 'unit_morph') continue
    const item = resolveItem(event.name)
    if (!item || item.kind !== 'building') continue
    const seconds = MORPH_SECONDS[item.key]
    if (!seconds) continue
    const start = Math.max(0, event.t_sec - seconds)
    if (start > now || event.t_sec <= now) continue
    add({
      key: item.key,
      name: displayName(item, event.name),
      icon: itemIconUrl(item),
      start,
      progress: Math.min(1, Math.max(0, (now - start) / seconds)),
      indeterminate: false,
    })
  }

  // Orders that queue production but never emit a birth event (Nuke).
  const bornKeys = new Set<string>()
  for (const unit of units.value) {
    if (unit.player_id !== playerId) continue
    bornKeys.add(unit.first_type)
    bornKeys.add(unit.unit_type)
  }
  for (const event of orders.value) {
    if (event.player_id !== playerId) continue
    const item = resolveItem(event.name)
    if (!item) continue
    const seconds = ORDER_BUILD_SECONDS[item.key]
    if (!seconds) continue
    if (bornKeys.has(event.name) || bornKeys.has(item.key)) continue
    const start = event.t_sec
    const done = start + seconds
    if (start > now || done <= now) continue
    add({
      key: item.key,
      name: displayName(item, event.name),
      icon: itemIconUrl(item),
      start,
      progress: Math.min(1, Math.max(0, (now - start) / seconds)),
      indeterminate: false,
    })
  }

  return Array.from(groups.values())
    .sort((a, b) => a.start - b.start)
    .map((group) => ({
      key: group.key,
      name: group.name,
      icon: group.icon,
      count: group.count,
      progress: group.maxProgress,
      indeterminate: group.indeterminate,
    }))
}

const constructionStrips = computed<ConstructionStripView[]>(() => {
  const players = visiblePlayers.value
  return players.map((player, index) => ({
    key: `${player.id}`,
    playerName: player.name,
    race: raceFromName(player.race) || undefined,
    tint: players.length > 1 ? (index === 0 ? 'red' : 'blue') : null,
    groups: constructionGroupsFor(player.id),
  }))
})

function productionTasksFor(playerId: number): ProductionTaskView[] {
  return [
    ...(unitProductionTasks.value.get(playerId) || []),
    ...(morphProductionTasks.value.get(playerId) || []),
  ]
}

const upgradeRows = computed<UpgradeStripRow[]>(() => {
  const players = visiblePlayers.value
  return players.map((player, index) => ({
    key: `${player.id}`,
    playerName: players.length > 1 ? player.name : '',
    tint: players.length > 1 ? (index === 0 ? 'red' : 'blue') : null,
    race: raceFromName(player.race) || 'P',
    tech: tech.value.filter((timing) => timing.player_id === player.id),
    orders: orders.value.filter(
      (event) => event.player_id === player.id && event.kind === 'order',
    ),
  }))
})

function handleOverlaySettingsOutside(event: MouseEvent) {
  const target = event.target as Node
  if (accountPickerOpen.value && !accountPickerRef.value?.contains(target)) {
    accountPickerOpen.value = false
    editingAliasPath.value = null
  }
  if (!overlaySettingsOpen.value) return
  if (overlaySettingsRef.value?.contains(target)) return
  overlaySettingsOpen.value = false
}

function handleOverlaySettingsKeydown(event: KeyboardEvent) {
  if (event.key === 'Escape') {
    overlaySettingsOpen.value = false
    accountPickerOpen.value = false
    editingAliasPath.value = null
  }
}

onMounted(() => {
  loadFolders()
  document.addEventListener('click', handleOverlaySettingsOutside)
  document.addEventListener('keydown', handleOverlaySettingsKeydown)
  window.addEventListener('resize', handleViewport)
  handleViewport()
  if (isDesktop) {
    void listMonitors().then((items) => {
      monitors.value = items
    })
    void listenDragDropEvents((payload: DragDropPayload) => {
      if (payload.type === 'enter' || payload.type === 'over') {
        osDragging.value = true
      } else if (payload.type === 'leave') {
        osDragging.value = false
      } else if (payload.type === 'drop') {
        osDragging.value = false
        void handleDropPaths(payload.paths)
      }
    })
      .then((unlisten) => {
        dragUnlisten = unlisten
      })
      .catch((exc) => {
        error.value = exc instanceof Error ? exc.message : String(exc)
      })
    void listenOverlayEvent('sc2-overlay-ready', () => {
      if (overlayEnabled.value) scheduleOverlaySync(true)
    }).then((unlisten) => {
      overlayUnlisten = unlisten
    })
    void registerOverlayShortcut(() => {
      void toggleOverlay()
    })
      .then((unregister) => {
        overlayShortcutUnregister = unregister
        overlayError.value = ''
      })
      .catch((exc) => {
        overlayError.value = exc instanceof Error ? exc.message : String(exc)
      })
  }
})

onBeforeUnmount(() => {
  pause()
  closeVoice()
  document.removeEventListener('click', handleOverlaySettingsOutside)
  document.removeEventListener('keydown', handleOverlaySettingsKeydown)
  window.removeEventListener('resize', handleViewport)
  dragUnlisten?.()
  if (importTimer) clearTimeout(importTimer)
  if (toastTimer) clearTimeout(toastTimer)
  if (overlaySyncTimer) clearTimeout(overlaySyncTimer)
  overlayUnlisten?.()
  void overlayShortcutUnregister?.()
  void closeOverlayWindow()
})

watch([time, countMode, activeGameId, activePlayerId], () => {
  if (overlayEnabled.value) scheduleOverlaySync()
})

watch(english, () => {
  if (overlayEnabled.value) scheduleOverlaySync(true)
})

watch(overlayOpacity, (value) => {
  localStorage.setItem('sc2-overlay-opacity-v4', String(value))
  if (overlayEnabled.value) scheduleOverlaySync(true)
})

watch(overlayAnchor, (anchor) => {
  localStorage.setItem('sc2-overlay-anchor', anchor)
  if (overlayEnabled.value) void positionOverlayWindow(anchor, overlayMonitor.value)
})

watch(overlayMonitor, (index) => {
  localStorage.setItem('sc2-overlay-monitor-v2', String(index))
  if (overlayEnabled.value) void positionOverlayWindow(overlayAnchor.value, index)
})

watch(voiceIncludeWorkers, (includeWorkers) => {
  localStorage.setItem('sc2-voice-include-workers', includeWorkers ? '1' : '0')
  if (!overlayEnabled.value) return
  scheduleOverlaySync(true)
  refreshVoiceSteps()
  voiceStart()
  syncVoiceToTimeline()
})

watch(time, () => {
  if (!overlayEnabled.value) return
  syncVoiceToTimeline(playing.value)
})

async function discoverAccounts(reload = false) {
  loadingAccounts.value = true
  scanError.value = ''
  staleBackendWarning.value = false
  try {
    const res = await api.sc2Accounts(importPath.value.trim() || undefined)
    if (res.root_path) {
      importPath.value = res.root_path
      localStorage.setItem('sc2-inbox-dir', res.root_path)
    }
    sc2Accounts.value = res.accounts || []
    if (
      sc2Accounts.value.length &&
      sc2Accounts.value.every((a) => !('player_name' in a))
    ) {
      staleBackendWarning.value = true
    }
    if (!sc2Accounts.value.length) return

    const exists = sc2Accounts.value.some((a) => isSamePathKey(a.path, activeAccountPath.value))
    if (!exists || reload) {
      activeAccountPath.value = exists
        ? activeAccountPath.value
        : sc2Accounts.value[0].path
      localStorage.setItem('sc2-active-account-path', activeAccountPath.value)
    }
    await loadAccountTree(activeAccountPath.value, !activeDiskPath.value)
  } catch (exc) {
    const msg = exc instanceof Error ? exc.message : String(exc)
    scanError.value = msg
    error.value = msg
  } finally {
    loadingAccounts.value = false
  }
}

async function pickSc2Root() {
  if (!isDesktop) return
  const picked = await pickDirectory()
  if (!picked) return
  importPath.value = picked
  localStorage.setItem('sc2-inbox-dir', picked)
  activeDiskPath.value = ''
  await discoverAccounts(true)
}

async function onAccountChange() {
  if (!activeAccountPath.value) return
  localStorage.setItem('sc2-active-account-path', activeAccountPath.value)
  activeGameId.value = null
  activeGame.value = null
  activePlayerId.value = null
  activeDiskPath.value = ''
  pause()
  closeVoice()
  await loadAccountTree(activeAccountPath.value, true)
}

async function loadAccountTree(accountPath: string, selectFirst = false) {
  loadingTree.value = true
  scanError.value = ''
  try {
    const res = await api.accountTree(accountPath)
    diskTree.value = res.folders || []
    if (diskTree.value.length) {
      const rootNode = diskTree.value[0]
      const subfolderCount = Math.max(0, diskTree.value.length - 1)
      lastScanSummary.value = `已扫 ${subfolderCount} 个目录 · 共 ${rootNode.subtree_count} 场 · 待整理 ${rootNode.direct_count}`
      if (rootNode) {
        const next = new Set(expandedDiskPaths.value)
        next.add(rootNode.path)
        expandedDiskPaths.value = next
      }
      if (
        selectFirst ||
        !activeDiskPath.value ||
        !diskTree.value.some((n) => isSamePathKey(n.path, activeDiskPath.value))
      ) {
        const target =
          rootNode.direct_count > 0
            ? rootNode
            : diskTree.value.find((n) => !n.is_root) || rootNode
        await selectDiskNode(target)
      } else {
        await loadDiskContents(activeDiskPath.value)
      }
    } else {
      lastScanSummary.value = '该账号下没有找到录像目录'
    }
  } catch (exc) {
    const msg = exc instanceof Error ? exc.message : String(exc)
    if (msg.toLowerCase().includes('not found') || msg.includes('404')) {
      staleBackendWarning.value = true
      scanError.value = '目录树接口未加载（后端需重启）'
    } else {
      scanError.value = `扫描失败：${msg}`
    }
    error.value = msg
  } finally {
    loadingTree.value = false
  }
}

async function refreshActiveTree() {
  folders.value = await api.folders()
  if (activeAccountPath.value) {
    await loadAccountTree(activeAccountPath.value, false)
  }
}

async function selectDiskNode(node: DiskTreeNode) {
  activeDiskPath.value = node.path
  activeFolderId.value = node.db_folder_id
  activeGameId.value = null
  activeGame.value = null
  activePlayerId.value = null
  pause()
  closeVoice()
  await loadDiskContents(node.path)
}

async function loadDiskContents(dirPath: string) {
  replaysLoading.value = true
  try {
    const res = await api.folderContents(dirPath, includeSubfolders.value, 150)
    replays.value = res.items
    folderTotalCount.value = res.total
    folderTruncated.value = res.truncated
  } catch (exc) {
    error.value = exc instanceof Error ? exc.message : String(exc)
  } finally {
    replaysLoading.value = false
  }
}

async function loadFolders() {
  try {
    error.value = ''
    await waitForBackend()
    folders.value = await api.folders()
    await discoverAccounts(false)
  } catch (exc) {
    error.value = exc instanceof Error ? exc.message : String(exc)
  }
}

async function waitForBackend(timeoutMs = 180_000): Promise<void> {
  backendStarting.value = true
  const deadline = Date.now() + timeoutMs
  let delay = 400
  let lastError: unknown = null
  while (Date.now() < deadline) {
    try {
      await api.health()
      backendStarting.value = false
      return
    } catch (exc) {
      lastError = exc
      await new Promise((resolve) => setTimeout(resolve, delay))
      delay = Math.min(delay * 1.5, 3000)
    }
  }
  backendStarting.value = false
  const detail = lastError instanceof Error ? lastError.message : String(lastError)
  throw new Error(
    english.value
      ? `Backend did not start in time: ${detail}`
      : `后端启动超时：${detail}`,
  )
}

async function selectFolder(folder: FolderInfo) {
  activeFolderId.value = folder.id
  activeGameId.value = null
  activeGame.value = null
  activePlayerId.value = null
  pause()
  closeVoice()
  await loadGames(folder.id)
}

async function loadGames(folderId: number) {
  replaysLoading.value = true
  try {
    replays.value = await api.folderReplays(folderId, includeSubfolders.value)
    if (activeGameId.value && !replays.value.some((game) => game.game_id === activeGameId.value)) {
      activeGameId.value = null
      activeGame.value = null
    }
  } catch (exc) {
    error.value = exc instanceof Error ? exc.message : String(exc)
  } finally {
    replaysLoading.value = false
  }
}

async function selectGame(game: GameSummary, preferredRace?: Race | null) {
  // If replay is shallow-scanned only (not yet deeply analyzed in DB), parse it on-demand now!
  let targetGameId = game.game_id
  if ((!targetGameId || (game as FolderReplay).is_analyzed === false) && game.file_path) {
    try {
      showToast('正在深度分析该录像…')
      const imported = await api.importFile(game.file_path, { file_action: 'none' })
      if (!imported.game_id) throw new Error('未能解析该录像')
      targetGameId = imported.game_id
      folders.value = await api.folders()
      if (activeDiskPath.value) void loadDiskContents(activeDiskPath.value)
    } catch (exc) {
      error.value = exc instanceof Error ? exc.message : String(exc)
      showToast(error.value, 'err')
      return
    }
  }

  activeGameId.value = targetGameId
  pause()
  time.value = 0
  try {
    error.value = ''
    const [detail, buildingEvents, unitRows, techRows, timelineRows, statRows] =
      await Promise.all([
        api.game(targetGameId),
        api.buildings(targetGameId),
        api.units(targetGameId),
        api.tech(targetGameId),
        api.timeline(targetGameId),
        api.stats(targetGameId),
      ])
    activeGame.value = detail
    buildings.value = buildingEvents
    units.value = unitRows
    tech.value = techRows
    timeline.value = timelineRows
    playerStats.value = statRows
    const targetRace = preferredRace ?? perspectiveRace.value
    const matchedPlayer = targetRace
      ? detail.players.find((player) => raceFromName(player.race) === targetRace)
      : null
    activePlayerId.value = matchedPlayer?.id || detail.players[0]?.id || null
    splitView.value = detail.players.length >= 2 && window.innerWidth >= 1100
    sidebarCollapsed.value = true
    closeVoice()
    if (overlayEnabled.value) enableVoice(true)
  } catch (exc) {
    error.value = exc instanceof Error ? exc.message : String(exc)
  }
}

async function openGameById(gameId: number) {
  pendingImportEntries.value = null
  const found = replays.value.find((item) => item.game_id === gameId)
  if (found) {
    await selectGame(found, perspectiveRace.value)
    return
  }
  try {
    const detail = await api.game(gameId)
    await selectGame(detail.game, perspectiveRace.value)
  } catch (exc) {
    showToast(exc instanceof Error ? exc.message : String(exc), 'err')
  }
}

function selectPlayer(playerId: number) {
  activePlayerId.value = playerId
  if (overlayEnabled.value) {
    enableVoice(true)
  }
}

watch(sidebarCollapsed, (collapsed) => {
  localStorage.setItem('sc2-sidebar-collapsed', collapsed ? '1' : '0')
})

watch(clockMode, (mode) => {
  localStorage.setItem('sc2-clock-mode', mode)
})

watch(importMode, (mode) => {
  localStorage.setItem('sc2-import-mode', mode)
})

function handleViewport() {
  if (window.innerWidth < 1100) splitView.value = false
}

function backToLibrary() {
  pause()
  closeVoice()
  sidebarCollapsed.value = false
  activeGame.value = null
  activePlayerId.value = null
  activeGameId.value = null
  playerStats.value = []
  splitView.value = false
}

function togglePlay() {
  if (playing.value) pause()
  else play()
}

function play() {
  if (!activeGame.value) return
  playing.value = true
  lastFrame = performance.now()
  animationFrame = requestAnimationFrame(tick)
}

function tick(now: number) {
  if (!playing.value) return
  const delta = (now - lastFrame) / 1000
  lastFrame = now
  const clockFactor = clockMode.value === 'live' ? 1 / SC2_FASTER_REAL_FACTOR : 1
  time.value = Math.min(duration.value, time.value + delta * speed.value * clockFactor)
  if (time.value >= duration.value) {
    pause()
    return
  }
  animationFrame = requestAnimationFrame(tick)
}

function pause() {
  playing.value = false
  if (animationFrame !== null) {
    cancelAnimationFrame(animationFrame)
    animationFrame = null
  }
}

function resetTime() {
  pause()
  time.value = 0
}

function raceClass(raceName: string | null): string {
  return raceFromName(raceName)?.toLowerCase() || ''
}

function raceLetter(raceName: string | null): string {
  return raceFromName(raceName) || '?'
}

function makeEntryFromPath(path: string): PendingImportEntry {
  const parts = path.split(/[\\/]/)
  const label = parts[parts.length - 1] || path
  return {
    id: `${path}-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
    path,
    sourceLabel: label,
    status: 'pending',
    selected: true,
    editStem: '',
    destKey: '',
  }
}

function makeEntryFromFile(file: File): PendingImportEntry {
  return {
    id: `${file.name}-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
    file,
    sourceLabel: file.name,
    status: 'pending',
    selected: true,
    editStem: '',
    destKey: '',
  }
}

function closeImportOrganizeModal() {
  pendingImportEntries.value = null
  pendingSiblingFolders.value = []
  pendingSourceTitle.value = ''
}

async function scanInboxFolder() {
  let target = importPath.value.trim()
  if (!target) {
    try {
      const detected = await api.sc2Accounts()
      if (detected.root_path) {
        target = detected.root_path
        importPath.value = detected.root_path
      }
    } catch {
      // fall back to folder picker
    }
  }
  if (!target && isDesktop) {
    const picked = await pickDirectory()
    if (!picked) return
    target = picked
    importPath.value = picked
  }
  if (!target) {
    error.value = '请先输入 StarCraft II 目录或 Replays\\Multiplayer 路径'
    return
  }
  localStorage.setItem('sc2-inbox-dir', target)
  scanningInbox.value = true
  error.value = ''
  try {
    const result = await api.listFsReplays(target)
    if (!result.items.length) {
      showToast('未发现待整理的顶层 .SC2Replay 文件')
      return
    }
    const accountCount = (result.accounts || []).filter(
      (a) => a.root_replay_count > 0,
    ).length
    pendingSiblingFolders.value = result.sibling_folders || []
    pendingSourceTitle.value =
      accountCount > 1
        ? `待整理录像 · ${accountCount} 个账号/区服`
        : `待整理录像 · ${result.root_path}`
    pendingImportEntries.value = result.items.map((meta) => ({
      id: `${meta.path}-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
      path: meta.path,
      sourceLabel: meta.file_name,
      status: 'pending',
      selected: true,
      meta,
      editStem: '',
      destKey: '',
    }))
  } catch (exc) {
    error.value = exc instanceof Error ? exc.message : String(exc)
  } finally {
    scanningInbox.value = false
  }
}

async function chooseReplay() {
  await chooseReplayFiles()
}

async function chooseReplayFiles() {
  if (!isDesktop) {
    libraryRef.value?.openBrowserFilePicker()
    return
  }
  try {
    const selected = await pickReplayFiles()
    if (selected.length) {
      pendingImportEntries.value = selected.map(makeEntryFromPath)
    }
  } catch (exc) {
    error.value = exc instanceof Error ? exc.message : String(exc)
  }
}

function onDropBrowserFiles(files: File[]) {
  if (!files.length) return
  pendingImportEntries.value = files.map(makeEntryFromFile)
}

async function handleDropPaths(paths: string[]) {
  if (!paths.length) return
  const replayPaths = paths.filter((p) => p.toLowerCase().endsWith('.sc2replay'))
  if (replayPaths.length) {
    pendingImportEntries.value = replayPaths.map(makeEntryFromPath)
    return
  }
  importPath.value = paths[0]
  await startImport()
}

async function scanCurrentAccountInbox() {
  if (!activeAccountPath.value) return
  scanningInbox.value = true
  error.value = ''
  try {
    const result = await api.listFsReplays(activeAccountPath.value)
    if (!result.items.length) {
      showToast('当前账号根目录没有待整理的 .SC2Replay 文件')
      return
    }
    pendingSiblingFolders.value = result.sibling_folders || []
    const label = activeAccount.value
      ? `${activeAccount.value.region_label} · ${activeAccount.value.player_name || activeAccount.value.account_id}`
      : result.root_path
    pendingSourceTitle.value = `整理当前账号 · ${label}`
    pendingImportEntries.value = result.items.map((meta) => ({
      id: `${meta.path}-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
      path: meta.path,
      sourceLabel: meta.file_name,
      status: 'pending',
      selected: true,
      meta,
      editStem: '',
      destKey: '',
    }))
  } catch (exc) {
    error.value = exc instanceof Error ? exc.message : String(exc)
  } finally {
    scanningInbox.value = false
  }
}

async function analyzeActiveFolder() {
  if (!activeDiskPath.value || importing.value) return
  importing.value = true
  error.value = ''
  try {
    importJob.value = await api.createImport(activeDiskPath.value, 'current')
    pollImport(importJob.value.id)
  } catch (exc) {
    importing.value = false
    error.value = exc instanceof Error ? exc.message : String(exc)
  }
}

async function openCreateDiskFolder(parentPath: string | null) {
  modalError.value = ''
  if (!parentPath) {
    folderModalState.value = { mode: 'create', parentId: null }
    return
  }
  try {
    const ensured = await api.createFolder({ path: parentPath })
    folders.value = await api.folders()
    folderModalState.value = { mode: 'create', parentId: ensured.id }
  } catch (exc) {
    showToast(exc instanceof Error ? exc.message : String(exc), 'err')
  }
}

async function openEditDiskNode(node: DiskTreeNode) {
  modalError.value = ''
  try {
    const ensured =
      node.db_folder_id != null
        ? folders.value.find((f) => f.id === node.db_folder_id) ||
          (await api.createFolder({ path: node.path }))
        : await api.createFolder({ path: node.path })
    folders.value = await api.folders()
    folderModalState.value = { mode: 'edit', folder: ensured }
  } catch (exc) {
    showToast(exc instanceof Error ? exc.message : String(exc), 'err')
  }
}

async function openDeleteDiskNode(node: DiskTreeNode) {
  modalError.value = ''
  try {
    const ensured =
      node.db_folder_id != null
        ? folders.value.find((f) => f.id === node.db_folder_id) ||
          (await api.createFolder({ path: node.path }))
        : await api.createFolder({ path: node.path })
    folders.value = await api.folders()
    folderModalState.value = { mode: 'delete', folder: ensured }
  } catch (exc) {
    showToast(exc instanceof Error ? exc.message : String(exc), 'err')
  }
}

async function handleImportOrganizeDone(_targetFolderId: number | null) {
  await refreshActiveTree()
}

// Folder CRUD modal handlers
function openCreateFolder(parentId?: number | null) {
  modalError.value = ''
  folderModalState.value = { mode: 'create', parentId: parentId ?? null }
}

function openEditFolder(folder: FolderInfo) {
  modalError.value = ''
  folderModalState.value = { mode: 'edit', folder }
}

function openDeleteFolder(folder: FolderInfo) {
  modalError.value = ''
  folderModalState.value = { mode: 'delete', folder }
}

function closeFolderModal() {
  if (modalBusy.value) return
  folderModalState.value = null
  modalError.value = ''
}

async function handleCreateFolder(payload: {
  parent_id?: number
  name?: string
  path?: string
}) {
  modalBusy.value = true
  modalError.value = ''
  try {
    const created = await api.createFolder(payload)
    folders.value = await api.folders()
    folderModalState.value = null
    activeFolderId.value = created.id
    activeDiskPath.value = created.path
    if (activeAccountPath.value) {
      await loadAccountTree(activeAccountPath.value, false)
    }
    showToast(`已创建目录「${created.name}」`)
  } catch (exc) {
    modalError.value = exc instanceof Error ? exc.message : String(exc)
  } finally {
    modalBusy.value = false
  }
}

async function handleEditFolder(payload: {
  folderId: number
  name: string
  parent_id?: number
}) {
  modalBusy.value = true
  modalError.value = ''
  try {
    const updated = await api.updateFolder(payload.folderId, {
      name: payload.name,
      parent_id: payload.parent_id,
    })
    folders.value = await api.folders()
    folderModalState.value = null
    activeDiskPath.value = updated.path
    if (activeAccountPath.value) {
      await loadAccountTree(activeAccountPath.value, false)
    }
    showToast(`已更新目录「${updated.name}」`)
  } catch (exc) {
    modalError.value = exc instanceof Error ? exc.message : String(exc)
  } finally {
    modalBusy.value = false
  }
}

async function handleDeleteFolder(payload: {
  folderId: number
  deleteFiles: boolean
  recursive: boolean
}) {
  modalBusy.value = true
  modalError.value = ''
  try {
    const result = await api.deleteFolder(payload.folderId, {
      deleteFiles: payload.deleteFiles,
      recursive: payload.recursive,
    })
    folderModalState.value = null
    if (activeFolderId.value != null && result.deleted_ids.includes(activeFolderId.value)) {
      activeFolderId.value = null
      activeGameId.value = null
      activeGame.value = null
      activePlayerId.value = null
      replays.value = []
      pause()
      closeVoice()
    }
    await refreshActiveTree()
    showToast(payload.deleteFiles ? '已删除目录及磁盘文件' : '已从录像库移出目录')
  } catch (exc) {
    modalError.value = exc instanceof Error ? exc.message : String(exc)
  } finally {
    modalBusy.value = false
  }
}

// Replay file action modal handlers
function openEditReplay(replay: FolderReplay) {
  modalError.value = ''
  replayModalState.value = { mode: 'edit', replay }
}

function openDeleteReplay(replay: FolderReplay) {
  modalError.value = ''
  replayModalState.value = { mode: 'delete', replay }
}

function closeReplayModal() {
  if (modalBusy.value) return
  replayModalState.value = null
  modalError.value = ''
}

async function handleEditReplay(payload: {
  gameId: number
  file_name: string
  folder_id: number
}) {
  modalBusy.value = true
  modalError.value = ''
  try {
    const current = replayModalState.value?.replay
    if (current && current.is_analyzed === false && current.file_path) {
      const targetFolder = folders.value.find((f) => f.id === payload.folder_id)
      await api.organizeFile({
        path: current.file_path,
        folder_id: targetFolder ? targetFolder.id : null,
        target_path: targetFolder?.path,
        file_action: 'move',
        new_name: payload.file_name,
      })
      replayModalState.value = null
      await refreshActiveTree()
      showToast(`已更新为 ${payload.file_name}`)
      return
    }
    const updated = await api.updateGame(payload.gameId, {
      file_name: payload.file_name,
      folder_id: payload.folder_id,
    })
    replayModalState.value = null
    await refreshActiveTree()
    showToast(`已更新为 ${updated.file_name}`)
  } catch (exc) {
    modalError.value = exc instanceof Error ? exc.message : String(exc)
  } finally {
    modalBusy.value = false
  }
}

async function handleDeleteReplay(payload: { gameId: number; deleteFile: boolean }) {
  modalBusy.value = true
  modalError.value = ''
  try {
    const current = replayModalState.value?.replay
    if (current && current.is_analyzed === false && current.file_path) {
      if (payload.deleteFile) {
        await api.deleteFile(current.file_path)
      }
      replayModalState.value = null
      await refreshActiveTree()
      showToast(payload.deleteFile ? '已删除磁盘录像文件' : '浅扫描记录无需移出库')
      return
    }
    await api.deleteGame(payload.gameId, payload.deleteFile)
    replayModalState.value = null
    await refreshActiveTree()
    showToast(payload.deleteFile ? '已删除录像及磁盘文件' : '已移出录像库')
  } catch (exc) {
    modalError.value = exc instanceof Error ? exc.message : String(exc)
  } finally {
    modalBusy.value = false
  }
}

async function revealReplay(replay: FolderReplay) {
  try {
    if (replay.is_analyzed === false && replay.file_path) {
      await api.revealPath(replay.file_path)
    } else if (replay.game_id) {
      await api.revealGame(replay.game_id)
    } else if (replay.file_path) {
      await api.revealPath(replay.file_path)
    }
  } catch (exc) {
    showToast(exc instanceof Error ? exc.message : String(exc), 'err')
  }
}

// Drag replay from library onto a sidebar disk folder to move it
function onDiskDragOver(event: DragEvent, node: DiskTreeNode) {
  if (
    draggingReplay.value ||
    event.dataTransfer?.types.includes('application/x-sc2-file-path') ||
    event.dataTransfer?.types.includes('application/x-sc2-game-id')
  ) {
    dragOverDiskPath.value = node.path
    if (event.dataTransfer) event.dataTransfer.dropEffect = 'move'
  }
}

function onDiskDragLeave(node: DiskTreeNode) {
  if (isSamePathKey(dragOverDiskPath.value, node.path)) dragOverDiskPath.value = null
}

function onDragReplayEnd() {
  draggingReplay.value = null
  dragOverDiskPath.value = null
}

async function onDiskDrop(event: DragEvent, node: DiskTreeNode) {
  const replay = draggingReplay.value
  const rawFilePath = event.dataTransfer?.getData('application/x-sc2-file-path') || replay?.file_path || ''
  const rawGameId = event.dataTransfer?.getData('application/x-sc2-game-id')
  const gameId = rawGameId ? Number(rawGameId) : replay?.game_id
  draggingReplay.value = null
  dragOverDiskPath.value = null

  if (!rawFilePath && !gameId) return
  if (rawFilePath && isSamePathKey(rawFilePath.replace(/[\\/][^\\/]+$/, ''), node.path)) return

  try {
    if (gameId && replay?.is_analyzed !== false) {
      let targetFolderId = node.db_folder_id
      if (targetFolderId == null) {
        const ensured = await api.createFolder({ path: node.path })
        targetFolderId = ensured.id
      }
      await api.updateGame(gameId, { folder_id: targetFolderId })
    } else if (rawFilePath) {
      await api.organizeFile({
        path: rawFilePath,
        target_path: node.path,
        file_action: 'move',
      })
    }
    await refreshActiveTree()
    showToast(`已移动到「${node.name}」`)
  } catch (exc) {
    showToast(exc instanceof Error ? exc.message : String(exc), 'err')
  }
}

async function chooseFolder() {
  try {
    const selected = await pickDirectory()
    if (selected) {
      importPath.value = selected
      localStorage.setItem('sc2-inbox-dir', selected)
    }
  } catch (exc) {
    error.value = exc instanceof Error ? exc.message : String(exc)
  }
}

function buildOverlayState(): OverlayState {
  return {
    gameId: activeGameId.value,
    playerId: activePlayerId.value,
    playerName: selectedPlayer.value?.name || '',
    mapName: activeGame.value?.game.map_name || '',
    race: race.value,
    time: time.value,
    duration: duration.value,
    countMode: countMode.value,
    opacity: overlayOpacity.value,
    english: english.value,
    includeWorkers: voiceIncludeWorkers.value,
  }
}

function savedAnchor(key: string, fallback: OverlayAnchor): OverlayAnchor {
  const value = localStorage.getItem(key) as OverlayAnchor | null
  const allowed: OverlayAnchor[] = [
    'top-left',
    'top-center',
    'top-right',
    'bottom-left',
    'bottom-right',
  ]
  return value && allowed.includes(value) ? value : fallback
}

function scheduleOverlaySync(immediate = false) {
  if (!isDesktop || !overlayEnabled.value) return
  if (immediate) {
    if (overlaySyncTimer) {
      clearTimeout(overlaySyncTimer)
      overlaySyncTimer = null
    }
    void emitOverlayState(buildOverlayState())
    return
  }
  if (overlaySyncTimer) return
  overlaySyncTimer = window.setTimeout(() => {
    overlaySyncTimer = null
    void emitOverlayState(buildOverlayState())
  }, 100)
}

async function toggleOverlay() {
  if (!isDesktop) {
    overlayError.value = 'Overlay 需要在 Tauri 桌面端运行'
    return
  }
  overlayError.value = ''
  try {
    if (overlayEnabled.value) {
      await hideOverlayWindow()
      overlayEnabled.value = false
      closeVoice()
      return
    }
    monitors.value = await listMonitors()
    await openOverlayWindow(overlayAnchor.value, overlayMonitor.value)
    overlayEnabled.value = true
    scheduleOverlaySync(true)
    enableVoice(true)
  } catch (exc) {
    overlayError.value = exc instanceof Error ? exc.message : String(exc)
  }
}

function refreshVoiceSteps() {
  const player = selectedPlayer.value
  if (!player) return

  const orders = timeline.value
    .filter((event) => {
      if (event.player_id !== player.id || event.kind !== 'order') {
        return false
      }
      if (!voiceIncludeWorkers.value && event.is_worker) {
        return false
      }
      const item = resolveItem(event.name)
      if (AUTO_SPAWNED_UNITS.has(event.name)) return false
      if (item && AUTO_SPAWNED_UNITS.has(item.key)) return false
      return true
    })
    .sort((a, b) => a.t_sec - b.t_sec)

  const mergeWindow = 4
  const groups: {
    key: string
    name: string
    time: number
    lastTime: number
    count: number
  }[] = []
  const latest = new Map<string, (typeof groups)[number]>()

  for (const event of orders) {
    const item = resolveItem(event.name)
    const key = item?.key || event.name
    const name = displayName(item, event.name)
    const previous = latest.get(key)
    if (previous && event.t_sec - previous.lastTime <= mergeWindow) {
      previous.count += 1
      previous.lastTime = event.t_sec
      continue
    }
    const group = { key, name, time: event.t_sec, lastTime: event.t_sec, count: 1 }
    groups.push(group)
    latest.set(key, group)
  }

  const items = groups.map((group) => ({
    time: group.time,
    text: group.count > 1 ? `${group.name} ×${group.count}` : group.name,
    speech:
      group.count > 1
        ? english.value
          ? `${group.count} ${group.name}`
          : `${group.name} ${group.count}个`
        : group.name,
  }))
  loadDisplaySteps(items)
}

function syncVoiceToTimeline(speak = playing.value) {
  voiceSync(time.value * SC2_FASTER_REAL_FACTOR, { speak })
}

function enableVoice(autoplay = false) {
  if (!selectedPlayer.value) return
  refreshVoiceSteps()
  voiceStart()
  if (autoplay) syncVoiceToTimeline(playing.value)
}

function closeVoice() {
  voiceStop()
}

async function startImport() {
  const path = importPath.value.trim()
  if (!path || importing.value) return
  importing.value = true
  error.value = ''
  try {
    importJob.value = await api.createImport(path, importMode.value)
    pollImport(importJob.value.id)
  } catch (exc) {
    importing.value = false
    error.value = exc instanceof Error ? exc.message : String(exc)
  }
}

function pollImport(jobId: string) {
  if (importTimer) clearTimeout(importTimer)
  importTimer = setTimeout(async () => {
    try {
      const job = await api.importJob(jobId)
      importJob.value = job
      if (job.status === 'done' || job.status === 'failed') {
        importing.value = false
        await refreshActiveTree()
      } else {
        pollImport(jobId)
      }
    } catch (exc) {
      importing.value = false
      error.value = exc instanceof Error ? exc.message : String(exc)
    }
  }, 700)
}
</script>

<style scoped>
.analysis-root {
  position: relative;
  display: flex;
  height: 100%;
  min-height: 0;
  background: #050811;
  color: #dce8f8;
  font-family: 'Noto Sans SC', 'Segoe UI', sans-serif;
}

.sidebar {
  width: 310px;
  flex: none;
  display: flex;
  flex-direction: column;
  min-height: 0;
  overflow: hidden;
  border-right: 1px solid #142238;
  background:
    linear-gradient(180deg, rgba(17, 31, 53, 0.9), rgba(5, 9, 17, 0.98)),
    #070b14;
  transition: width 180ms ease;
}

.sidebar.collapsed {
  width: 0;
  border-right: 0;
}

.sidebar-inner {
  display: flex;
  flex-direction: column;
  flex: 1;
  width: 310px;
  min-height: 0;
}

.sidebar-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 8px 10px 8px 14px;
  border-bottom: 1px solid #101d2f;
  color: #6f89ad;
  font-size: 10px;
  letter-spacing: 0.18em;
  text-transform: uppercase;
  cursor: pointer;
  user-select: none;
}

.sidebar-bar:hover {
  color: #a8c2e0;
}

.sidebar-bar-title {
  overflow: hidden;
  white-space: nowrap;
}

.collapse-button {
  flex: none;
  height: 22px;
  line-height: 1;
}

.collapse-button:hover {
  color: #dbe9fb;
  border-color: #2f6caf;
}

.sidebar-expand {
  position: absolute;
  left: 0;
  top: 50%;
  z-index: 6;
  width: 16px;
  height: 64px;
  padding: 0;
  transform: translateY(-50%);
  border: 1px solid #1d3352;
  border-left: 0;
  border-radius: 0 8px 8px 0;
  background: rgba(11, 20, 36, 0.94);
  color: #7fa8d8;
  font-size: 12px;
  cursor: pointer;
}

.sidebar-expand:hover {
  color: #eaf4ff;
  border-color: #2f6caf;
  background: #0e1d30;
}

.sidebar-section {
  padding: 14px 14px 10px;
  border-bottom: 1px solid #101d2f;
  min-height: 0;
}

.games-section {
  flex: 1;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}

.section-heading {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 8px;
  color: #8ca6c8;
  font-size: 11px;
  letter-spacing: 0.12em;
  text-transform: uppercase;
}

.muted {
  color: #4e6888;
}

.icon-button,
.ghost-button {
  border: 1px solid #1d3352;
  background: transparent;
  color: #8ca6c8;
  border-radius: 6px;
  cursor: pointer;
}

.icon-button {
  width: 24px;
  height: 24px;
}

.account-section {
  flex: none;
  padding: 11px 12px;
}

.account-picker {
  position: relative;
}

.account-trigger {
  width: 100%;
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 7px 9px;
  border: 1px solid #24466f;
  border-radius: 8px;
  background: linear-gradient(180deg, #0b182a, #07101d);
  color: #e4f1ff;
  text-align: left;
  cursor: pointer;
  transition: border-color 140ms ease, background 140ms ease;
}

.account-trigger:hover,
.account-trigger.open {
  border-color: #4f9cf9;
  background: #0e1e33;
}

.acc-region-badge {
  flex: none;
  padding: 2px 6px;
  border-radius: 4px;
  font-size: 10px;
  font-weight: 700;
  background: #1b2f48;
  color: #b7cde6;
}

.acc-region-badge.reg-cn {
  background: rgba(235, 97, 97, 0.22);
  color: #ff9c9c;
}

.acc-region-badge.reg-us {
  background: rgba(116, 192, 252, 0.2);
  color: #82c8ff;
}

.acc-region-badge.reg-eu {
  background: rgba(105, 219, 124, 0.2);
  color: #7ee390;
}

.acc-region-badge.reg-kr {
  background: rgba(177, 151, 252, 0.22);
  color: #c5adff;
}

.acc-region-badge.reg-ptr {
  background: rgba(255, 192, 120, 0.2);
  color: #ffc078;
}

.acc-trigger-info {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 1px;
}

.acc-trigger-name {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 12px;
  font-weight: 700;
  color: #eef6ff;
}

.acc-trigger-id {
  font-size: 10px;
  color: #6f8cad;
  font-variant-numeric: tabular-nums;
}

.acc-pending-pill {
  flex: none;
  min-width: 18px;
  height: 18px;
  padding: 0 5px;
  display: grid;
  place-items: center;
  border-radius: 999px;
  background: rgba(88, 166, 255, 0.24);
  color: #9ecbff;
  font-size: 10px;
  font-weight: 700;
}

.acc-caret {
  flex: none;
  color: #6b88ab;
  font-size: 10px;
}

.account-menu {
  position: absolute;
  top: calc(100% + 5px);
  left: 0;
  right: 0;
  z-index: 40;
  max-height: 360px;
  overflow: auto;
  padding: 5px;
  border: 1px solid #2a5382;
  border-radius: 9px;
  background: #081220;
  box-shadow: 0 18px 44px rgba(0, 0, 0, 0.65);
  scrollbar-width: thin;
  scrollbar-color: #31527a transparent;
}

.account-option {
  display: flex;
  align-items: center;
  gap: 7px;
  padding: 6px 7px;
  border-radius: 6px;
  cursor: pointer;
}

.account-option:hover {
  background: #10233b;
}

.account-option.active {
  background: rgba(47, 108, 175, 0.28);
  outline: 1px solid rgba(88, 166, 255, 0.45);
}

.acc-option-main {
  flex: 1;
  min-width: 0;
}

.acc-option-name {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 12px;
  font-weight: 600;
  color: #e4f1ff;
}

.acc-option-sub {
  display: flex;
  gap: 5px;
  font-size: 10px;
  color: #6886a8;
}

.acc-alias-btn {
  flex: none;
  width: 20px;
  height: 20px;
  padding: 0;
  border: 0;
  border-radius: 4px;
  background: transparent;
  color: #6a88aa;
  font-size: 11px;
  cursor: pointer;
  opacity: 0;
}

.account-option:hover .acc-alias-btn,
.account-option.active .acc-alias-btn {
  opacity: 1;
}

.acc-alias-btn:hover {
  background: #1b385c;
  color: #fff;
}

.acc-alias-input {
  width: 100%;
  height: 24px;
  padding: 0 6px;
  border: 1px solid #3d7fc4;
  border-radius: 4px;
  background: #040912;
  color: #eef6ff;
  font-size: 11px;
  outline: none;
}

.account-empty-toggle {
  width: 100%;
  margin-top: 4px;
  padding: 5px;
  border: 0;
  border-top: 1px solid #152840;
  background: transparent;
  color: #6d89aa;
  font-size: 10px;
  cursor: pointer;
}

.account-empty-toggle:hover {
  color: #b7d6fa;
}

.scan-status-strip {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-top: 7px;
  padding: 5px 8px;
  border-radius: 6px;
  background: rgba(11, 22, 39, 0.72);
  border: 1px solid #152942;
  color: #7d99ba;
  font-size: 10px;
  line-height: 1.3;
}

.scan-dot {
  flex: none;
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: #5c7a9c;
}

.scan-status-strip.busy {
  border-color: #2b598a;
  color: #9ecbff;
}

.scan-status-strip.busy .scan-dot {
  background: #58a6ff;
  animation: status-pulse 1s ease-in-out infinite;
}

.scan-status-strip.ok .scan-dot {
  background: #69db7c;
}

.scan-status-strip.err {
  border-color: rgba(224, 92, 92, 0.5);
  background: rgba(88, 28, 28, 0.35);
  color: #ffaaaa;
}

.scan-status-strip.err .scan-dot {
  background: #ff6b6b;
}

.scan-text {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.stale-warning {
  margin-top: 6px;
  padding: 6px 8px;
  border: 1px solid rgba(210, 153, 34, 0.5);
  border-radius: 6px;
  background: rgba(210, 153, 34, 0.14);
  color: #ffd37a;
  font-size: 10px;
  line-height: 1.4;
}

.stale-warning code {
  color: #fff0c2;
}

.folder-glyph.root {
  color: #e6b850;
}

.folder-count.pending {
  padding: 0 5px;
  border-radius: 999px;
  background: rgba(88, 166, 255, 0.22);
  color: #8cc4ff;
  font-weight: 700;
}

.folder-count.analyzed {
  color: #69db7c;
}

.folders-section {
  flex: 1;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}

.heading-actions {
  display: flex;
  gap: 4px;
}

.folder-list {
  display: flex;
  flex-direction: column;
  gap: 2px;
  flex: 1;
  min-height: 0;
  overflow: auto;
  scrollbar-width: thin;
  scrollbar-color: #31527a transparent;
}

.folder-row,
.game-row {
  width: 100%;
  border: 1px solid transparent;
  background: transparent;
  color: #c6d6ea;
  text-align: left;
  cursor: pointer;
  border-radius: 7px;
}

.folder-row {
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 6px 6px 6px 8px;
  font-size: 12px;
  transition: background 120ms ease, border-color 120ms ease;
}

.folder-row:hover,
.game-row:hover {
  background: #0d1929;
}

.folder-row.active,
.game-row.active {
  border-color: #2f6caf;
  background: linear-gradient(90deg, rgba(47, 108, 175, 0.22), rgba(47, 108, 175, 0.06));
}

.folder-row.drop-target {
  border-color: #58a6ff;
  background: rgba(88, 166, 255, 0.22);
}

.folder-caret {
  flex: none;
  width: 14px;
  height: 16px;
  padding: 0;
  border: 0;
  background: transparent;
  color: #6b88ab;
  font-size: 10px;
  cursor: pointer;
}

.folder-caret:hover {
  color: #dcecff;
}

.folder-caret-spacer {
  flex: none;
  width: 14px;
}

.folder-glyph {
  flex: none;
  color: #5d8ec2;
  font-size: 10px;
}

.folder-name {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.folder-count {
  flex: none;
  min-width: 18px;
  margin-left: auto;
  color: #5f7d9f;
  font-size: 10px;
  text-align: right;
  font-variant-numeric: tabular-nums;
}

.folder-actions {
  display: none;
  align-items: center;
  gap: 1px;
  flex: none;
}

.folder-row:hover .folder-actions,
.folder-row.active .folder-actions {
  display: flex;
}

.folder-row:hover .folder-count,
.folder-row.active .folder-count {
  display: none;
}

.folder-action {
  width: 18px;
  height: 18px;
  padding: 0;
  border: 0;
  border-radius: 4px;
  background: transparent;
  color: #6e8bad;
  font-size: 11px;
  line-height: 1;
  cursor: pointer;
}

.folder-action:hover {
  background: #173456;
  color: #eef6ff;
}

.folder-action.danger:hover {
  background: rgba(248, 81, 73, 0.22);
  color: #ff8c8c;
}

.os-drop-overlay {
  position: fixed;
  inset: 0;
  z-index: 80;
  display: grid;
  place-items: center;
  background: rgba(5, 13, 28, 0.72);
  backdrop-filter: blur(4px);
  pointer-events: none;
}

.os-drop-card {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;
  padding: 36px 56px;
  border: 2px dashed #58a6ff;
  border-radius: 16px;
  background: rgba(14, 34, 62, 0.92);
  box-shadow: 0 20px 60px rgba(0, 0, 0, 0.55);
}

.os-drop-icon {
  display: grid;
  place-items: center;
  width: 44px;
  height: 44px;
  border-radius: 12px;
  background: rgba(88, 166, 255, 0.2);
  color: #8cc4ff;
  font-size: 26px;
  font-weight: 700;
}

.os-drop-title {
  color: #eef6ff;
  font-size: 16px;
  font-weight: 700;
}

.os-drop-sub {
  color: #89a9cc;
  font-size: 12px;
}

.toast-banner {
  position: fixed;
  right: 20px;
  bottom: 20px;
  z-index: 95;
  padding: 9px 14px;
  border-radius: 8px;
  border: 1px solid #2b598a;
  background: rgba(12, 32, 56, 0.95);
  color: #e6f2ff;
  font-size: 12px;
  box-shadow: 0 10px 30px rgba(0, 0, 0, 0.5);
}

.toast-banner.err {
  border-color: #b84242;
  background: rgba(68, 22, 22, 0.95);
  color: #ffd0d0;
}

.import-section {
  display: flex;
  flex-direction: column;
  gap: 7px;
}

.import-buttons {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.file-button {
  padding: 7px 10px;
  font-size: 11px;
}

.import-hint {
  color: #4f6b8c;
  font-size: 10px;
  line-height: 1.4;
}

.import-mode-row {
  display: flex;
  align-items: center;
  gap: 8px;
  color: #6f89ad;
  font-size: 10px;
}

.import-mode-row select {
  flex: 1;
  min-width: 0;
  padding: 5px 6px;
  border: 1px solid #1d3352;
  border-radius: 6px;
  background: #070d18;
  color: #9fb8d8;
  font-size: 11px;
  outline: none;
}

.path-input {
  width: 100%;
  box-sizing: border-box;
  padding: 8px 9px;
  border-radius: 7px;
  border: 1px solid #1d3352;
  background: #070d18;
  color: #cfe0f4;
  font-size: 11px;
  outline: none;
}

.path-input:focus {
  border-color: #2f6caf;
}

.primary-button {
  padding: 8px 10px;
  border: 1px solid #2f6caf;
  border-radius: 7px;
  background: linear-gradient(180deg, #1f5da5, #174477);
  color: #eaf4ff;
  font-size: 12px;
  cursor: pointer;
}

.primary-button:disabled {
  opacity: 0.45;
  cursor: default;
}

.import-status {
  padding: 7px 8px;
  border: 1px solid #162a45;
  border-radius: 7px;
  background: #070d18;
  font-size: 10px;
  color: #8ca6c8;
}

.import-line,
.import-meta {
  display: flex;
  justify-content: space-between;
}

.import-meta {
  margin-top: 4px;
  color: #5f7d9f;
}

.progress-track {
  height: 4px;
  margin-top: 6px;
  border-radius: 2px;
  background: #122138;
  overflow: hidden;
}

.progress-fill {
  height: 100%;
  background: linear-gradient(90deg, #2f7fe0, #63b3ff);
  transition: width 0.25s ease;
}

.error-text {
  color: #ff7d7d;
  font-size: 11px;
  word-break: break-word;
}

.backend-status {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 22px;
  border-bottom: 1px solid #101d2f;
  color: #8fb7df;
  font-size: 12px;
  background: #0a1524;
}

.status-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: #63b3ff;
  animation: status-pulse 1.1s ease-in-out infinite;
}

@keyframes status-pulse {
  0%,
  100% {
    opacity: 0.25;
  }
  50% {
    opacity: 1;
  }
}

.game-list {
  display: flex;
  flex-direction: column;
  gap: 3px;
  overflow: auto;
  min-height: 0;
}

.game-row {
  display: flex;
  flex-direction: column;
  gap: 1px;
  padding: 7px 9px;
  font-size: 12px;
}

.game-map {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.game-players {
  color: #7f99bb;
  font-size: 11px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.empty-hint {
  padding: 6px 2px;
  color: #4f6b8c;
  font-size: 11px;
}

.main-panel {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  min-height: 0;
}

.game-header {
  display: flex;
  align-items: center;
  gap: 10px;
  min-height: 48px;
  padding: 7px 22px;
  overflow: hidden;
  border-bottom: 1px solid #101d2f;
  background: rgba(7, 12, 22, 0.9);
  white-space: nowrap;
}

.back-button {
  flex: none;
  padding: 4px 9px;
  border: 1px solid #1d3352;
  border-radius: 6px;
  background: #080f1c;
  color: #7f9ab9;
  font-size: 11px;
  cursor: pointer;
}

.back-button:hover {
  border-color: #3d7fc4;
  color: #e8f4ff;
}

.header-folder {
  flex: 0 1 auto;
  max-width: 120px;
  overflow: hidden;
  color: #5f7d9f;
  font-size: 10px;
  letter-spacing: 0.08em;
  text-overflow: ellipsis;
  text-transform: uppercase;
}

.header-map {
  flex: 0 1 auto;
  min-width: 0;
  max-width: 260px;
  margin: 0;
  overflow: hidden;
  font-size: 18px;
  line-height: 1.2;
  text-overflow: ellipsis;
  background: linear-gradient(90deg, #dcecff, #7fb9ff);
  -webkit-background-clip: text;
  background-clip: text;
  -webkit-text-fill-color: transparent;
}

.player-tabs {
  display: flex;
  flex: none;
  align-items: center;
  gap: 5px;
  min-width: 0;
}

.versus {
  flex: none;
  color: #55708f;
  font-size: 9px;
  font-weight: 700;
  letter-spacing: 0.08em;
  text-transform: uppercase;
}

.player-tab {
  display: flex;
  align-items: center;
  gap: 6px;
  max-width: 260px;
  min-width: 0;
  padding: 4px 8px;
  border: 1px solid transparent;
  border-radius: 6px;
  background: transparent;
  color: #8fa9c7;
  font-size: 12px;
  cursor: pointer;
}

.player-tab:hover {
  border-color: #1d3352;
  background: #0c1728;
  color: #dbe9fb;
}

.player-tab.active {
  border-color: #3d7fc4;
  background: #0e1d30;
  color: #e8f3ff;
  box-shadow: 0 0 10px rgba(61, 127, 196, 0.2);
}

.player-tab-name {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.player-tab.winner .crown {
  color: #e5bd5f;
}

.header-metrics {
  display: flex;
  flex: none;
  align-items: center;
  gap: 10px;
  margin-left: auto;
}

.split-switch {
  display: flex;
  flex: none;
  align-items: center;
  gap: 6px;
  padding: 3px 8px 3px 4px;
  border: 1px solid #1d3352;
  border-radius: 6px;
  background: #080f1c;
  color: #6f89ad;
  font-size: 10px;
  cursor: pointer;
}

.split-switch:hover {
  border-color: #2f5f96;
  color: #b8d2ef;
}

.split-switch.active {
  border-color: #3d7fc4;
  background: #102540;
  color: #d8ebff;
}

.split-switch-track {
  position: relative;
  display: block;
  width: 26px;
  height: 14px;
  border-radius: 999px;
  background: #16263d;
  transition: background 160ms ease;
}

.split-switch-knob {
  position: absolute;
  top: 2px;
  left: 2px;
  width: 10px;
  height: 10px;
  border-radius: 50%;
  background: #6f89ad;
  transition: transform 160ms ease, background 160ms ease;
}

.split-switch.active .split-switch-track {
  background: #245a94;
}

.split-switch.active .split-switch-knob {
  transform: translateX(12px);
  background: #eaf4ff;
}

@media (max-width: 1250px) {
  .header-folder {
    display: none;
  }
}

@media (max-width: 1100px) {
  .header-map {
    max-width: 150px;
  }
}

.voice-toggle {
  padding: 7px 10px;
  border: 1px solid #1d3352;
  border-radius: 8px;
  background: #080f1c;
  color: #8ca6c8;
  font-size: 11px;
  cursor: pointer;
}

.voice-toggle.active {
  border-color: #a855f7;
  background: rgba(168, 85, 247, 0.16);
  color: #d8b4fe;
}

.race-icon {
  display: grid;
  flex: none;
  width: 18px;
  height: 18px;
  place-items: center;
  border-radius: 4px;
  background: #6f89ad;
  color: #07101c;
  font-size: 9px;
  font-weight: 800;
  line-height: 1;
}

.race-icon.p {
  background: #69db7c;
  box-shadow: 0 0 7px rgba(105, 219, 124, 0.5);
}

.race-icon.t {
  background: #74c0fc;
  box-shadow: 0 0 7px rgba(116, 192, 252, 0.5);
}

.race-icon.z {
  background: #b197fc;
  box-shadow: 0 0 7px rgba(177, 151, 252, 0.5);
}

.tree-toolbar {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  padding: 8px 22px;
  border-bottom: 1px solid #0e1a2b;
  background: rgba(6, 11, 20, 0.65);
}

.toolbar-actions {
  display: flex;
  align-items: center;
  gap: 12px;
}

.segmented {
  display: flex;
  border: 1px solid #1d3352;
  border-radius: 7px;
  overflow: hidden;
}

.segmented button,
.speed-group button {
  padding: 4px 9px;
  border: none;
  background: transparent;
  color: #6f89ad;
  font-size: 11px;
  cursor: pointer;
}

.segmented button.active,
.speed-group button.active {
  background: #173a61;
  color: #d9ecff;
}

.tree-stage {
  flex: 1;
  min-height: 0;
  overflow: hidden;
  display: flex;
}

.tree-stage.split {
  gap: 1px;
  background: #0a1422;
}

.timeline-bar {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 11px 22px;
  border-top: 1px solid #16263d;
  background: rgba(6, 11, 20, 0.96);
}

.play-button {
  min-width: 64px;
  padding: 7px 12px;
  border: 1px solid #2f6caf;
  border-radius: 7px;
  background: linear-gradient(180deg, #1f5da5, #174477);
  color: #eaf4ff;
  font-size: 12px;
  cursor: pointer;
}

.ghost-button {
  padding: 6px 10px;
  font-size: 11px;
}

.timeline-slider {
  flex: 1;
  accent-color: #4b9bf0;
  cursor: pointer;
}

.speed-group {
  display: flex;
  border: 1px solid #1d3352;
  border-radius: 7px;
  overflow: hidden;
}

.timeline-time {
  min-width: 104px;
  color: #8ca6c8;
  font-family: 'JetBrains Mono', Consolas, monospace;
  font-size: 11px;
  text-align: right;
}

.playback-controls {
  display: flex;
  align-items: center;
  gap: 6px;
}

.transport-button {
  display: inline-flex;
  flex: none;
  align-items: center;
  justify-content: center;
  width: 30px;
  height: 30px;
  padding: 0;
  border: 1px solid #1d3352;
  border-radius: 7px;
  background: transparent;
  color: #8ca6c8;
  cursor: pointer;
}

.transport-button:hover {
  border-color: #2f5f96;
  color: #dbe9fb;
}

.transport-button.active {
  border-color: #3d7fc4;
  background: #173a61;
  color: #d9ecff;
  box-shadow: 0 0 10px rgba(61, 127, 196, 0.25);
}

.transport-button svg {
  width: 15px;
  height: 15px;
  fill: currentColor;
}

.path-row {
  display: flex;
  gap: 6px;
}

.path-row .path-input {
  flex: 1;
  min-width: 0;
}

.choose-button {
  flex: none;
  padding: 0 9px;
  font-size: 11px;
}

.overlay-controls {
  display: flex;
  align-items: center;
  gap: 7px;
}

.overlay-button {
  padding: 4px 9px;
  border: 1px solid #1d3352;
  border-radius: 7px;
  background: transparent;
  color: #7893b5;
  font-size: 11px;
  cursor: pointer;
}

.overlay-button.active {
  border-color: #3d7fc4;
  background: #173a61;
  color: #d9ecff;
  box-shadow: 0 0 10px rgba(61, 127, 196, 0.25);
}

.overlay-settings-picker {
  position: relative;
}

.overlay-settings-button {
  padding: 4px 9px;
  border: 1px solid #1d3352;
  border-radius: 7px;
  background: transparent;
  color: #7893b5;
  font-size: 11px;
  cursor: pointer;
}

.overlay-settings-button:hover,
.overlay-settings-button.active {
  border-color: #3d7fc4;
  color: #d9ecff;
}

.overlay-settings-panel {
  position: absolute;
  top: auto;
  bottom: calc(100% + 8px);
  right: 0;
  z-index: 50;
  width: 270px;
  padding: 8px 10px;
  border: 1px solid #24466f;
  border-radius: 8px;
  background: #08111f;
  box-shadow: 0 16px 40px rgba(0, 0, 0, 0.6);
}

.overlay-setting-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  padding: 6px 0;
  color: #9fb8d8;
  font-size: 10px;
}

.overlay-setting-row + .overlay-setting-row {
  border-top: 1px solid #162a45;
}

.overlay-setting-row > span {
  width: 58px;
  color: #7ca5cf;
}

.overlay-setting-row .segmented {
  flex: 1;
  min-width: 0;
}

.overlay-setting-row .segmented button {
  flex: 1;
  padding: 3px 6px;
  font-size: 10px;
  white-space: nowrap;
}

.overlay-setting-row b {
  margin-left: auto;
  color: #cfe3fa;
  font-family: 'JetBrains Mono', Consolas, monospace;
  font-size: 10px;
}

.overlay-setting-row input[type='range'] {
  width: 100%;
  accent-color: #4b9bf0;
}

.overlay-setting-check {
  margin-left: auto;
  width: 14px;
  height: 14px;
  accent-color: #a855f7;
}

.overlay-setting-row select {
  flex: 1;
  min-width: 0;
  padding: 3px 5px;
  border: 1px solid #1d3352;
  border-radius: 5px;
  background: #070d18;
  color: #9fb8d8;
  font-size: 10px;
  outline: none;
}

.overlay-error-text {
  max-width: 240px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: #ff8c8c;
  font-size: 10px;
}

.empty-main {
  flex: 1;
  display: grid;
  place-content: center;
  text-align: center;
  color: #6f89ad;
  position: relative;
  overflow: hidden;
}

.empty-main h2 {
  margin: 0 0 6px;
  color: #b7cde6;
  font-size: 22px;
}

.empty-main p {
  margin: 0;
  font-size: 13px;
}

.empty-glow {
  position: absolute;
  width: 420px;
  height: 420px;
  left: 50%;
  top: 50%;
  transform: translate(-50%, -50%);
  border-radius: 50%;
  background: radial-gradient(circle, rgba(47, 108, 175, 0.16), transparent 65%);
  pointer-events: none;
}

</style>
