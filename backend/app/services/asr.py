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

    model = _get_model()
    raw_segments, _info = model.transcribe(
        str(path),
        language=language,
        vad_filter=True,
        initial_prompt=INITIAL_PROMPT,
        beam_size=1,
    )

    segments: list[Segment] = []
    for item in raw_segments:  # 生成器，遍历时才开始真正解码
        text = _fix_terms(item.text.strip())
        if text:
            segments.append(Segment(start=float(item.start), end=float(item.end), text=text))
    return segments
