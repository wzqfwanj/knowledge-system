<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { Close, Plus, Top } from "@element-plus/icons-vue";
import { ElMessage } from "element-plus";

/*
 * AI 助手聊天组件 · Element Plus 版
 * - 控件换成 el-input / el-button / el-upload / el-image / el-scrollbar
 * - 默认本地模拟模式，不请求任何接口
 * - 附件：点击 +、粘贴截图、拖拽图片；校验失败用 ElMessage 提示
 */
const props = defineProps({
  /** POST 接口地址；留空即模拟模式 */
  api: { type: String, default: "" },
  /** GET 历史接口，返回 { messages: [...] }；留空则用本地记忆 */
  historyApi: { type: String, default: "" },
  /** 模拟模式下的 localStorage key；留空不保存 */
  storageKey: { type: String, default: "" },
  /** "true" 强制模拟 / "false" 强制真实请求 / 留空按 api 自动判断 */
  mock: { type: String, default: "" },
  title: { type: String, default: "AI 助手" },
  welcome: {
    type: String,
    default: "你好，我是 AI 助手模板。可以发文字，也可以粘贴截图；当前是本地模拟回复。",
  },
  /** 快捷问法：字符串或 { label, prompt } */
  suggestions: {
    type: Array,
    default: () => [
      { label: "你能做什么", prompt: "你能做什么？" },
      { label: "帮我总结", prompt: "帮我总结一下这段话" },
      { label: "换种说法", prompt: "换一种说法" },
    ],
  },
  placeholder: { type: String, default: "输入消息…（可粘贴截图）" },
  /** 底部说明；默认为空、不渲染 */
  note: { type: String, default: "" },
});

// 宿主页面用：收到 AI 回复后刷新自己的数据（例如知识树）
const emit = defineEmits(["replied"]);

const MAX_IMAGE = 10 * 1024 * 1024;
const MAX_FILE = 30 * 1024 * 1024;
const MAX_ATTACHMENTS = 6;
const HISTORY_LIMIT = 12;
const STORE_LIMIT = 100;

const KIND_EXT = {
  pdf: "doc", docx: "doc", txt: "doc", md: "doc", markdown: "doc",
  mp3: "audio", wav: "audio", m4a: "audio", ogg: "audio", aac: "audio", flac: "audio", opus: "audio",
  mp4: "video", mov: "video", webm: "video", mkv: "video", m4v: "video",
};
const KIND_LABEL = { doc: "文档", audio: "音频", video: "视频", image: "图片" };
const ACCEPT = "image/*,.pdf,.docx,.txt,.md,.mp3,.wav,.m4a,.ogg,.aac,.flac,.opus,.mp4,.mov,.webm,.mkv,.m4v";

const apiUrl = computed(() => props.api.trim());
const historyUrl = computed(() => props.historyApi.trim());
const mockMode = computed(
  () => props.mock === "true" || (props.mock !== "false" && !apiUrl.value)
);
const useLocalMemory = computed(
  () => !historyUrl.value && !!props.storageKey.trim() && mockMode.value
);

const scrollbarRef = ref(null);
const inputRef = ref(null);
const uploadRef = ref(null);

const text = ref("");
const busy = ref(false);
/** organize = 整理入库；ask = 基于知识库提问 */
const mode = ref("organize");
const attachments = ref([]);
let seq = 0;
let attachSeq = 0;

const messages = ref([
  { id: ++seq, role: "assistant", content: props.welcome, changes: [], error: false },
]);

/** 有内容（文字或附件）时按钮点亮；发送过程中也保持点亮，避免点下去瞬间变暗闪一下 */
const sendLit = computed(
  () => busy.value || !!text.value.trim() || attachments.value.length > 0
);

const quickAsks = computed(() =>
  (props.suggestions || [])
    .map((item) => {
      if (typeof item === "string") {
        return { label: item, prompt: item };
      }
      if (!item || !item.label) {
        return null;
      }
      return { label: String(item.label), prompt: String(item.prompt || item.label) };
    })
    .filter(Boolean)
);

/* ---------- 渲染辅助 ---------- */

