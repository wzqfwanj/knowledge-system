<script setup>
import { computed, ref } from "vue";
import { ElMessage, ElMessageBox } from "element-plus";
import { imageUrl, removeNode } from "../api";

const props = defineProps({
  node: { type: Object, default: null },
  loading: { type: Boolean, default: false },
});

const emit = defineEmits(["select", "deleted"]);

const LEVELS = ["初级", "中级", "高级", "顶级"];
const KIND_LABEL = { doc: "文档", audio: "音频", video: "视频", image: "图片", file: "附件" };

const busy = ref(false);

const contentLines = computed(() =>
  (props.node?.content || "")
    .split("\n")
    .map((line) => line.trim())
    .filter(Boolean)
);

const images = computed(() => (props.node?.images || []).map(imageUrl));

const files = computed(() =>
  (props.node?.files || []).map((file) => ({ ...file, href: "./" + file.path }))
);

const links = computed(() =>
  (props.node?.links || []).filter((link) => /^https?:\/\//i.test((link && link.url) || ""))
);

/** 面包屑从领域开始，不显示根节点「知识体系」 */
const crumbs = computed(() => (props.node?.path || []).slice(1));

/** 按 初级 / 中级 / 高级 / 顶级 分组；没有分级的旧数据放「未分级」 */
const levelGroups = computed(() => {
  const groups = LEVELS.map((level) => ({ level, items: [] }));
  const extra = { level: "未分级", items: [] };
  for (const child of props.node?.children || []) {
    const target = groups.find((group) => group.level === child.level);
    if (target) {
      target.items.push(child);
    } else {
      extra.items.push(child);
    }
  }
  return extra.items.length ? [...groups, extra] : groups;
});

function goTo(id) {
  emit("select", id);
}

function kindLabel(kind) {
  return KIND_LABEL[kind] || "附件";
}

async function remove() {
  if (!props.node || busy.value) {
    return;
  }
  try {
    await ElMessageBox.confirm(
      `删除「${props.node.name}」？删除后不可恢复（原文件仍保留在服务器上）。`,
      "删除知识点",
      { confirmButtonText: "删除", cancelButtonText: "取消", type: "warning" }
    );
  } catch {
    return;
  }
  busy.value = true;
  try {
    await removeNode(props.node.id);
    ElMessage.success("已删除");
    emit("deleted", props.node.parent_id);
  } catch (error) {
    ElMessage.error(error.message);
  } finally {
    busy.value = false;
  }
}
</script>

<template>
  <div class="detail">
    <p v-if="loading" class="muted">加载中…</p>

    <template v-else-if="node">
      <nav v-if="crumbs.length > 1" class="crumbs" aria-label="所在位置">
        <template v-for="(item, index) in crumbs" :key="item.id">
          <span v-if="index" class="crumbs-sep">/</span>
          <button
            type="button"
            class="crumbs-link"
            :class="{ 'is-current': index === crumbs.length - 1 }"
            @click="index < crumbs.length - 1 ? goTo(item.id) : null"
          >
            {{ item.name }}
          </button>
        </template>
      </nav>

      <h2 class="node-head">
        <span class="node-title">{{ node.name }}</span>
        <span v-if="node.level" class="level-badge">{{ node.level }}</span>
      </h2>
      <p v-if="node.is_root" class="node-summary">
        所有知识按领域和等级收在这里。把截图、文件、链接、音视频发给右边的 AI，它会自动分级整理。
      </p>
      <p v-else-if="node.summary" class="node-summary">{{ node.summary }}</p>
      <p v-if="node.content || node.children.length" class="node-meta">
        更新于 {{ node.updated_at }}
        <template v-if="contentLines.length"> · {{ contentLines.length }} 个知识点</template>
      </p>

      <ul v-if="contentLines.length" class="points">
        <li v-for="(line, index) in contentLines" :key="index">{{ line }}</li>
      </ul>

      <div v-if="node.children.length" class="levels">
        <section v-for="group in levelGroups" :key="group.level" class="level-group">
          <h3 class="level-title">
            <span>{{ group.level }}</span>
            <span class="level-count">{{ group.items.length }}</span>
          </h3>
          <div v-if="group.items.length" class="level-items">
            <button
              v-for="child in group.items"
              :key="child.id"
              type="button"
              class="child"
              @click="goTo(child.id)"
            >
              <span class="child-name">{{ child.name }}</span>
              <span v-if="child.summary" class="child-summary">{{ child.summary }}</span>
            </button>
          </div>
          <p v-else class="level-empty">暂无</p>
        </section>
      </div>

      <div v-if="images.length" class="shots">
        <el-image
          v-for="(src, index) in images"
          :key="src"
          class="shot"
          :src="src"
          fit="cover"
          :preview-src-list="images"
          :initial-index="index"
          :hide-on-click-modal="true"
          preview-teleported
          alt="知识来源截图"
        />
      </div>

      <div v-if="links.length" class="links">
        <a
          v-for="link in links"
          :key="link.url"
          class="attachment"
          :href="link.url"
          target="_blank"
          rel="noopener"
        >
          <span class="attachment-kind">链接</span>
          <span class="attachment-name">{{ link.title || link.url }}</span>
        </a>
      </div>

      <div v-if="files.length" class="attachments">
        <a
          v-for="file in files"
          :key="file.path"
          class="attachment"
          :href="file.href"
          target="_blank"
          rel="noopener"
        >
          <span class="attachment-kind">{{ kindLabel(file.kind) }}</span>
          <span class="attachment-name">{{ file.name || file.path.split("/").pop() }}</span>
        </a>
      </div>

      <div v-if="node.deletable && !node.is_domain" class="danger-zone">
        <el-button size="small" :loading="busy" @click="remove">删除这个知识点</el-button>
      </div>
    </template>

    <p v-else class="muted">选一个节点查看内容。</p>
  </div>
</template>

<style scoped>
.detail {
  min-height: 100%;
}

.muted {
  margin: 0;
  color: var(--muted);
  font-size: 13px;
}

.crumbs {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px;
  margin-bottom: 10px;
}

.crumbs-sep {
  color: var(--muted);
  font-size: 12px;
}

.crumbs-link {
  padding: 0;
  border: 0;
  background: none;
  color: var(--muted);
  font: inherit;
  font-size: 12px;
  cursor: pointer;
}

.crumbs-link:hover:not(.is-current) {
  color: var(--fg);
  text-decoration: underline;
  text-decoration-color: var(--muted);
  text-underline-offset: 3px;
}

.crumbs-link.is-current {
  color: var(--fg);
  cursor: default;
}

.node-head {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  margin: 0 0 6px;
}

.node-title {
  font-size: 18px;
  font-weight: 600;
}

.level-badge {
  padding: 1px 8px;
  border: 1px solid var(--line);
  border-radius: 4px;
  color: var(--muted);
  font-size: 11px;
  font-weight: 400;
  line-height: 1.7;
}

.node-summary {
  margin: 0 0 6px;
  color: var(--muted);
  font-size: 13px;
}

.node-meta {
  margin: 0 0 14px;
  color: var(--muted);
  font-size: 12px;
}

.points {
  margin: 0 0 16px;
  padding-left: 18px;
}

.points li {
  margin: 5px 0;
}

.levels {
  display: flex;
  flex-direction: column;
  gap: 16px;
  margin-top: 18px;
}

.level-group {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.level-title {
  display: flex;
  align-items: center;
  gap: 6px;
  margin: 0;
  color: var(--muted);
  font-size: 12px;
  font-weight: 600;
  letter-spacing: 0.08em;
}

.level-count {
  color: var(--muted);
  font-weight: 400;
}

.level-items {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.level-empty {
  margin: 0;
  color: var(--line);
  font-size: 12px;
}

.child {
  display: flex;
  flex-direction: column;
  gap: 2px;
  width: 100%;
  padding: 8px 10px;
  border: 1px solid var(--line);
  border-radius: 6px;
  background: transparent;
  color: inherit;
  font: inherit;
  text-align: left;
  cursor: pointer;
}

.child:hover {
  background: var(--hover);
}

.child-name {
  font-size: 13px;
}

.child-summary {
  color: var(--muted);
  font-size: 12px;
}

.shots {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 18px;
}

.shot {
  width: 120px;
  height: 84px;
  border: 1px solid var(--line);
  border-radius: 4px;
}

.shot :deep(img) {
  width: 100%;
  height: 100%;
  object-fit: cover;
}

.attachments {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin-top: 14px;
}

.links {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin-top: 14px;
}

.attachment {
  display: flex;
  align-items: center;
  gap: 8px;
  color: var(--fg);
  font-size: 12px;
  text-decoration: none;
}

.attachment-kind {
  flex: none;
  padding: 1px 6px;
  border: 1px solid var(--line);
  border-radius: 4px;
  color: var(--muted);
  font-size: 11px;
}

.attachment-name {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  text-decoration: underline;
  text-decoration-color: var(--muted);
  text-underline-offset: 3px;
}

.attachment:hover .attachment-name {
  text-decoration-color: var(--fg);
}

.danger-zone {
  margin-top: 20px;
  padding-top: 12px;
  border-top: 1px solid var(--line);
}
</style>
