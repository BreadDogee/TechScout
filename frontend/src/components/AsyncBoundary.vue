<script setup>
defineProps({loading:Boolean,error:Object,empty:Boolean,emptyMessage:{type:String,default:'Ничего не найдено'}});defineEmits(['retry']);
</script>
<template>
 <div v-if="loading" role="status" aria-live="polite" class="notice">Загрузка…</div>
 <div v-else-if="error" role="alert" class="notice error"><p>{{ error.message }}</p><small v-if="error.requestId">Код обращения: {{error.requestId}}</small><button v-if="!error.status || error.status >= 500 || error.status === 429" @click="$emit('retry')">Повторить</button></div>
 <div v-else-if="empty" class="notice" role="status">{{emptyMessage}}<slot name="empty"/></div>
 <slot v-else/>
</template>
