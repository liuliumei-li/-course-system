"""把 PPTX / DOCX 转成 PDF，供前端内联预览。

为什么转 PDF：
浏览器不能原生渲染 pptx/docx，但内置 PDF 查看器什么都能显示。
转换之后，三种格式共用同一个 iframe 组件，不用为每种格式各写一个查看器；
而且 PDF 有"真实页"，与 location_value（页码）天然对齐。

为什么用 LibreOffice：
它的 headless 模式一行命令搞定，而且是独立进程，不污染 Python 环境
（不会像某些 Python 库那样卡在编译/ABI 上）。

没有安装时本模块返回 None，上层降级为"只能下载原文件"，不影响解析与检索。
"""

import logging
import os
import shutil
import subprocess
import threading
import time
from pathlib import Path

from app.core.config import get_settings

logger = logging.getLogger(__name__)

# 最近一次失败的原始输出。上层（如 docx 解析）会把它拼进错误信息，
# 这样 documents.error_msg 里就能直接看到 LibreOffice 到底报了什么，
# 不必去翻控制台日志。
last_error: str = ""

settings = get_settings()

# LibreOffice 的 headless 模式共用同一份 profile 目录，并发调用会互相干扰，
# 所以串行化。一次只转一个文件，排队没有实际损失。
_LOCK = threading.Lock()

# 常见安装位置 + PATH。Windows 上默认装在 Program Files，中文路径没问题
_CANDIDATES = (
    r"C:\Program Files\LibreOffice\program\soffice.exe",
    r"C:\Program Files (x86)\LibreOffice\program\soffice.exe",
)


def soffice_path() -> str | None:
    """找 soffice 可执行文件；找不到返回 None。"""
    for candidate in _CANDIDATES:
        if Path(candidate).exists():
            return candidate
    return shutil.which("soffice")


def is_available() -> bool:
    return soffice_path() is not None


def _profile_url() -> str:
    """LibreOffice 用户配置目录的 file:// URL。

    必须用正斜杠的 file:/// 形式，Windows 的反斜杠路径它不认。
    """
    profile = settings.storage_dir / ".lo_profile"
    profile.mkdir(parents=True, exist_ok=True)
    return "file:///" + profile.as_posix()


def _child_env() -> dict[str, str]:
    """给 soffice 子进程准备环境变量。

    为什么要改 TEMP：服务进程（uvicorn）继承的 TEMP 指向系统临时目录，
    而这台机器限制了对用户目录的写入，LibreOffice 在里面建临时文件失败后，
    报的是 "source file could not be loaded"——极具误导性，看起来像文件坏了。
    统一指到项目内，问题消失。
    """
    tmp = settings.storage_dir / ".lo_tmp"
    tmp.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env.update({"TMP": str(tmp), "TEMP": str(tmp), "TMPDIR": str(tmp)})
    return env


def to_pdf(source: str | Path) -> Path | None:
    """把 Office 文档转成 PDF，返回产物路径；失败或未安装返回 None。

    产物放在源文件旁边（uploads/{course_id}/{uuid}.pdf）：
    uploads 下的文件名是 uuid，天然不会重名，省去另建目录和防冲突的逻辑。
    """
    source = Path(source)
    soffice = soffice_path()
    if soffice is None or not source.exists():
        return None

    target = source.with_suffix(".pdf")
    # 已经转过且比源文件新，直接复用（重复索引时不重复转换）
    if target.exists() and target.stat().st_mtime >= source.stat().st_mtime:
        return target

    with _LOCK:
        for attempt in range(2):
            try:
                subprocess.run(
                    [
                        soffice,
                        # 关键：指定项目内的 profile 目录。
                        # 不指定时 LibreOffice 要写 %APPDATA%\Roaming\LibreOffice 建自己的
                        # 用户配置，若该目录不可写就会直接 "Fatal Error: 无法启动应用程序"。
                        f"-env:UserInstallation={_profile_url()}",
                        "--headless",
                        "--norestore",
                        "--convert-to",
                        "pdf",
                        "--outdir",
                        str(source.parent),
                        str(source),
                    ],
                    check=True,
                    timeout=180,
                    capture_output=True,  # 不吞输出的话 LibreOffice 的日志会污染控制台
                    env=_child_env(),     # 关键：给它可写的临时目录
                )
                break
            except subprocess.CalledProcessError as exc:
                # 偶发失败：上一个转换的 soffice 进程还没完全退出时，
                # 新实例用同一个 profile 启动会失败。等 1 秒重试一次通常就好。
                detail = (exc.stderr or b"").decode("utf-8", "ignore")[:300]
                global last_error
                last_error = detail.strip()
                logger.warning("LibreOffice 转换失败（第 %d 次）：%s", attempt + 1, detail)
                if attempt == 0:
                    time.sleep(1.0)
            except Exception as exc:  # noqa: BLE001 —— 转换失败不该让整个索引崩掉
                last_error = f"{type(exc).__name__}: {exc}"
                logger.warning("LibreOffice 调用异常：%s", exc)
                break

    # 不管上面怎么结束，产物存在就算成功（重试时可能已经生成了）
    if target.exists():
        last_error = ""
        return target
    return None
