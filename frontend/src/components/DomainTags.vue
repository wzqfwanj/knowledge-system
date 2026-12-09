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
  gap: 2px;
}

.tag {
  display: block;
  width: 100%;
  padding: 6px 10px;
  border: 0;
  border-radius: 4px;
  background: transparent;
  color: var(--fg);
  font: inherit;
  font-size: 13px;
  line-height: 1.6;
  text-align: left;
  cursor: pointer;
  transition: background 0.15s;
}

.tag:hover {
  background: var(--hover);
}

.tag.is-active {
  background: var(--hover);
}

.muted {
  margin: 4px 2px;
  color: var(--muted);
  font-size: 12px;
}
</style>
