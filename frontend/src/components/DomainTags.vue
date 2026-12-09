<script setup>
defineProps({
  domains: { type: Array, default: () => [] },
  activeId: { type: Number, default: 0 },
});

const emit = defineEmits(["select"]);
</script>

<template>
  <div class="tags">
    <button
      v-for="domain in domains"
      :key="domain.id"
      type="button"
      class="tag"
      :class="{ 'is-active': domain.id === activeId }"
      @click="emit('select', domain.id)"
    >
      {{ domain.name }}
    </button>
    <p v-if="!domains.length" class="muted">还没有领域，拖张图给 AI 会自动建。</p>
  </div>
</template>

<style scoped>
.tags {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 8px;
}

.tag {
  padding: 4px 14px;
  border: 1px solid var(--line);
  border-radius: 999px;
  background: transparent;
  color: var(--muted);
  font: inherit;
  font-size: 13px;
  line-height: 1.6;
  text-align: left;
  cursor: pointer;
  transition: color 0.15s, border-color 0.15s, background 0.15s;
}

.tag:hover {
  color: var(--fg);
  border-color: var(--fg);
}

.tag.is-active {
  background: var(--hover);
  border-color: var(--fg);
  color: var(--fg);
}

.muted {
  margin: 4px 2px;
  color: var(--muted);
  font-size: 12px;
}
</style>