function safeHref(href) {
  const value = String(href || "").trim();
  // 允许 / 开头的站内路径，但排除 // 协议相对地址
  return /^(https?:\/\/|\/(?!\/)|\.\/|\.\.\/|#)/i.test(value) ? value : "";
}

function validChanges(changes) {
  return Array.isArray(changes)
    ? changes.filter((change) => change && typeof change === "object" && change.label)
    : [];
}

function hrefOf(change) {
  return safeHref(change && change.href);
}

async function scrollToBottom() {
  await nextTick();
  const bar = scrollbarRef.value;
  if (!bar || !bar.wrapRef) {
    return;
  }
  // 先让 el-scrollbar 重算内容尺寸，再滚到底（新消息、换行、附件都会改变高度）
  if (typeof bar.update === "function") {
    bar.update();
  }
  bar.setScrollTop(bar.wrapRef.scrollHeight);
}

function addMessage(role, content, options = {}) {
  messages.value.push({
    id: ++seq,
    role,
    content: String(content ?? ""),
    changes: validChanges(options.changes),
    error: Boolean(options.error),
  });
  // 新消息一出现就把视图带到最新一条
  scrollToBottom();
}

/* ---------- 历史 ---------- */

function applyStored(list) {
  if (!Array.isArray(list) || !list.length) {
    return;
  }
  const restored = list
    .filter((item) => item && (item.role === "user" || item.role === "assistant"))
    .slice(-STORE_LIMIT)
    .map((item) => ({
      id: ++seq,
      role: item.role,
      content: String(item.content ?? ""),
      changes: validChanges(item.changes),
      error: false,
    }));
  if (restored.length) {
    messages.value = restored;
    scrollToBottom();
  }
}

async function loadHistory() {
  if (historyUrl.value) {
    try {
      const response = await fetch(historyUrl.value, { credentials: "same-origin" });
      const data = response.ok ? await response.json() : { messages: [] };
      applyStored(data.messages);
    } catch {
      /* 加载失败保留初始问候 */
    }
    return;
  }
  if (!useLocalMemory.value) {
    return;
  }
  try {
    const raw = localStorage.getItem(props.storageKey.trim());
    if (raw) {
      applyStored(JSON.parse(raw));
    }
  } catch {
    /* 忽略损坏的本地缓存 */
  }
}

function persist() {
  if (!useLocalMemory.value) {
    return;
  }
  try {
    const plain = messages.value.map(({ role, content, changes }) => ({
      role,
      content,
      changes,
    }));
    localStorage.setItem(props.storageKey.trim(), JSON.stringify(plain));
  } catch {
    /* 隐私模式或存储已满时忽略 */
  }
}

watch(messages, persist, { deep: true });

/* ---------- 附件 ---------- */

function kindOf(file) {
  const type = (file.type || "").toLowerCase();
  if (type.startsWith("image/")) {
    return "image";
  }
  if (type.startsWith("audio/")) {
    return "audio";
  }
  if (type.startsWith("video/")) {
    return "video";
  }
  const ext = (file.name || "").split(".").pop().toLowerCase();
  return KIND_EXT[ext] || (type === "application/pdf" ? "doc" : "");
}

function buildName(file, kind) {
  if (file.name) {
    return file.name;
  }
  const ext = (file.type || "").split("/")[1] || "png";
  return kind === "image" ? `粘贴的截图.${ext}` : `附件.${ext}`;
}

function addFiles(fileList) {
  for (const file of Array.from(fileList || [])) {
    if (attachments.value.length >= MAX_ATTACHMENTS) {
      ElMessage.warning(`一次最多发 ${MAX_ATTACHMENTS} 个附件。`);
      break;
    }
    const kind = kindOf(file);
    if (!kind) {
      ElMessage.warning("支持图片 / PDF / Word / 文本 / 音频 / 视频。");
      continue;
    }
    if (kind === "image" && file.size > MAX_IMAGE) {
      ElMessage.warning("图片不能超过 10MB。");
      continue;
    }
    if (kind !== "image" && file.size > MAX_FILE) {
      ElMessage.warning("文档 / 音频 / 视频不能超过 30MB。");
      continue;
    }
    if (mode.value !== "organize") {
      mode.value = "organize";
    }
    attachments.value.push({
      id: ++attachSeq,
      file,
      name: buildName(file, kind),
      kind,
      url: kind === "image" ? URL.createObjectURL(file) : "",
    });
  }
  focusInput();
}

function removeAttachment(id) {
  const index = attachments.value.findIndex((item) => item.id === id);
  if (index < 0) {
    return;
  }
  const [item] = attachments.value.splice(index, 1);
  if (item.url) {
    URL.revokeObjectURL(item.url);
  }
}

function clearAttachments() {
  for (const item of attachments.value) {
    if (item.url) {
      URL.revokeObjectURL(item.url);
    }
  }
  attachments.value = [];
  if (uploadRef.value) {
    uploadRef.value.clearFiles();
  }
}

function onUploadChange(uploadFile) {
  if (uploadFile && uploadFile.raw) {
    addFiles([uploadFile.raw]);
  }
  nextTick(() => {
    if (uploadRef.value) {
      uploadRef.value.clearFiles();
    }
  });
}

function onDrop(event) {
  const files = event.dataTransfer && event.dataTransfer.files;
  if (files && files.length) {
    addFiles(files);
  }
}

function onPaste(event) {
  const items = event.clipboardData && event.clipboardData.items;
  if (!items) {
    return;
  }
  const files = [];
  for (const item of items) {
    if (item.kind === "file") {
      const file = item.getAsFile();
      if (file) {
        files.push(file);
      }
    }
  }
  if (files.length) {
    event.preventDefault();
    addFiles(files);
  }
}

/* ---------- 输入 ---------- */

function focusInput() {
  nextTick(() => {
    if (inputRef.value) {
      inputRef.value.focus();
    }
  });
}

function onKeydown(event) {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    send();
  }
}

