"""视频转写：faster-whisper 封装。

两个容易踩的点：

1. **导入顺序**：必须先 `from app.core.config import ...`，再 `import faster_whisper`。
   因为 config 在导入时把 HF_HOME 指到项目内，而 huggingface_hub 在导入时就读取它。
   顺序反了，模型还是会往 %USERPROFILE%/.cache 下，然后下载失败。

2. **模型只加载一次**：WhisperModel 初始化要读几百 MB 权重，
   放在模块级懒加载里，之后每次转写都复用同一个实例。

另外还处理了两件环境相关的事：
  - PyAV 19 删掉了 metadata_errors 参数，加兼容垫片（见下）
  - Whisper 对中文同音词容易错，加一张小术语表做纠正
"""

import hashlib
import json
import threading
from dataclasses import dataclass
from pathlib import Path

from app.core.config import get_settings  # isort:skip  必须在 faster_whisper 之前

import av
from faster_whisper import WhisperModel

# ---- PyAV 兼容垫片 ----
# faster-whisper 1.2.1 调用 av.open(..., metadata_errors="ignore")，
# 而 PyAV 19 把这个参数删掉了，直接调用会 TypeError。
# 这里包一层：有该参数就丢掉（它只影响元数据异常时"忽略"还是"报错"，
# 对正常 mp4 没有区别）；不去 pin 旧版本，是为了不锁死依赖。
_av_open = av.open


def _compat_open(*args, **kwargs):
    kwargs.pop("metadata_errors", None)
    return _av_open(*args, **kwargs)


av.open = _compat_open

settings = get_settings()

_model: WhisperModel | None = None
_model_lock = threading.Lock()

# 转写全局串行。
#
# 为什么必须加：WhisperModel 一次推理会吃几百 MB 内存 + 全核 CPU。
# 两个视频同时索引时，如果没有这把锁，会同时起两个推理，
# 内存翻倍、CPU 互相抢，机器直接卡死（转写本身也不会因此变快）。
# 队列化的代价是"第二个视频等第一个转完"，这在课件场景完全可接受。
_TRANSCRIBE_LOCK = threading.Lock()

# 给模型的"上下文提示"：带上课程高频术语，能明显降低专有名词的错字率
# （比如把"用例图"识别成"用力图"）。
INITIAL_PROMPT = (
    "以下是软件工程课程的教学内容，涉及需求工程、需求获取、用例图、UML、"
    "软件过程、瀑布模型、敏捷开发、软件测试、黑盒测试、白盒测试。"
)

# 转写后的术语纠正表：左边是 Whisper 常错成的同音词，右边是正确写法。
#
# 只收"多字且在本课程语境下几乎不可能另有含义"的词，避免误伤——
# 例如 "人数" 就不收（"参与人数"是正常表达），而 "举行"→"矩形" 在本课程里
# 只可能指图形，可以放心替换。
TERM_FIXES = {
    "用力图": "用例图",     # 必须先于"用力"处理
    "用力": "用例",         # "用一些用力来描述" → "用一些用例来描述"
    "举行": "矩形",
    "帐户": "账户",         # 先统一"帐/账"，后面的组合纠正才生效
    "账户鱼": "账户余额",
    "鱼鹅": "余额",
}


def _fix_terms(text: str) -> str:
    for wrong, right in TERM_FIXES.items():
        if wrong != right:
            text = text.replace(wrong, right)
    return text


@dataclass
class Segment:
    """一段带时间戳的转写文本。"""
    start: float   # 起始秒数
    end: float
    text: str


def _get_model() -> WhisperModel:
    """懒加载模型。首次调用会下载权重（small 约 480MB）。"""
    global _model
    with _model_lock:
        if _model is None:
            settings.models_dir.mkdir(parents=True, exist_ok=True)
            _model = WhisperModel(
                settings.asr_model,
                device=settings.asr_device,
                compute_type=settings.asr_compute_type,
                download_root=str(settings.models_dir),  # 显式指定，双保险
            )
    return _model


def is_available() -> bool:
    try:
        import faster_whisper  # noqa: F401
        return True
    except Exception:  # noqa: BLE001
        return False


def transcribe(path: str | Path, language: str = "zh") -> list[Segment]:
    """把音视频转成带时间戳的段落列表。

    vad_filter=True 会自动切断静音，避免把大段空白也切进知识块；
    beam_size=1 是速度与质量的折中——课件讲解不需要 beam search 那么精细。
    """
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"找不到文件：{path}")

    segments: list[Segment] = []
    # 整段（含模型懒加载与解码）都在锁内：raw_segments 是生成器，
    # 真正的解码发生在遍历它的时候，所以遍历也必须留在锁里。
    with _TRANSCRIBE_LOCK:
        model = _get_model()
        raw_segments, _info = model.transcribe(
            str(path),
            language=language,
            vad_filter=True,
            initial_prompt=INITIAL_PROMPT,
            beam_size=1,
        )
        for item in raw_segments:
            text = _fix_terms(item.text.strip())
            if text:
                segments.append(
                    Segment(start=float(item.start), end=float(item.end), text=text)
                )
    return segments


def cache_key() -> str:
    """转写结果的"配方指纹"。

    只要其中之一变了，旧缓存就必须作废：
      - 模型换了（small → medium，结果不同）
      - 术语表改了（上次加了"用力→用例"，旧缓存里的错字还在）
    源文件变化用 mtime 判断，不放进这里。
    """
    payload = json.dumps(
        {"model": settings.asr_model, "lang": "zh", "fixes": TERM_FIXES},
        sort_keys=True,
        ensure_ascii=False,
    )
    return hashlib.sha1(payload.encode("utf-8")).hexdigest()[:12]


def _cache_file(media: Path) -> Path:
    """缓存文件放在源视频旁边：{uuid}.transcript.json。

    用文件名而不是 document_id 做键：源文件被删时缓存跟着走，
    不会在数据库里留下悬空引用。
    """
    return media.with_suffix(".transcript.json")


def transcribe_cached(path: str | Path, force: bool = False) -> list[Segment]:
    """带缓存的转写。

    为什么必须有缓存：视频转写是整条链路里最贵的一步（6 分钟视频约 5 分钟 CPU）。
    没有缓存时，点一次"重建索引"就要重跑一遍——而重建的常见原因
    （改了切块参数、装了 LibreOffice）根本不影响转写结果。
    """
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"找不到文件：{path}")

    cache = _cache_file(path)
    key = cache_key()

    if not force and cache.exists() and cache.stat().st_mtime >= path.stat().st_mtime:
        try:
            data = json.loads(cache.read_text(encoding="utf-8"))
            if data.get("key") == key:
                return [Segment(**item) for item in data["segments"]]
        except Exception:  # noqa: BLE001 —— 缓存坏了就当没有，重新转
            pass

    segments = transcribe(path)
    try:
        cache.write_text(
            json.dumps(
                {"key": key, "segments": [s.__dict__ for s in segments]},
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
    except OSError:
        pass  # 写缓存失败不影响本次结果
    return segments
