<script setup lang="ts">
import Wordmark from '@/components/Wordmark.vue'
/**
 * 登录 / 注册页。
 *
 * 一个页面完成两件事，用 tab 切换：演示时不用记两个地址。
 * 注册允许自选角色（学生/教师），这在真实系统里是不允许的——
 * 角色必须由管理员分配。这里是为了让评审老师一个人就能演示两种界面。
 */
import { computed, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'

import { login, register } from '@/composables/auth'

const route = useRoute()
const router = useRouter()

const mode = ref<'login' | 'register'>('login')
const submitting = ref(false)

const form = reactive({
  username: '',
  password: '',
  role: 'student' as 'student' | 'teacher',
  displayName: '',
})

const title = computed(() => (mode.value === 'login' ? '登录' : '注册'))

/** 登录后回到进来时的页面（被 401 踢出来时记了 redirect） */
function goNext() {
  const redirect = route.query.redirect
  router.replace(typeof redirect === 'string' && redirect ? redirect : '/courses')
}

async function submit() {
  if (submitting.value) return
  if (!form.username.trim() || !form.password) {
    ElMessage.warning('用户名和密码都要填')
    return
  }
  if (mode.value === 'register' && form.password.length < 6) {
    ElMessage.warning('密码至少 6 位')
    return
  }

  submitting.value = true
  try {
    if (mode.value === 'login') {
      await login(form.username.trim(), form.password)
      ElMessage.success('登录成功')
    } else {
      await register(form.username.trim(), form.password, form.role, form.displayName.trim())
      ElMessage.success('注册成功，已自动登录')
    }
    goNext()
  } catch (e) {
    ElMessage.error((e as Error).message)
  } finally {
    submitting.value = false
  }
}

/** 一键填入演示账号，避免现场手打 */
function fillDemo(role: 'teacher' | 'student') {
  mode.value = 'login'
  form.username = role
  form.password = role === 'teacher' ? 'teacher123' : 'student123'
}
</script>

<template>
  <div class="login-page">
    <section class="intro">
      <Wordmark />
      <div class="statement">
        <h1>带着问题，<br><em>读懂这门课。</em></h1>
        <p>对照课件和视频学习，点击回答里的引用，<br>回到原文所在的页码或视频片段。</p>
      </div>
      <div class="demo">
        <span>填入演示账号</span>
        <button type="button" @click="fillDemo('student')">学生</button>
        <button type="button" @click="fillDemo('teacher')">教师</button>
      </div>
    </section>
    <div class="login-card">
      <h2>{{ mode === 'login' ? '欢迎回来' : '创建账号' }}</h2>
      <el-tabs v-model="mode" class="tabs">
        <el-tab-pane label="登录" name="login" />
        <el-tab-pane label="注册" name="register" />
      </el-tabs>

      <el-form label-position="top" @submit.prevent="submit">
        <el-form-item label="用户名">
          <el-input v-model="form.username" placeholder="请输入用户名" />
        </el-form-item>

        <el-form-item label="密码">
          <el-input
            v-model="form.password"
            type="password"
            show-password
            :placeholder="mode === 'login' ? '请输入密码' : '至少 6 位'"

          />
        </el-form-item>

        <template v-if="mode === 'register'">
          <el-form-item label="身份">
            <el-radio-group v-model="form.role">
              <el-radio-button value="student">学生</el-radio-button>
              <el-radio-button value="teacher">教师</el-radio-button>
            </el-radio-group>
          </el-form-item>
          <el-form-item label="显示名（可选）">
            <el-input v-model="form.displayName" placeholder="例如：李同学" />
          </el-form-item>
        </template>

        <el-button type="primary" class="submit" :loading="submitting" native-type="submit">
          {{ title }}
        </el-button>
      </el-form>

    </div>
  </div>
</template>

<style scoped>
.login-page { min-height: 100dvh; display: grid; grid-template-columns: 49% 1fr; background: var(--app-surface); }
.intro {
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 48px;
  padding: 7vh 6vw;
  background: #292653;
  color: #faf9ff;
}
h1 { font-size: clamp(40px,5.25vw,90px); line-height: 1.28; margin: 0; font-weight: 650; }
em { color: #c4befe; font-style: normal; }
p { margin: 28px 0 0; color: #dad9f0; line-height: 2; font-size: clamp(15px,1.2vw,20px); }
.demo { display: flex; gap: 10px; align-items: center; color: #dad9f0; font-size: 14px; }
.demo button { background: transparent; border: 1px solid #8785ab; padding: 9px 20px; border-radius: 8px; color: white; cursor: pointer; }
.demo button:hover, .demo button:focus-visible { background: #464177; outline-color: white; }
.login-card { margin: auto; width: min(368px,82%); padding: 40px 0; }
h2 { font-size: 32px; margin: 0 0 24px; }
.tabs { margin-bottom: 14px; }
:deep(.el-tabs__item) { font-size: 16px; }
:deep(.el-input__wrapper) { min-height: 48px; padding-inline: 15px; }
.submit { width: 100%; height: 48px; font-size: 16px; margin-top: 10px; }
@media(max-width: 780px) {
  .login-page { display: block; }
  .intro { padding: 24px 7%; gap: 24px; }
  .statement p { display: none; }
  h1 { font-size: 34px; }
  .login-card { width: min(86%,380px); padding: 26px 0; }
  h2 { font-size: 24px; margin-bottom: 8px; }
}
</style>