function useSuggestion(item) {
  if (busy.value) {
    return;
  }
  text.value = item.prompt;
  send();
}

/* ---------- 发送 ---------- */

function mockReply(content, files) {
  if (files.length) {
    const kinds = [...new Set(files.map((item) => KIND_LABEL[item.kind] || "附件"))];
    return {
      reply: `收到 ${files.length} 个附件（${kinds.join("、")}）。当前是本地模拟回复，接入接口后会分级整理入库。`,
      changes: [],
    };
  }
  if (content) {
    const echo = content.length > 40 ? `${content.slice(0, 40)}…` : content;
    return {
      reply: `收到「${echo}」。当前是本地模拟回复，接入接口后会返回真实答案。`,
      changes: [],
    };
  }
  return {
    reply: "这是本地模拟回复。",
    changes: [],
  };
}

async function requestReply(content, history, files) {
  if (mockMode.value) {
    await new Promise((resolve) => setTimeout(resolve, 650));
    return mockReply(content, files);
  }
  if (!apiUrl.value) {
    throw new Error("未配置 api 接口地址");
  }

  const payload = new FormData();
  payload.append("message", content);
  payload.append("history", JSON.stringify(history));
  payload.append("mode", mode.value);
  for (const item of files) {
    payload.append("files", item.file, item.name || "attachment");
  }

  const response = await fetch(apiUrl.value, { method: "POST", body: payload });
  let data = {};
  try {
    data = await response.json();
  } catch {
    data = {};
  }
  if (!response.ok) {
    throw new Error(data.error || `请求失败（HTTP ${response.status}）`);
  }
  return data;
}

async function send() {
  if (busy.value) {
    return;
  }
  const content = text.value.trim();
  const files = [...attachments.value];
  if (!content && !files.length) {
    focusInput();
    return;
  }

  const history = messages.value
    .slice(-HISTORY_LIMIT)
    .map(({ role, content: line }) => ({ role, content: line }));

  const summary = content
    || (files.length === 1
      ? `（发送了${KIND_LABEL[files[0].kind] || "附件"}）`
      : `（发送了 ${files.length} 个附件）`);
  addMessage("user", summary);
  text.value = "";
  busy.value = true;

  try {
    const data = await requestReply(content, history, files);
    addMessage("assistant", data.reply || "服务没有返回内容。", { changes: data.changes });
    emit("replied", data);
    clearAttachments();
  } catch (error) {
    addMessage("assistant", `请求失败：${error.message}`, { error: true });
  } finally {
    busy.value = false;
    focusInput();
  }
}

/* ---------- 生命周期 ---------- */

onMounted(() => {
  loadHistory();
});

onBeforeUnmount(() => {
  for (const item of attachments.value) {
    if (item.url) {
      URL.revokeObjectURL(item.url);
    }
  }
});
</script>

