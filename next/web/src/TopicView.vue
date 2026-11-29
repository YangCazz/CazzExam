<script setup lang="ts">
import type { Topic } from './api'
import TopicPracticeLink from './TopicPracticeLink.vue'
import UiIcon from './UiIcon.vue'

defineProps<{
  topic: Topic
  chapterHref: (slug: string) => string
  scope?: string
  practiceHref: string
  exploreHref: string
}>()
</script>

<template>
 <article class="topic-view" aria-labelledby="topic-title">
  <header class="topic-head">
   <a :href="exploreHref" class="topic-back"><UiIcon name="back" :size="15" />返回探索</a>
   <h1 id="topic-title" tabindex="-1">{{topic.title}}</h1>
   <p class="topic-summary">{{topic.summary}}</p>
   <div class="topic-cta">
    <TopicPracticeLink class="primary" :scope="scope" :topic="topic.slug" :href="practiceHref" startLabel="开始专题练习" />
    <p class="practice-meta">{{topic.practice_count}} 道原创单选题<span v-if="topic.qualification === 'architect'"> · 系统架构设计师</span></p>
   </div>
  </header>

  <div class="topic-layout">
   <div class="topic-main">
    <section class="topic-panel chapters-panel" aria-labelledby="topic-chapters-title">
     <div class="panel-heading">
      <h2 id="topic-chapters-title">章节路线</h2>
      <span class="chapter-count">{{topic.chapters.length}} 章</span>
     </div>
     <ol class="chapter-list">
      <li v-for="(chapter, index) in topic.chapters" :key="chapter.slug" class="chapter-item">
       <a :href="chapterHref(chapter.slug)" class="chapter-link">
        <span class="chapter-number" aria-hidden="true">{{index + 1}}</span>
        <span class="chapter-copy">
         <strong class="chapter-title">{{chapter.title}}</strong>
         <span class="chapter-question">{{chapter.question}}</span>
         <span class="chapter-objective">{{chapter.objective}}</span>
        </span>
        <UiIcon name="open" :size="16" class="chapter-arrow" />
       </a>
      </li>
     </ol>
    </section>

    <section class="topic-panel case-panel" aria-labelledby="topic-case-title">
     <h2 id="topic-case-title">{{topic.case_title}}</h2>
     <p class="case-body">{{topic.case_body}}</p>
    </section>
   </div>

   <aside class="topic-aside" aria-label="专题资料">
    <section class="topic-panel reference-panel" aria-labelledby="topic-reference-title">
     <h2 id="topic-reference-title">参考来源</h2>
     <a :href="topic.reference.url" class="reference-link" target="_blank" rel="noopener noreferrer">{{topic.reference.title}}<UiIcon name="open" :size="15" /></a>
     <p class="reference-note">{{topic.reference.note}}</p>
     <p class="reference-version">内容版本 {{topic.content_version}}</p>
    </section>
   </aside>
  </div>
 </article>
</template>

