<script setup lang="ts">
import StudyArt from '@/components/StudyArt.vue'
import { Reading } from '@element-plus/icons-vue'
/**
 * 登录 / 注册页。
 *
 * 一个页面完成两件事，用 tab 切换：演示时不用记两个地址。
 * 教师注册由后端验证邀请码。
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
  inviteCode: '',
})

const title = computed(() => (mode.value === 'login' ? '登录' : '注册'))

/** 登录后回到进来时的页面（被 401 踢出来时记了 redirect） */
function goNext() {
  const redirect = route.query.redirect
  router.replace(typeof redirect === 'string' && redirect ? redirect : '/')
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
      if (form.role === 'teacher' && !form.inviteCode.trim()) {
        ElMessage.warning('请向管理员获取教师邀请码')
        return
      }
      await register(form.username.trim(), form.password, form.role, form.displayName.trim(), form.inviteCode.trim())
      form.inviteCode = ''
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
    <div class="welcome">
      <div class="name"><el-icon><Reading/></el-icon> 知学 AI</div>
      <StudyArt/>
      <h2>从课件出发，学完再练。</h2>
      <p>带着问题读资料，跟着解析回到原文。</p>
    </div>
    <div class="login-card">
      <header class="brand">
        <div>
          <h1>{{ mode === 'login' ? '欢迎回来' : '创建账号' }}</h1>
          <p class="sub">知学 AI · 课程学习与智能问答</p>
        </div>
      </header>

      <el-tabs v-model="mode" class="tabs">
        <el-tab-pane label="登录" name="login" />
        <el-tab-pane label="注册" name="register" />
      </el-tabs>

      <el-form label-position="top" size="large" @submit.prevent="submit">
        <el-form-item label="用户名">
          <el-input v-model="form.username" autocomplete="username" placeholder="请输入用户名" />
        </el-form-item>

        <el-form-item label="密码">
          <el-input
            v-model="form.password"
            type="password"
            show-password
            placeholder="至少 6 位"
            :autocomplete="mode === 'login' ? 'current-password' : 'new-password'"
          />
        </el-form-item>

        <template v-if="mode === 'register'">
          <el-form-item label="身份">
            <el-radio-group v-model="form.role">
              <el-radio-button value="student">学生</el-radio-button>
              <el-radio-button value="teacher">教师</el-radio-button>
            </el-radio-group>
          </el-form-item>
          <el-form-item v-if="form.role === 'teacher'" label="教师邀请码">
            <el-input v-model="form.inviteCode" type="password" autocomplete="off" placeholder="请向管理员获取" />
          </el-form-item>
          <el-form-item label="显示名（可选）">
            <el-input v-model="form.displayName" placeholder="例如：李同学" />
          </el-form-item>
        </template>

        <el-button type="primary" class="submit" :loading="submitting" native-type="submit">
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
.login-page{grid-template-columns:minmax(0,490px) minmax(0,440px);justify-content:center;align-content:center;align-items:stretch;place-items:stretch;background:radial-gradient(ellipse at 20% 20%,var(--app-primary-weak),transparent 60%),var(--app-bg)}
.welcome{background:var(--ai-gradient);color:white;display:flex;flex-direction:column;justify-content:center;padding:36px 40px;border-radius:24px 0 0 24px}
.name{font-weight:bold;font-size:23px;display:flex;gap:12px;align-items:center}
.welcome svg:not(.el-icon svg){margin:auto 0;width:100%}
.welcome h2{font-size:26px;margin:20px 0 0}
.welcome p{margin:8px 0 0;color:#eff4ff}
.login-card{max-width:none;min-width:0;padding:42px 40px 32px;border-radius:0 24px 24px 0;box-shadow:0 14px 45px #1b2e670e}
h1{font-size:26px}.sub{font-size:14px}.submit{height:46px}
.demo{display:flex;gap:10px;flex-wrap:wrap;align-items:center}
@media(max-width:760px){.login-page{grid-template-columns:minmax(0,440px);padding:16px}.welcome{display:none}.login-card{padding:28px 22px;border-radius:20px}}
</style>