<template>
  <aside
    class="ai-panel"
    :aria-label="title"
    @paste="onPaste"
    @dragover.prevent
    @drop.prevent="onDrop"
  >
    <div class="ai-head">
      <h2>{{ title }}</h2>
      <div class="ai-modes" role="tablist" aria-label="AI 模式">
        <button
          type="button"
          class="ai-mode"
          :class="{ 'is-active': mode === 'organize' }"
          role="tab"
          :aria-selected="mode === 'organize'"
          @click="mode = 'organize'"
        >
          整理
        </button>
        <button
          type="button"
          class="ai-mode"
          :class="{ 'is-active': mode === 'ask' }"
          role="tab"
          :aria-selected="mode === 'ask'"
          @click="mode = 'ask'"
        >
          提问
        </button>
      </div>
    </div>

    <el-scrollbar ref="scrollbarRef" class="ai-messages">
      <div class="ai-messages-inner" aria-live="polite">
        <div
          v-for="message in messages"
          :key="message.id"
          class="ai-msg"
          :class="[`ai-msg-${message.role}`, { 'is-error': message.error }]"
        >
          <div class="ai-msg-text">{{ message.content }}</div>
          <div v-if="message.changes.length" class="ai-msg-actions">
            <template v-for="(change, index) in message.changes" :key="index">
              <a v-if="hrefOf(change)" :href="hrefOf(change)" rel="noopener">{{ change.label }}</a>
              <span v-else class="ai-change">{{ change.label }}</span>
            </template>
          </div>
        </div>
      </div>
    </el-scrollbar>

    <div v-if="quickAsks.length" class="ai-suggestions">
      <el-button
        v-for="item in quickAsks"
        :key="item.label"
        round
        size="small"
        @click="useSuggestion(item)"
      >
        {{ item.label }}
      </el-button>
    </div>

    <form class="ai-composer" @submit.prevent="send">
      <div v-if="attachments.length" class="ai-attachments">
        <div v-for="item in attachments" :key="item.id" class="ai-attach">
          <el-image
            v-if="item.kind === 'image'"
            class="ai-attach-thumb"
            :src="item.url"
            fit="cover"
            :preview-src-list="[item.url]"
            :hide-on-click-modal="true"
            preview-teleported
            alt="待发送图片"
          />
          <span v-else class="ai-attach-kind">{{ KIND_LABEL[item.kind] || "附件" }}</span>
          <span class="ai-attach-name">{{ item.name }}</span>
          <el-button
            class="ai-attach-remove"
            :icon="Close"
            circle
            size="small"
            aria-label="移除附件"
            @click="removeAttachment(item.id)"
          />
        </div>
      </div>

      <el-input
        ref="inputRef"
        v-model="text"
        class="ai-input"
        type="textarea"
        :autosize="{ minRows: 1 }"
        resize="none"
        :placeholder="placeholder"
        aria-label="给 AI 发消息"
        @keydown="onKeydown"
      />

      <div class="ai-composer-actions">
        <el-upload
          ref="uploadRef"
          class="ai-upload"
          :auto-upload="false"
          :show-file-list="false"
          :multiple="true"
          :accept="ACCEPT"
          :on-change="onUploadChange"
        >
          <el-button :icon="Plus" circle size="small" aria-label="添加附件" />
        </el-upload>

        <el-button
          class="ai-send"
          type="primary"
          circle
          size="small"
          native-type="submit"
          :icon="Top"
          :loading="busy"
          :disabled="!sendLit"
          aria-label="发送"
        />
      </div>
    </form>

    <p v-if="note" class="ai-note">{{ note }}</p>
  </aside>
</template>

<style scoped>
.ai-panel {
  display: flex;
  flex-direction: column;
  width: 100%;
  height: min(680px, calc(100vh - 150px));
  min-height: 480px;
  padding: 16px;
  border: 1px solid var(--line);
  border-radius: 8px;
  background: var(--bg);
}

.ai-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 10px;
}

.ai-head h2 {
  margin: 0;
  font-size: 13px;
  font-weight: 600;
  letter-spacing: 0.12em;
}

/* 整理 / 提问 */
.ai-modes {
  display: flex;
  flex: none;
  gap: 2px;
  padding: 2px;
  border: 1px solid var(--line);
  border-radius: 6px;
}

.ai-mode {
  padding: 1px 8px;
  border: 0;
  border-radius: 4px;
  background: transparent;
  color: var(--muted);
  font: inherit;
  font-size: 11px;
  line-height: 1.7;
  cursor: pointer;
}

.ai-mode:hover {
  color: var(--fg);
}

.ai-mode.is-active {
  background: var(--hover);
  color: var(--fg);
}

/* el-scrollbar 作为消息区：flex 撑满，内部再排消息 */
.ai-messages {
  flex: 1;
  min-height: 0;
  padding: 2px 4px 6px 2px;
}

.ai-messages-inner {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding-right: 4px;
}

.ai-msg {
  max-width: 94%;
  padding: 8px 10px;
  border: 1px solid var(--line);
  border-radius: 8px;
  font-size: 13px;
  line-height: 1.65;
}

.ai-msg-text {
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}

.ai-msg-assistant {
  align-self: flex-start;
  background: var(--bg);
}

