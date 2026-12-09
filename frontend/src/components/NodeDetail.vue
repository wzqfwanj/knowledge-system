<script setup>
import { computed, ref } from "vue";
import { ElMessage, ElMessageBox } from "element-plus";
import { imageUrl, removeNode } from "../api";

const props = defineProps({
  node: { type: Object, default: null },
  loading: { type: Boolean, default: false },
});

const emit = defineEmits(["select", "deleted"]);

const busy = ref(false);

const contentLines = computed(() =>
  (props.node?.content || "")
    .split("\n")
    .map((line) => line.trim())
    .filter(Boolean)
);

const images = computed(() => (props.node?.images || []).map(imageUrl));

/** 面包屑从领域开始，不显示根节点「知识体系」 */
const crumbs = computed(() => (props.node?.path || []).slice(1));

function goTo(id) {
  emit("select", id);
}

async function remove() {
  if (!props.node || busy.value) {
    return;
  }
  try {
    await ElMessageBox.confirm(
      `删除「${props.node.name}」？删除后不可恢复（原图仍保留在服务器上）。`,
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

      <h2 class="node-title">{{ node.name }}</h2>
      <p v-if="node.is_root" class="node-summary">
        所有知识按分类收在这里。把截图、笔记拖给右边的 AI，它会自动归类整理；点分类或知识点可以逐层查看。
      </p>
      <p v-else-if="node.summary" class="node-summary">{{ node.summary }}</p>
      <p v-if="node.content" class="node-meta">
        更新于 {{ node.updated_at }} · {{ contentLines.length }} 个知识点
      </p>

      <ul v-if="contentLines.length" class="points">
        <li v-for="(line, index) in contentLines" :key="index">{{ line }}</li>
      </ul>

      <div v-if="node.children.length" class="children">
        <h3>{{ node.is_root ? "分类" : "知识点" }}</h3>
        <button
          v-for="child in node.children"
          :key="child.id"
          type="button"
          class="child"
          @click="goTo(child.id)"
        >
          <span class="child-name">{{ child.name }}</span>
          <span class="child-summary">
            {{ child.summary || (child.count ? child.count + " 个子节点" : "暂无摘要") }}
          </span>
        </button>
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

      <div v-if="node.deletable" class="danger-zone">
        <el-button size="small" :loading="busy" @click="remove">删除这个知识点</el-button>
      </div>

      <p v-if="node.is_root && !node.children.length" class="muted hint">
        还没有分类。把截图拖到右边的 AI 整理助手，它会自动建分类并整理进来。
      </p>
      <p v-else-if="!node.is_root && !contentLines.length && !node.children.length" class="muted hint">
        这个分类还没有内容。把相关的截图拖给右边的 AI，它会自动整理进来。
      </p>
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

.hint {
  margin-top: 16px;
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

.node-title {
  margin: 0 0 6px;
  font-size: 18px;
  font-weight: 600;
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

.children {
  margin-top: 18px;
}

.children h3 {
  margin: 0 0 8px;
  color: var(--muted);
  font-size: 12px;
  font-weight: 600;
  letter-spacing: 0.08em;
}

.child {
  display: flex;
  flex-direction: column;
  gap: 2px;
  width: 100%;
  margin-bottom: 6px;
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

.danger-zone {
  margin-top: 20px;
  padding-top: 12px;
  border-top: 1px solid var(--line);
}
</style>
