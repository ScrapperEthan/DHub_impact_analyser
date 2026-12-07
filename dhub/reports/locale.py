"""Supported report languages and fixed report messages."""

import re
from typing import Literal

ReportLocale = Literal["en", "zh-CN"]

_FIXED_EXPLANATIONS = {
    "See the original request.": "请查看需求原文。",
    "This run gathered partial evidence. See the sources and trace for details.": "本次运行获得了部分证据，详见资料来源和调查记录。",
    "This run found no traceable document or code evidence.": "本次运行未找到可追溯的文档或源码证据。",
    "This impact needs traceable document or code evidence.": "此影响仍需可追溯的文档或源码证据。",
    "This conclusion needs traceable evidence.": "此结论仍需可追溯的证据。",
    "This potential impact needs evidence or a traceable investigation lead.": "此潜在影响仍需证据或可追溯的调查线索。",
    "The investigation covered the scope of the reviewed checklist items.": "调查范围以已核查条目列出的范围为准。",
    "No investigation was recorded for this domain.": "本次运行没有此领域的调查记录。",
    "See the investigated scope and its evidence.": "请查看实际调查范围及其证据。",
}


_LIMITATION_PREFIXES = (
    ("The run reached its time limit", "本次运行已达到时限。"),
    ("Source preparation reached its time limit", "资料准备已达到时限，调查未开始。"),
    ("The investigation reached its time limit", "调查已达到时限。"),
    ("The investigation stopped near its time limit", "调查已接近时限，保留当前证据与缺口。"),
    ("The run reached the limit of 50 source tool calls", "本次运行已达到 50 次资料工具调用上限。"),
    ("The run reached the limit of 50 investigator assignments", "本次运行已达到 50 次调查派单上限。"),
    ("The Confluence snapshot is unavailable", "Confluence 文档快照不可用。"),
    ("Some pages in the Confluence snapshot are unavailable", "Confluence 快照有部分页面不可用，请查看跳过页面的记录。"),
    ("No repository snapshot is configured", "本次运行没有配置源码仓库快照。"),
    ("At least one repository snapshot is unavailable", "至少一个源码仓库快照不可用。"),
    ("Some repositories lack a matching CodeGraph index", "部分仓库缺少与提交匹配的 CodeGraph 索引，调用关系以可用源码为准。"),
    ("The offline report covers the built-in example", "离线报告仅支持内置示例。其他需求需要连接模型网关。"),
    ("The offline demo could not normalize", "离线模式无法将该需求可靠地标准化为英文。请提交英文需求或连接模型网关。"),
    ("The requirement could not be normalized", "本次运行未能将需求可靠地标准化为英文，无法开始调查。"),
    ("The model did not produce a valid report", "模型未生成有效报告，请查看已有证据与调查记录。"),
)


def fixed_chinese_explanation(text: str) -> str | None:
    if match := re.fullmatch(r"Evidence records read · (\d+)\.", text):
        return f"已读取证据 {match[1]} 条。"
    return _FIXED_EXPLANATIONS.get(text)


def chinese_limitation(message: str) -> str | None:
    for prefix, translation in _LIMITATION_PREFIXES:
        if message.startswith(prefix):
            return translation
    return None
