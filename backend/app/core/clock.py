"""沿用容器中已有的 UTC 无时区存储。输出标注偏移，教学日按北京时间划分。"""
from datetime import datetime, timedelta, timezone
from typing import Annotated

from pydantic import AfterValidator

SCHOOL_ZONE = timezone(timedelta(hours=8))


def utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def school_time(value: datetime) -> datetime:
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(SCHOOL_ZONE)


def school_day(value: datetime) -> str:
    return school_time(value).date().isoformat()


SchoolTime = Annotated[datetime, AfterValidator(school_time)]
