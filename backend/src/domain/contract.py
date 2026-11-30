"""Input contract for 机械钟走时录波复听."""
from pydantic import BaseModel, ConfigDict, Field


SLUG = 'yangyang-clock-wavelet'
TITLE = '机械钟走时录波复听'
METHOD = 'Haar 离散小波变换'
TEAM = '观衡钟表修护合作社的四人走时检验台'
WORKFLOW = '台架把每段十六次擒纵间隔录成毫秒残差。逐条人工复听占用台架，平均走时会抵消交替误差，单一峰值也分不清连续偏摆和孤立撞击。'
DOWNSTREAM = '给复听技师交接多尺度能量、压缩信号重建误差和按工位容量截取的复听件单。'
RESOURCE = 'escapement-windows'
SAMPLE_FILE = 'escapement-bench-b06.json'
MIN_ROWS = 35


class Observation(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, allow_inf_nan=False, strict=True)
    id: str = Field(min_length=1, max_length=48, pattern=r"^[A-Za-z0-9._-]+$")
    bench: str = Field(min_length=1, max_length=32, pattern=r"^[A-Za-z0-9._-]+$")
    movement: str = Field(min_length=1, max_length=32, pattern=r"^[A-Za-z0-9._-]+$")
    e01_ms: float = Field(ge=-100, le=100)
    e02_ms: float = Field(ge=-100, le=100)
    e03_ms: float = Field(ge=-100, le=100)
    e04_ms: float = Field(ge=-100, le=100)
    e05_ms: float = Field(ge=-100, le=100)
    e06_ms: float = Field(ge=-100, le=100)
    e07_ms: float = Field(ge=-100, le=100)
    e08_ms: float = Field(ge=-100, le=100)
    e09_ms: float = Field(ge=-100, le=100)
    e10_ms: float = Field(ge=-100, le=100)
    e11_ms: float = Field(ge=-100, le=100)
    e12_ms: float = Field(ge=-100, le=100)
    e13_ms: float = Field(ge=-100, le=100)
    e14_ms: float = Field(ge=-100, le=100)
    e15_ms: float = Field(ge=-100, le=100)
    e16_ms: float = Field(ge=-100, le=100)


class Parameters(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, strict=True)
    keep_details: int = Field(10, ge=1, le=15)


def normalize(rows):
    identifiers = {row["id"] for row in rows}
    if len(identifiers) != len(rows):
        raise ValueError("Observation IDs must be unique within a batch.")
    return rows
