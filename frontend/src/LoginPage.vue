<script setup>
import { ref, onMounted, onBeforeUnmount, watch } from 'vue'
const props = defineProps(['active','demo','gateway','campus','motion'])
const emit = defineEmits(['success'])
const account = ref(''), password = ref(''), status = ref('')
const busy = ref(false), visible = ref(false)
const enter = ref(), school = ref(), accountInput = ref()
let task, play
onMounted(() => { play = props.motion() })
onBeforeUnmount(() => play?.dispose?.())
watch(() => props.active, (active, _, cleanup) => {
  play?.(active)
  if (!active) return
  const frame = requestAnimationFrame(() => {
    (props.demo ? enter.value : props.campus ? school.value : accountInput.value)?.focus()
  })
  cleanup(() => {
    cancelAnimationFrame(frame)
    task?.abort()
    task = undefined
    busy.value = visible.value = false
    password.value = status.value = ''
  })
}, { flush: 'post' })
async function submit(useSchool) {
  if (busy.value || !props.active) return
  if (props.demo) return emit('success')
  if (!useSchool && (!account.value.trim() || !password.value)) return
  const request = task = new AbortController()
  busy.value = true
  try {
    if (useSchool) {
      password.value = ''
      status.value = '请在学校认证窗口中完成登录。'
      const token = await props.campus(request.signal)
      request.signal.throwIfAborted()
      status.value = '正在验证校园身份…'
      await props.gateway.loginSchool(token, request.signal)
    } else {
      status.value = '正在登录…'
      await props.gateway.login(account.value.trim(), password.value, request.signal)
    }
    if (request.signal.aborted) return
    password.value = status.value = ''
    emit('success')
  } catch (error) {
    if (!request.signal.aborted) {
      status.value = !useSchool && error.status === 404 && error.message.includes('身份网关')
        ? props.campus ? '请使用校园统一身份认证登录。' : '此网关由统一身份认证管理。当前网页尚未配置校园认证入口，请联系管理员。'
        : error.message
    }
  } finally {
    if (task === request) busy.value = false
  }
}
</script>
<template>
  <div class="login">
    <div class="login__brand login__brand--logo">
      <canvas class="login__space" aria-hidden="true"></canvas>
      <svg class="login__logo" viewBox="-5 -6 356 74" role="img" aria-label="BioRadar">
        <defs>
          <filter id="login-wave-soft-edge" x="-30%" y="-30%" width="160%" height="160%">
            <feGaussianBlur stdDeviation="1.6"/>
          </filter>
          <radialGradient id="login-radar-light">
            <stop offset="0" stop-color="#ffad7b" stop-opacity=".44"/>
            <stop offset=".42" stop-color="#ff8a50" stop-opacity=".31"/>
            <stop offset=".73" stop-color="#eb4425" stop-opacity=".12"/>
            <stop offset="1" stop-color="#eb4425" stop-opacity="0"/>
          </radialGradient>
          <radialGradient id="login-signal-halo">
            <stop offset="0" stop-color="#ffff00" stop-opacity=".62"/>
            <stop offset="1" stop-color="#ffff00" stop-opacity="0"/>
          </radialGradient>
        </defs>
        <g class="login__logo-motion login__logo-waves" aria-hidden="true">
          <circle cx="88" cy="38.5" r="9" fill="url(#login-radar-light)" opacity=".58">
            <animate attributeName="r" values="9;235" dur="5.4s" repeatCount="indefinite"/>
            <animate attributeName="opacity" values=".58;.22;0" keyTimes="0;.39;1" dur="5.4s" repeatCount="indefinite"/>
          </circle>
          <circle cx="88" cy="38.5" r="9" fill="url(#login-radar-light)" opacity="0">
            <animate attributeName="r" values="9;235" begin="2.7s" dur="5.4s" repeatCount="indefinite"/>
            <animate attributeName="opacity" values=".58;.22;0" keyTimes="0;.39;1" begin="2.7s" dur="5.4s" repeatCount="indefinite"/>
          </circle>
          <g fill="none" stroke="#F98D61" stroke-width="2.6" filter="url(#login-wave-soft-edge)">
            <circle cx="88" cy="38.5" r="8" opacity=".72">
              <animate attributeName="r" values="8;220" dur="5.4s" repeatCount="indefinite"/>
              <animate attributeName="opacity" values=".72;.25;0" keyTimes="0;.36;1" dur="5.4s" repeatCount="indefinite"/>
            </circle>
            <circle cx="88" cy="38.5" r="8" opacity="0">
              <animate attributeName="r" values="8;220" begin="2.7s" dur="5.4s" repeatCount="indefinite"/>
              <animate attributeName="opacity" values=".72;.25;0" keyTimes="0;.36;1" begin="2.7s" dur="5.4s" repeatCount="indefinite"/>
            </circle>
          </g>
        </g>
        <use href="#bioradar-wordmark" x="-5" y="-6" width="356" height="74"/>
        <g class="login__logo-motion" aria-hidden="true">
          <g>
            <path d="M88 38.5 101 24.85" fill="none" stroke="#FF774B" stroke-width="2.7" stroke-linecap="round"/>
            <animateTransform attributeName="transform" type="rotate" from="-90 88 38.5" to="270 88 38.5" dur="8s" repeatCount="indefinite"/>
          </g>
          <g opacity="0">
            <circle cx="55" cy="9" r="11.5" fill="url(#login-signal-halo)"/>
            <circle cx="55" cy="9" r="5.2" fill="#FFFF66"/>
            <animate attributeName="opacity" values="0;1;0;0" keyTimes="0;.025;.24;1" begin="0.924s" dur="2.7s" repeatCount="indefinite"/>
          </g>
        </g>
      </svg>
    </div>
    <div class="login__panel">
      <h2>登录</h2>
      <p class="login__intro">进入 BioRadar 工作台</p>
      <form class="login__form" id="loginForm" @submit.prevent="submit(false)">
        <button type="button" id="campusLogin" class="btn" :hidden="!campus" :disabled="busy" @click="submit(true)" ref="school">校园统一身份认证</button>
        <div class="field" id="fAccount">
          <label for="inAccount">账号</label>
          <input id="inAccount" ref="accountInput" v-model="account" :disabled="demo" required type="text" autocomplete="username" />

        </div>
        <div class="field" id="fPassword">
          <label for="inPassword">密码</label>
          <input id="inPassword" v-model="password" :disabled="demo" required :type="visible ? 'text' : 'password'" autocomplete="current-password" />
          <button type="button" class="peek" id="peekBtn" aria-label="显示或隐藏密码" :aria-pressed="visible" @click="visible = !visible">{{ visible ? '隐藏' : '显示' }}</button>

        </div>
        <button class="btn btn--accent" id="loginBtn" type="submit" ref="enter" :disabled="busy">{{ demo ? '进入演示' : '登 录' }}</button>
        <p class="login__note" id="loginStatus" role="status">{{ status }}</p>
      </form>
      <p class="login__back"><a href="#/home">← 返回官网主页</a></p>
    </div>
  </div>
</template>
