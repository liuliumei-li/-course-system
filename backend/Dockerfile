# 后端镜像：FastAPI + LibreOffice + Python 依赖
#
# 为什么不用 alpine：onnxruntime / ctranslate2 / av 在 musl 上要么没有 wheel，
# 要么要现场编译，构建时间翻几倍还容易失败。slim 是 glibc，直接用官方 wheel。
FROM python:3.14-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# ---- 系统依赖 ----
# libreoffice-impress / writer：把 PPTX / DOCX 转成 PDF 以便在线预览
# fonts-noto-cjk：**没有中文字体时，转出来的 PDF 中文全是方框**，
#   而解析和检索都正常，只有预览坏——这种问题极难排查
# libgomp1：onnxruntime 的 OpenMP 运行时，缺了 import 就报错
RUN apt-get update && apt-get install -y --no-install-recommends \
        libreoffice-impress \
        libreoffice-writer \
        fonts-noto-cjk \
        libgomp1 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# 先装依赖再拷代码：改代码时不用重装 400MB 的包
COPY requirements.txt ./

# 国内网络访问 pypi.org 会卡在握手，报 "from versions: none"。
# 换成清华源；要回官方源就 build 时覆盖：
#   docker compose build --build-arg PIP_INDEX_URL=https://pypi.org/simple
ARG PIP_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple
RUN pip install --index-url "$PIP_INDEX_URL" -r requirements.txt

COPY app ./app
COPY scripts ./scripts
COPY eval ./eval
# 演示数据（约 15MB）：容器里也能执行 scripts/load_demo.py
COPY demo_data ./demo_data

# 模型与数据都放 /app/storage，由 compose 挂卷持久化（宿主机已有 730MB 模型，直接复用）
ENV HF_HOME=/app/storage/models

EXPOSE 8000

# 生产不要 --reload：它会监听文件变化重启进程，把正在跑的索引任务掐掉
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
