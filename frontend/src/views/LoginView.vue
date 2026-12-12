<script setup lang="ts">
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
    <div class="login-card">
      <header class="brand">
        <div class="logo">课</div>
        <div>
          <h1>课程学习 · 智能问答</h1>
          <p class="sub">登录后进入你的课程</p>
        </div>
      </header>

      <el-tabs v-model="mode" class="tabs">
        <el-tab-pane label="登录" name="login" />
        <el-tab-pane label="注册" name="register" />
      </el-tabs>

      <el-form label-position="top" @submit.prevent="submit">
        <el-form-item label="用户名">
          <el-input v-model="form.username" placeholder="例如：student" @keyup.enter="submit" />
        </el-form-item>

        <el-form-item label="密码">
          <el-input
            v-model="form.password"
            type="password"
            show-password
            placeholder="至少 6 位"
            @keyup.enter="submit"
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

        <el-button type="primary" class="submit" :loading="submitting" @click="submit">
          {{ title }}
        </el-button>
      </el-form>

      <div class="demo">
        <span>演示账号：</span>
        <el-button link type="primary" @click="fillDemo('teacher')">教师 teacher</el-button>
        <el-button link type="primary" @click="fillDemo('student')">学生 student</el-button>
      </div>
    </div>
  </div>
</template>

<style scoped>
.login-page {
  min-height: 100vh;
  display: grid;
  place-items: center;
  padding: 24px;
  background: var(--app-bg);
}

.login-card {
  width: 100%;
  max-width: 400px;
  padding: 28px 28px 20px;
  border: 1px solid var(--app-border);
  border-radius: var(--app-r);
  background: var(--app-surface);
  box-shadow: var(--app-shadow-lg);
}

.brand {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-bottom: 18px;
}

.logo {
  width: 38px;
  height: 38px;
  display: grid;
  place-items: center;
  border-radius: 10px;
  background: var(--app-primary);
  color: #fff;
  font-weight: 700;
}

h1 {
  margin: 0;
  font-size: 16px;
}

.sub {
  margin: 2px 0 0;
  font-size: 12px;
  color: var(--app-text-3);
}

.tabs {
  margin-bottom: 4px;
}

.submit {
  width: 100%;
  margin-top: 4px;
}

.demo {
  margin-top: 16px;
  padding-top: 12px;
  border-top: 1px solid var(--app-border);
  font-size: 12px;
  color: var(--app-text-3);
}
</style>
