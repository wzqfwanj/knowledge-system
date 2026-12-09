<script setup>
import { onBeforeUnmount, onMounted, ref } from "vue";
import { ElMessage } from "element-plus";
import AiChatPanel from "./components/AiChatPanel.vue";
import KnowledgeTree from "./components/KnowledgeTree.vue";
import NodeDetail from "./components/NodeDetail.vue";
import { fetchNode, fetchTree } from "./api";

const tree = ref(null);
const stats = ref(null);
const node = ref(null);
const currentId = ref(0);
const loadingNode = ref(false);

const suggestions = [
  { label: "怎么用", prompt: "这个知识体系怎么用？" },
  { label: "我有哪些知识", prompt: "我目前有哪些知识？" },
  { label: "整理建议", prompt: "看看我的知识体系，给点补充建议" },
];

function hashId() {
  const match = /^#\/n\/(\d+)/.exec(window.location.hash);
  return match ? Number(match[1]) : 0;
}

async function loadTree() {
  const data = await fetchTree();
  tree.value = data.tree;
  stats.value = data.stats;
  return data.tree;
}

async function select(id, { updateHash = true, fallback = true } = {}) {
  if (!id) {
    return;
  }
  loadingNode.value = true;
  try {
    node.value = await fetchNode(id);
    currentId.value = id;
    if (updateHash) {
      const next = `#/n/${id}`;
      if (window.location.hash !== next) {
        window.history.replaceState(null, "", next);
      }
    }
  } catch (error) {
    ElMessage.error(error.message);
    if (fallback && tree.value && id !== tree.value.id) {
      await select(tree.value.id, { fallback: false });
    }
  } finally {
    loadingNode.value = false;
  }
}

async function onReplied(data) {
  try {
    await loadTree();
  } catch {
    /* 刷新失败就保留旧树，不打断对话 */
  }
  const href = (data?.changes || [])
    .map((change) => change?.href)
    .find((value) => /^#\/n\/\d+/.test(value || ""));
  if (href) {
    await select(Number(href.split("/")[2]));
  }
}

async function onDeleted(parentId) {
  try {
    await loadTree();
  } catch {
    /* 忽略 */
  }
  await select(parentId || (tree.value && tree.value.id));
}

function onHashChange() {
  const id = hashId();
  if (id && id !== currentId.value) {
    select(id, { updateHash: false });
  }
}

onMounted(async () => {
  try {
    const data = await loadTree();
    const initial = hashId() || (data && data.id);
    if (initial) {
      await select(initial, { updateHash: false });
    }
  } catch (error) {
    ElMessage.error("加载知识库失败：" + error.message);
  }
  window.addEventListener("hashchange", onHashChange);
});

onBeforeUnmount(() => {
  window.removeEventListener("hashchange", onHashChange);
});
</script>

<template>
  <main class="page">
    <header class="head">
      <div>
        <h1>知识体系</h1>
        <p class="sub">收纳我掌握的全部知识 · 拖图给 AI 自动归类整理</p>
      </div>
      <p v-if="stats" class="stats">
        {{ stats.categories }} 个分类 · {{ stats.items }} 个知识点
      </p>
    </header>

    <div class="layout">
      <aside class="col col-tree">
        <p class="col-head">知识库</p>
        <KnowledgeTree :tree="tree" :current-id="currentId" @select="select" />
      </aside>

      <section class="col col-detail">
        <NodeDetail
          :node="node"
          :loading="loadingNode"
          @select="select"
          @deleted="onDeleted"
        />
      </section>

      <aside class="col col-chat">
        <AiChatPanel
          api="./api/ai/chat"
          mock="false"
          title="AI 整理助手"
          welcome="把截图、笔记或图表拖到这里，我会自动归类进你的知识体系；也可以直接问我知识库里的内容。"
          :suggestions="suggestions"
          placeholder="拖入截图，或输入问题…"
          note="支持拖拽 / 粘贴图片（PNG / JPG / GIF / WebP，单张 ≤ 10MB），发送后自动整理入库。"
          @replied="onReplied"
        />
      </aside>
    </div>
  </main>
</template>

<style scoped>
.page {
  max-width: 1280px;
  margin: 0 auto;
  padding: 40px 24px 64px;
}

.head {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 16px;
  margin-bottom: 24px;
}

h1 {
  margin: 0 0 6px;
  font-size: 22px;
  font-weight: 600;
  letter-spacing: 0.2px;
}

.sub {
  margin: 0;
  color: var(--muted);
  font-size: 13px;
}

.stats {
  margin: 0;
  color: var(--muted);
  font-size: 12px;
}

.layout {
  display: grid;
  grid-template-columns: 236px minmax(0, 1fr) 380px;
  gap: 20px;
  align-items: start;
}

.col {
  min-width: 0;
}

.col-tree,
.col-detail {
  border: 1px solid var(--line);
  border-radius: 8px;
  background: var(--bg);
}

.col-tree {
  padding: 12px 10px 16px;
}

.col-detail {
  min-height: 320px;
  padding: 18px 20px 22px;
}

.col-head {
  margin: 0 6px 8px;
  color: var(--muted);
  font-size: 11px;
  letter-spacing: 0.12em;
}

@media (max-width: 1100px) {
  .layout {
    grid-template-columns: 240px minmax(0, 1fr);
  }

  .col-chat {
    grid-column: 1 / -1;
  }
}

@media (max-width: 720px) {
  .page {
    padding: 24px 16px 40px;
  }

  .head {
    flex-direction: column;
    align-items: flex-start;
    gap: 6px;
  }

  .layout {
    grid-template-columns: 1fr;
  }

  .col-chat {
    grid-column: auto;
  }
}
</style>
