"""检定台走时判定领域。

规则要点（见各模块文档字符串）：

* 以检定台为零点，用同一机芯的换台均值差及误差上限，通过差分约束系统
  估计各检定台偏差的可行区间；解不出的台记为待定。
* 用机芯最偏的修正均值（修正区间端点）对照原限判定：所有可能值都在原限
  内才合格，全越限才超限，跨限或台差待定则待定。
* 换台记录、测量测值均版本化落账，更正只追加新版本，历史读数可回读。
* 改判件暂停走时交接，重签后按新判定办理；同批未改判的照常交接。
* 更正与签发共用一把账本锁，签发以当时已落账的测值为准。

本包只依赖 Python 标准库，便于在没有数据库与 Web 框架的情况下直接验证。
"""
from src.domain.timing.interval import Interval
from src.domain.timing.models import Limit, Reading, Transfer
from src.domain.timing.bias import BiasResult, estimate_bias
from src.domain.timing.judge import MovementVerdict, judge_movement, judge_snapshot
from src.domain.timing.ledger import Ledger, SignedResult, TransferHistory, ReadingHistory

__all__ = [
    "Interval",
    "Limit",
    "Reading",
    "Transfer",
    "BiasResult",
    "estimate_bias",
    "MovementVerdict",
    "judge_movement",
    "judge_snapshot",
    "Ledger",
    "SignedResult",
    "TransferHistory",
    "ReadingHistory",
]
