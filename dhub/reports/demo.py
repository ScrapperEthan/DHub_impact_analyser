"""Build the offline Frequency Cap report from the evidence read in this run."""

from .impact import Report
from .locale import ReportLocale, report_text

DEMO_REQUIREMENT = (
    "Mandatory outbound campaigns should no longer bypass the frequency cap, "
    "even when Allow mandate campaign override is enabled."
)
DEMO_REQUIREMENT_ZH = "即使启用了 Allow mandate campaign override，出站 Mandatory Campaign 也必须遵守频控上限。"


def demo_report(evidence: dict[str, dict], locale: ReportLocale) -> Report:
    by_page = {row.get("page_id"): key for key, row in evidence.items()}
    by_path = {row.get("path"): key for key, row in evidence.items()}
    fd, settings = by_page.get("DEMO-FD2"), by_page.get("DEMO-SETTINGS")
    freq = by_path.get("decision/frequency.py")
    inbound, outbound = by_path.get("decision/inbound.py"), by_path.get("decision/outbound.py")
    config, tests = by_path.get("config/global_settings.json"), by_path.get("tests/test_frequency.py")
    delivery = by_path.get("channel/delivery.py")

    def text(english: str, chinese: str) -> str:
        return report_text(locale, english, chinese)

    def refs(*keys):
        return [key for key in keys if key]

    def item(item_id, kind, target, effect, reason, keys, *, verified=False, related=()):
        return {
            "id": item_id, "kind": kind, "target": target, "effect": effect, "reason": reason,
            "evidence_ids": keys, "related_item_ids": list(related),
            "status": "confirmed" if verified else "potential" if keys else "unknown",
        }

    def check(module_id, role, status, scope, impact, *, scenarios=()):
        return {
            "check_id": f"{module_id}-{role.upper()}", "role": role, "status": status,
            "conclusion": impact["reason"], "scope": scope, "impact_item_ids": [impact["id"]],
            "evidence_ids": impact["evidence_ids"], "regression_scenario_ids": list(scenarios),
        }

    def scenario(number, name, given, when, before, proposed, keys, *, existing=False):
        return {
            "id": f"S{number}", "name": name, "given": given, "when": when,
            "before": before, "proposed": proposed, "evidence_ids": keys,
            "existing_test_ids": ["Test"] if existing and tests else [],
        }

    decision = item(
        "P5", "process", text("P5 Step 18 · Frequency Cap", "P5 第 18 步 · 频控"), "direct_change",
        text("Outbound Mandatory Campaigns above the cap would be blocked.", "超过频控上限的出站 Mandatory Campaign 将被拦截。"),
        refs(fd, freq), verified=bool(fd and freq),
    )
    rule = item(
        "Rule", "business_rule", text("Mandatory Campaign exemption", "Mandatory Campaign 豁免"), "direct_change",
        text("Remove the existing exemption for the Outbound channel.", "移除出站渠道现有的频控豁免。"),
        refs(fd), verified=bool(fd), related=("P5",),
    )
    code = item(
        "Code", "code", text("Shared Frequency Cap implementation and channel entry points", "共用频控实现与渠道入口"), "verify",
        text("Both channels call the same function. Verify that the change is isolated to Outbound.",
             "两个渠道共用同一个函数，需要验证改动仅作用于出站。"),
        refs(freq, inbound, outbound), related=("Rule",),
    )
    settings_impact = item(
        "Config", "configuration", "Allow mandate campaign override", "verify",
        text("Verify how the override applies to each channel and confirm the separate Quiet Time configuration.",
             "核对覆盖设置在各渠道的适用条件，并检查独立的静默期配置。"),
        refs(settings, config, freq), related=("Rule",),
    )
    test = item(
        "Test", "test", text("Frequency Cap regression tests", "频控回归测试"), "verify",
        text("Review existing allow assertions and cover the new Outbound rule and existing Inbound behavior.",
             "核对现有放行断言，回归新的出站规则和已有的入站行为。"),
        refs(tests), related=("Code",),
    )
    downstream = item(
        "Delivery", "downstream", text("Outbound candidates and delivery", "出站候选与触达"), "indirect_effect",
        text("Blocking campaigns may reduce the candidate list passed to delivery.", "拦截活动可能减少传给触达服务的候选活动。"),
        refs(outbound, delivery), related=("P5",),
    )
    enter_outbound = text("Evaluate the outbound candidate.", "评估出站候选活动。")
    allowed = text("Allowed", "放行")
    blocked = text("Blocked", "拦截")
    channel_scope = text("Outbound Mandatory Campaigns; Inbound regression", "出站 Mandatory Campaign，入站行为需回归")
    follow_up = text(
        "Verify later Feature Drops, the deployed version, and channel-specific exceptions against project sources.",
        "结合项目资料核对后续 Feature Drop、部署版本和各渠道例外。",
    )
    boe_gap = text(
        "Check the project sources for BOE simulation and outbound batch behavior under the changed frequency rule.",
        "在项目资料中核对频控规则变更对 BOE 模拟和出站批处理的影响。",
    )
    return Report.model_validate({
        "requirement_summary": text(
            "Outbound Mandatory Campaigns must respect the Frequency Cap even when the override is enabled.", DEMO_REQUIREMENT_ZH,
        ),
        "summary": text(
            "The proposed change affects P5 Step 18. Preserve Inbound behavior where both channels use the same implementation.",
            "拟议变更影响 P5 第 18 步。入站和出站共用实现，需要验证原有入站行为。",
        ),
        "assumptions": [text(
            "This demo uses synthetic data and covers the Outbound Frequency Cap decision.", "本示例使用合成资料，评估出站频控决策。",
        )],
        "current_support": {
            "status": "change_required" if fd and freq else "unknown",
            "reason": text("The demo code bypasses the cap when the override is enabled.", "示例代码在覆盖开关开启时绕过频控。")
            if fd and freq else text("More evidence is needed on the rule and its implementation.", "规则和实现仍需更多证据。"),
            "evidence_ids": refs(fd, freq),
        },
        "impact_items": [decision, rule, code, settings_impact, test, downstream],
        "regression_scenarios": [
            scenario(1, text("Outbound Mandatory above the cap with override enabled", "出站强制活动超频，且开启覆盖开关"),
                     text("override=on, cap exceeded", "覆盖开关开启，已超过频控上限"), enter_outbound,
                     allowed, blocked, refs(fd, freq, tests), existing=True),
            scenario(2, text("Outbound Mandatory above the cap with override disabled", "出站强制活动超频，且关闭覆盖开关"),
                     text("override=off, cap exceeded", "覆盖开关关闭，已超过频控上限"), enter_outbound,
                     blocked, blocked, refs(freq)),
            scenario(3, text("Outbound Mandatory within the cap", "出站强制活动未超频"),
                     text("cap not exceeded", "未超过频控上限"), enter_outbound, allowed, allowed, refs(freq)),
            scenario(4, text("Outbound Marketing above the cap", "出站营销活动超频"),
                     text("cap exceeded", "已超过频控上限"), enter_outbound, blocked, blocked, refs(freq)),
            scenario(5, text("Inbound Mandatory above the cap with override enabled", "入站强制活动超频，且开启覆盖开关"),
                     text("override=on, cap exceeded", "覆盖开关开启，已超过频控上限"),
                     text("Evaluate the inbound candidate.", "评估入站候选活动。"),
                     allowed, allowed, refs(inbound, freq, tests), existing=True),
        ],
        "coverage": [text("Synthetic FD2 and settings pages, and two synthetic repositories.", "合成 FD2 页面、设置页及两个示例仓库。")],
        "open_questions": [follow_up],
        "checklist_assessment": {
            "requirement_info": {"scope": channel_scope},
            "modules": [
                {"module_id": "M01", "checks": [check("M01", "Dev", "potential", channel_scope, settings_impact)]},
                {"module_id": "M03", "checks": [check(
                    "M03", "Dev", "potential", text("Synthetic delivery consumer", "示例触达消费者"), downstream,
                )]},
                {"module_id": "M05", "checks": [
                    check("M05", "BA", "impacted", channel_scope, decision),
                    check("M05", "Dev", "potential", channel_scope, code),
                    check("M05", "QA", "potential", channel_scope, test, scenarios=("S1", "S2", "S3", "S4", "S5")),
                ]},
            ],
            "scope_summary": {
                "configuration": [{
                    "target": settings_impact["target"], "effect": "verify", "reason": settings_impact["reason"],
                    "impact_item_ids": ["Config"], "evidence_ids": settings_impact["evidence_ids"],
                }],
            },
            "open_questions": [{"question": boe_gap, "module_ids": ["M03", "M04"], "follow_up_role": "Dev"}],
            "dependencies": [{
                "question": downstream["reason"], "module_ids": ["M03", "M05"],
                "contract": text("Outbound candidate list", "出站候选列表"), "follow_up_role": "Dev",
                "evidence_ids": downstream["evidence_ids"],
            }],
        },
    })
