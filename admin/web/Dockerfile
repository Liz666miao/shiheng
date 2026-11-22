# 前端构建阶段：兼容 admin/web 尚未生成完成的情况
# - 有 package-lock.json 用 npm ci，只有 package.json 用 npm install
# - 完全没有 package.json 时生成占位页，保证镜像与 compose 可先构建通过
FROM node:20-alpine AS build
WORKDIR /app

COPY . .

RUN if [ -f package-lock.json ]; then \
        npm ci --no-audit --no-fund; \
    elif [ -f package.json ]; then \
        npm install --no-audit --no-fund; \
    fi

RUN if [ -f package.json ]; then \
        npm run build; \
    else \
        mkdir -p dist && \
        printf '%s\n' '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><title>食衡管理后台</title></head><body><h1>管理后台尚未构建</h1><p>请先在 admin/web 完成前端工程后重新构建。</p></body></html>' > dist/index.html; \
    fi

# 运行阶段：nginx 托管 dist 并做 SPA fallback
FROM nginx:1.27-alpine

COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html

EXPOSE 80

HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
    CMD wget -q -O /dev/null http://127.0.0.1/admin-health || exit 1
