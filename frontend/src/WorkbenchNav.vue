<script setup>
import PrimaryLinks from './PrimaryLinks.vue';
import RadarMenu from './RadarMenu.vue';
defineProps({ demo: Boolean });
import { useNavigation } from './navigation.js';
const nav = useNavigation();
</script>
<template>
      <button class="workbench-reveal" id="workbench-reveal" type="button" aria-label="展开顶部导航" aria-controls="workbench-nav" hidden>
        <svg aria-hidden="true" viewBox="0 0 20 20" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="m4 8 6 5 6-5"/></svg>
      </button>
      <header class="ctx workbench-nav" id="workbench-nav">
        <a class="workbench-brand" href="#/home" aria-label="BioRadar 官网首页">
          <svg class="product-wordmark" viewBox="-5 -6 366 82" aria-hidden="true"><use href="#bioradar-wordmark" x="-5" y="-6" width="356" height="74"/></svg>
          <span class="portal-subtitle">生物医药情报系统</span>
        </a>
        <form class="portal-search" role="search" aria-label="资讯检索">
          <input type="search" class="pulse-search" aria-label="搜索已加载资讯" placeholder="搜索资讯标题、摘要或主体">
          <button type="submit"><svg class="portal-icon" aria-hidden="true" viewBox="0 0 24 24"><circle cx="10" cy="10" r="7"/><path d="m15 15 6 6"/></svg>搜索</button>
        </form>
        <nav class="portal-links" :hidden="!nav.canAsk" aria-label="常用入口">
          <a href="#/app/pulse/ask"><svg class="portal-icon" aria-hidden="true" viewBox="0 0 24 24"><path d="M4 4h16a1 1 0 0 1 1 1v11a1 1 0 0 1-1 1H10l-5 4v-4H4a1 1 0 0 1-1-1V5a1 1 0 0 1 1-1 M7 9h10M7 12.5h6"/></svg>问雷达</a>
        </nav>
        <nav class="workbench-primary" aria-label="主导航">
          <PrimaryLinks />
          <RadarMenu desktop />
        </nav>
        <span class="workbench-module" id="current-module">{{ nav.label }}</span>
        <div class="workbench-actions">
          <a class="workbench-nav-link" data-view="favorites" :aria-current="nav.active === 'favorites' ? 'page' : null"  href="#/app/favorites" aria-label="收藏"><svg class="ic" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round" aria-hidden="true"><path d="M4 2.5h8v11l-4-2.8-4 2.8z"/></svg><span class="lbl">收藏</span></a>
          <button class="workbench-nav-button" id="object-search" type="button" aria-label="对象检索" title="全局检索"><svg aria-hidden="true" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"><circle cx="8.5" cy="8.5" r="5"/><path d="m12.2 12.2 4 4"/></svg><span>对象检索</span></button>
          <button class="workbench-nav-button" id="gateway" :title="nav.account + ' · ' + nav.status"  type="button" aria-label="账户菜单" popovertarget="account-menu">
            <span class="workbench-avatar" aria-hidden="true">{{ Array.from(nav.account)[0] }}</span>
            <span class="portal-account">我的账户<svg class="portal-icon" aria-hidden="true" viewBox="0 0 24 24"><path d="m6 9 6 6 6-6"/></svg></span>
          </button>
          <button class="workbench-nav-button" id="workbench-menu-button" type="button" aria-label="打开主导航" popovertarget="workbench-menu"><svg aria-hidden="true" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"><path d="M3 5h14M3 10h14M3 15h14"/></svg></button>
        </div>
        <div class="workbench-menu" id="account-menu" popover="auto">
          <div class="workbench-account"><strong id="account-name">{{ nav.account }}</strong><small id="account-status">{{ nav.status }}</small></div>
          <button data-account-action="details" type="button">账号与连接</button>
          <a class="workbench-nav-link" v-if="demo" data-view="about" :aria-current="nav.active === 'about' ? 'page' : null"  href="#/app/about" aria-label="关于"><svg class="ic" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round" aria-hidden="true"><path d="M8 1.5a6.5 6.5 0 1 0 0 13 6.5 6.5 0 0 0 0-13zM8 7v4M8 4.5v1"/></svg><span class="lbl">关于</span></a>
          <a href="#/home">官网首页</a>
          <button data-account-action="app" type="button" class="account-app" hidden>
            下载移动端
            <span class="account-app__card">
              <img class="app-qr" alt="BioRadar APP 二维码" />
              <span class="app-qr__label">扫码下载 BioRadar APP</span>
            </span>
          </button>
          <button id="account-exit" data-account-action="exit" type="button">退出登录</button>
        </div>
        <nav class="workbench-menu" id="workbench-menu" popover="auto" aria-label="窄屏主导航">
          <PrimaryLinks />
          <RadarMenu />
          <a class="workbench-nav-link" data-view="favorites" :aria-current="nav.active === 'favorites' ? 'page' : null"  href="#/app/favorites" aria-label="收藏"><svg class="ic" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round" aria-hidden="true"><path d="M4 2.5h8v11l-4-2.8-4 2.8z"/></svg><span class="lbl">收藏</span></a>
          <a class="workbench-nav-link" v-if="demo" data-view="about" :aria-current="nav.active === 'about' ? 'page' : null"  href="#/app/about" aria-label="关于"><svg class="ic" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round" aria-hidden="true"><path d="M8 1.5a6.5 6.5 0 1 0 0 13 6.5 6.5 0 0 0 0-13zM8 7v4M8 4.5v1"/></svg><span class="lbl">关于</span></a>
          <div class="workbench-menu-divider"></div>
          <button data-account-action="details" type="button">账号与连接</button>
          <a href="#/home">官网首页</a>
          <button id="mobile-account-exit" data-account-action="exit" type="button">退出登录</button>
        </nav>
      </header>
</template>
