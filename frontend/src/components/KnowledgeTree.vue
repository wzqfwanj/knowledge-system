<script setup>
import { ref, watch } from "vue";

const props = defineProps({
  tree: { type: Object, default: null },
  currentId: { type: Number, default: 0 },
});

const emit = defineEmits(["select"]);

const treeRef = ref(null);
const expandedKeys = ref([]);

function collectKeys(node) {
  const keys = [node.id];
  for (const child of node.children || []) {
    keys.push(...collectKeys(child));
  }
  return keys;
}

watch(
  () => props.tree,
  (value) => {
    if (value) {
      expandedKeys.value = collectKeys(value);
    }
  },
  { immediate: true }
);

watch(
  () => props.currentId,
  (id) => {
    if (treeRef.value && id) {
      treeRef.value.setCurrentKey(id);
    }
  },
  { immediate: true }
);

function onNodeClick(data) {
  emit("select", data.id);
}
</script>

<template>
  <div class="tree-wrap">
    <el-tree
      v-if="tree"
      ref="treeRef"
      :data="[tree]"
      node-key="id"
      :props="{ label: 'name', children: 'children' }"
      :default-expanded-keys="expandedKeys"
      :current-node-key="currentId"
      :expand-on-click-node="false"
      highlight-current
      empty-text="还没有内容"
      @node-click="onNodeClick"
    >
      <template #default="{ data }">
        <span class="tree-item">
          <span class="tree-name">{{ data.name }}</span>
          <span v-if="data.count" class="tree-count">{{ data.count }}</span>
        </span>
      </template>
    </el-tree>
    <p v-else class="tree-loading">加载中…</p>
  </div>
</template>

<style scoped>
.tree-wrap {
  min-height: 80px;
}

.tree-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  width: 100%;
  padding-right: 4px;
}

.tree-name {
  overflow: hidden;
  font-size: 13px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.tree-count {
  flex: none;
  color: var(--muted);
  font-size: 11px;
}

.tree-loading {
  margin: 6px;
  color: var(--muted);
  font-size: 12px;
}

:deep(.el-tree) {
  background: transparent;
  color: var(--fg);
  --el-tree-node-hover-bg-color: var(--hover);
}

:deep(.el-tree-node__content) {
  height: 30px;
  border-radius: 4px;
}

:deep(.el-tree-node.is-current > .el-tree-node__content) {
  background: var(--hover);
}

:deep(.el-tree-node__expand-icon) {
  color: var(--muted);
}
</style>