.ai-msg-user {
  align-self: flex-end;
  background: var(--hover);
}

.ai-msg.is-error {
  border-color: var(--fg);
}

.ai-msg-actions {
  display: flex;
  flex-direction: column;
  gap: 4px;
  margin-top: 7px;
  padding-top: 6px;
  border-top: 1px dashed var(--line);
}

.ai-msg-actions a,
.ai-msg-actions .ai-change {
  color: var(--fg);
  font-size: 12px;
  text-decoration: underline;
  text-decoration-color: var(--muted);
  text-underline-offset: 3px;
}

.ai-msg-actions .ai-change {
  color: var(--muted);
  text-decoration: none;
}

.ai-msg-actions a:hover {
  text-decoration-color: var(--fg);
}

.ai-suggestions {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin: 8px 0;
}

.ai-suggestions .el-button {
  height: auto;
  padding: 3px 9px;
  font-size: 11px;
  font-weight: 400;
  color: var(--muted);
}

.ai-suggestions .el-button:hover {
  color: var(--fg);
}

.ai-composer {
  margin-top: auto;
  padding: 8px;
  border: 1px solid var(--line);
  border-radius: 8px;
  background: var(--bg);
}

/* 输入框占满整行，文字/光标从最左开始；+ 与 发送 同一行在输入框内部底部 */
.ai-input {
  display: block;
  width: 100%;
}

.ai-composer-actions {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-top: 4px;
}

/* el-input(textarea) 去边框，融进外边这个框 */
.ai-input :deep(.el-textarea__inner) {
  padding: 2px 2px 8px;
  border: 0;
  background: transparent;
  box-shadow: none;
  color: var(--fg);
  font: inherit;
  font-size: 14px;
  line-height: 1.6;
  /* 高度由 autosize 撑开，不要出内部滚动条 */
  overflow: hidden;
}

.ai-input :deep(.el-textarea__inner:focus) {
  box-shadow: none;
}

/* 聚焦时不要外发光/描边，只留光标 */
.ai-input :deep(.el-textarea__inner:focus-visible) {
  outline: none;
}

.ai-input :deep(.el-textarea__inner::placeholder) {
  color: var(--muted);
}

.ai-upload {
  flex: none;
  display: inline-flex;
}

.ai-upload :deep(.el-upload) {
  display: inline-flex;
}

.ai-upload :deep(.el-button) {
  width: 30px;
  height: 30px;
  border-radius: 50%;
  font-size: 15px;
}

.ai-send {
  flex: none;
  width: 30px;
  height: 30px;
  padding: 0;
  border-radius: 50%;
  font-size: 16px;
}

/* 无内容时：暗灰圆底、浅灰箭头（Element 默认的禁用色偏亮，这里压暗） */
.ai-send.is-disabled:not(.is-loading) {
  background: var(--line);
  border-color: var(--line);
  color: var(--muted);
}

/* 发送中：保持亮色 + 深灰转圈 */
.ai-send.is-loading {
  background: var(--fg);
  border-color: var(--fg);
  color: var(--bg);
}

/* Element 的 loading 会给按钮盖一层半透明黑罩，导致发送瞬间变暗，去掉 */
.ai-send.is-loading::before {
  display: none;
}

.ai-send.is-loading :deep(.el-icon) {
  color: var(--bg);
}

.ai-attachments {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin-bottom: 6px;
}

.ai-attach {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 6px;
  border: 1px solid var(--line);
  border-radius: 6px;
  background: var(--hover);
}

.ai-attach-kind {
  display: inline-flex;
  flex: none;
  align-items: center;
  justify-content: center;
  width: 52px;
  height: 38px;
  border: 1px solid var(--line);
  border-radius: 3px;
  color: var(--muted);
  font-size: 11px;
}

.ai-attach-thumb {
  flex: none;
  width: 52px;
  height: 38px;
  border: 1px solid var(--line);
  border-radius: 3px;
  overflow: hidden;
}

.ai-attach-thumb :deep(img) {
  width: 100%;
  height: 100%;
  object-fit: cover;
}

.ai-attach-name {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  color: var(--muted);
  font-size: 11px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.ai-attach-remove {
  flex: none;
  width: 24px;
  height: 24px;
}

.ai-note {
  margin: 10px 0 0;
  color: var(--muted);
  font-size: 11px;
  line-height: 1.6;
}

@media (max-width: 560px) {
  .ai-panel {
    height: calc(100vh - 150px);
    min-height: 460px;
    padding: 14px;
  }
}
</style>
