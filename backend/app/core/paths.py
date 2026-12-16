"""storage 内文件的路径解析。

数据库里存**相对 storage 的路径**（如 `uploads/1/abc.pdf`）。
绝对路径只在本机有意义：换一台机器、或者进 Docker 容器（`/app/storage`）
之后，`D:\\...\\backend\\storage\\...` 这种字符串就找不到文件了。

早期的数据存的是绝对路径，所以读取时要做兼容——见 `resolve_storage_path`。
"""

from pathlib import Path

from app.core.config import get_settings


def resolve_storage_path(raw: str) -> Path:
    """把数据库里的路径还原成当前机器上的绝对路径（不保证文件存在）。"""
    if not raw:
        return Path()

    settings = get_settings()
    path = Path(raw)

    if path.is_absolute():
        if path.exists():
            return path
        # 旧数据：绝对路径来自另一台机器（或容器外）。取最后一个 storage
        # 之后的片段，拼到当前 storage_dir 下。例：
        #   D:\project\backend\storage\uploads\1\x.pdf → {storage}/uploads/1/x.pdf
        parts = path.parts
        for index in range(len(parts) - 1, -1, -1):
            if parts[index].lower() == "storage":
                return settings.storage_dir.joinpath(*parts[index + 1 :])
        return path  # 连 storage 段都没有，只能原样返回

    return settings.storage_dir / path


def to_storage_relative(path: Path | str) -> str:
    """写入数据库前，把 storage 内的绝对路径转成相对路径（POSIX 风格）。

    不在 storage 内的路径（理论上不会出现）原样保留，避免静默丢信息。
    """
    settings = get_settings()
    p = Path(path)
    try:
        return p.resolve().relative_to(settings.storage_dir.resolve()).as_posix()
    except ValueError:
        return str(p)