<style scoped>
.topic-view {
 --topic-panel: linear-gradient(145deg, #fff, #f3f5ff);
 max-inline-size: 68rem;
 min-width: 0;
 color: var(--ink);
}

.topic-head {
 padding-bottom: 18px;
}

.topic-back {
 display: inline-flex;
 align-items: center;
 gap: 4px;
 min-height: 44px;
 margin-bottom: 3px;
 color: var(--blue);
 font-size: .9rem;
 font-weight: 620;
}

.topic-back:hover {
 text-decoration: underline;
}

.topic-head h1 {
 max-inline-size: 32rem;
 text-wrap: balance;
}

.topic-summary {
 max-inline-size: 40rem;
 margin-top: 8px;
 color: var(--muted);
 font-size: 1.06rem;
 line-height: 1.62;
}

.topic-cta {
 display: flex;
 flex-wrap: wrap;
 align-items: center;
 gap: 8px 14px;
 margin-top: 12px;
}

.practice-meta {
 min-width: 0;
 color: var(--muted);
 font-size: .84rem;
 line-height: 1.5;
}

.topic-layout {
 display: grid;
 grid-template-columns: minmax(0, 1fr) minmax(16rem, 19rem);
 align-items: start;
 gap: 16px;
}

.topic-main,
.topic-aside {
 display: grid;
 gap: 16px;
 min-width: 0;
}

.topic-aside {
 position: sticky;
 top: 18px;
}

.topic-panel {
 min-width: 0;
 padding: 22px 24px;
 border: 1px solid var(--border);
 border-radius: var(--panel-radius);
 background: var(--topic-panel);
}

.case-panel h2 {
 margin-top: 5px;
 font-size: clamp(1.24rem, 2.1vw, 1.55rem);
 line-height: 1.35;
}

.case-body {
 margin-top: 10px;
 line-height: 1.78;
 white-space: pre-line;
}

.panel-heading {
 display: flex;
 align-items: baseline;
 justify-content: space-between;
 gap: 10px;
 margin-bottom: 10px;
}

.chapter-count {
 color: var(--muted);
 font-size: .82rem;
 white-space: nowrap;
 font-variant-numeric: tabular-nums;
}

.chapter-list {
 margin: 0;
 padding: 0;
 list-style: none;
}

.chapter-item + .chapter-item {
 margin-top: 8px;
}

.chapter-link {
 display: grid;
 grid-template-columns: auto minmax(0, 1fr) auto;
 align-items: start;
 gap: 11px;
 padding: 13px 14px;
 border: 1px solid var(--border);
 border-radius: 12px;
 background: var(--surface);
 color: inherit;
}

.chapter-link:hover {
 border-color: var(--highlight-border);
 background: var(--surface-muted);
}

.chapter-link:hover .chapter-title {
 color: var(--blue);
 text-decoration: underline;
}

.chapter-number {
 display: grid;
 width: 27px;
 height: 27px;
 place-items: center;
 border-radius: 50%;
 background: var(--tint);
 color: var(--blue);
 font-size: .82rem;
 font-weight: 750;
 font-variant-numeric: tabular-nums;
}

.chapter-copy {
 display: grid;
 gap: 3px;
 min-width: 0;
}

.chapter-title {
 font-size: 1rem;
 line-height: 1.45;
}

.chapter-question {
 color: var(--ink);
 font-size: .9rem;
 line-height: 1.55;
}

.chapter-objective {
 color: var(--muted);
 font-size: .84rem;
 line-height: 1.55;
}

.chapter-arrow {
 align-self: center;
}

.reference-panel h2 {
 margin-top: 5px;
 font-size: 1.1rem;
 line-height: 1.4;
}

.reference-link {
 display: inline-flex;
 align-items: center;
 gap: 5px;
 min-height: 44px;
 color: var(--blue);
 font-weight: 650;
}

.reference-link:hover {
 text-decoration: underline;
}

.reference-note {
 color: var(--muted);
 font-size: .875rem;
 line-height: 1.6;
}

.reference-version {
 margin-top: 10px;
 color: var(--muted);
 font-size: .78rem;
 font-variant-numeric: tabular-nums;
}

:root[data-theme="dark"] .topic-view {
 --topic-panel: linear-gradient(145deg, var(--surface), var(--surface-muted));
}

@media (max-width: 62rem) {
 .topic-layout {
  grid-template-columns: minmax(0, 1fr);
 }

 .topic-aside {
  position: static;
 }
}

@media (max-width: 47.5rem) {
 .topic-head {
  padding-bottom: 12px;
 }

 .topic-summary {
  font-size: 1rem;
 }

 .topic-layout,
 .topic-main,
 .topic-aside {
  gap: 12px;
 }

 .topic-panel {
  padding: 15px 13px;
 }

 .chapter-link {
  gap: 9px;
  padding: 10px;
 }
}

@media (max-width: 24rem) {
 .chapter-link {
  grid-template-columns: auto minmax(0, 1fr);
 }

 .chapter-arrow {
  display: none;
 }
}
</style>
