# 前端镜像：多阶段构建
#   阶段一 node：装依赖 + 打包静态文件
#   阶段二 nginx：只保留 dist，镜像从 ~1GB 降到 ~60MB

# ---------- 构建 ----------
FROM node:24-alpine AS build

WORKDIR /app

# 先拷 package.json / lock 再装依赖：代码改了能命中缓存，不用重装 node_modules
COPY package.json package-lock.json ./

# 同样受国内网络影响：registry.npmjs.org 连不上就用 npmmirror。
# replace-registry-host=always 让 npm 忽略 lock 里写死的 npmjs 地址，
# 否则它仍然会去官方源拉（lock 文件里每条依赖都带 resolved 字段）。
ARG NPM_REGISTRY=https://registry.npmmirror.com
RUN npm ci --registry="$NPM_REGISTRY" --replace-registry-host=always

COPY . .
RUN npm run build

# ---------- 运行 ----------
FROM nginx:alpine

# 覆盖默认配置：加 /api 反向代理与 SPA 回退
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html

EXPOSE 80
