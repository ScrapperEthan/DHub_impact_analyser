"""Supported report languages and fixed report messages."""

from typing import Literal

ReportLocale = Literal["en", "zh-CN"]


def report_text(locale: ReportLocale, english: str, chinese: str) -> str:
    return chinese if locale == "zh-CN" else english


_LIMITATION_PREFIXES = (
    ("The run reached its time limit", "本次运行已达到时限。"),
    ("The run reached the limit of 50 source tool calls", "本次运行已达到 50 次资料工具调用上限。"),
    ("The run reached the limit of 50 investigator assignments", "本次运行已达到 50 次调查派单上限。"),
    ("The Confluence snapshot is unavailable", "Confluence 文档快照不可用。"),
    ("Some pages in the Confluence snapshot are unavailable", "Confluence 快照有部分页面不可用，请查看跳过页面的记录。"),
    ("No repository snapshot is configured", "本次运行没有配置源码仓库快照。"),
    ("At least one repository snapshot is unavailable", "至少一个源码仓库快照不可用。"),
    ("Some repositories lack a matching CodeGraph index", "部分仓库缺少与提交匹配的 CodeGraph 索引，调用关系以可用源码为准。"),
    ("The offline report covers the built-in example", "离线报告仅支持内置示例。其他需求需要连接模型网关。"),
    ("The model did not produce a valid report", "模型未生成有效报告，请查看已有证据与调查记录。"),
)


def report_limitations(locale: ReportLocale, messages: list[str]) -> list[str]:
    if locale == "en":
        return messages
    localized = []
    for message in messages:
        translation = next((text for prefix, text in _LIMITATION_PREFIXES if message.startswith(prefix)), None)
        if translation is None:
            label, separator, _ = message.partition(" · ")
            translation = (
                f"调查受限（{label}），请查看调查记录中的原始原因。"
                if separator and label.isascii() and label.isidentifier()
                else "部分调查未完成，请查看调查记录中的范围与原因。"
            )
        if translation not in localized:
            localized.append(translation)
    return localized
