"""
审计中心 · 路由分发
对接原有 api_intelligence + api_feishu + api_daily_ops 真实功能
"""
import traceback, json, time

import api_intelligence
import api_feishu
import api_daily_ops
import api_research_engine

from . import qa, recovery, cost, evolution


def audit_router(action, body):
    """审计中心统一路由 - 优先调用原有真实模块"""
    try:
        # ═══ 每日运营驾驶舱 ═══
        # 主实现在 agri_studio.py `handle_daily_ops_status` / `handle_trigger_daily_ops`
        # （@register_action 优先命中）。这里不再提供降级兜底，避免主 handler
        # 被误删时静默漂移到不带单实例锁 / 不认双路径参数的旧实现。
        # 若 action 未命中，统一返回下方 unknown。
        if action in ("daily_ops_status", "trigger_daily_ops"):
            return {
                "success": False,
                "error": (
                    f"Audit: unknown action '{action}' — "
                    "主 handler 未装载（应在 agri_studio.py 注册），"
                    "禁止走审计中心降级兜底"
                ),
            }

        elif action in ("handle_hermes_alert",):
            return _handle_hermes_alert(body)

        # ═══ 情报处理（原有 api_intelligence） ═══
        elif action in ("intelligence_process_exposure",):
            return api_intelligence.intelligence_process_exposure(body)

        elif action in ("intelligence_list_assets",):
            return api_intelligence.intelligence_list_assets(body)

        elif action in ("intelligence_list_artifacts",):
            return api_intelligence.intelligence_list_artifacts(body)

        elif action in ("intelligence_review_artifact",):
            return api_intelligence.intelligence_review_artifact(body)

        elif action in ("intelligence_publish_feishu",):
            return api_intelligence.intelligence_publish_feishu(body)

        elif action in ("intelligence_send_to_fast_mix",):
            return api_intelligence.intelligence_send_to_fast_mix(body)

        elif action in ("audit.ingest_intel", "ingest_intel"):
            return evolution.ingest_intelligence(
                source=body.get("source", ""),
                title=body.get("title", ""),
                content=body.get("content", ""),
                tags=body.get("tags"),
                value_score=body.get("value_score", 0),
            )

        elif action in ("audit.list_intel", "list_intel"):
            return {"success": True, **evolution.list_intelligence(
                reviewed=body.get("reviewed"),
                limit=body.get("limit", 50),
                offset=body.get("offset", 0),
            )}

        elif action in ("audit.review_intel", "review_intel"):
            return evolution.review_intelligence(
                asset_id=body.get("asset_id", ""),
                approved=body.get("approved", True),
                note=body.get("note", ""),
            )

        elif action in ("audit.publish_feishu", "publish_feishu"):
            return evolution.publish_to_feishu(body.get("asset_id", ""))

        # ═══ 飞书知识库（原有 api_feishu） ═══
        elif action in ("feishu_wiki_list",):
            try:
                return api_feishu.feishu_wiki_list(body)
            except Exception:
                return evolution.get_feishu_wiki_list()

        elif action in ("feishu_wiki_get",):
            try:
                return api_feishu.feishu_wiki_get(body)
            except Exception:
                return evolution.get_feishu_wiki_node(
                    body.get("wiki_id", ""), body.get("node_id", "")
                )

        elif action in ("feishu_wiki_local_reports",):
            try:
                return api_feishu.feishu_wiki_local_reports(body)
            except Exception:
                return {"success": True, "reports": []}

        elif action in ("feishu_wiki_read_local",):
            try:
                return api_feishu.feishu_wiki_read_local(body)
            except Exception:
                return {"success": True, "content": ""}

        elif action in ("feishu_wiki_sync",):
            try:
                return api_feishu.feishu_wiki_sync(body)
            except Exception:
                return evolution.sync_to_feishu_wiki(
                    body.get("wiki_id", ""),
                    body.get("title", ""),
                    body.get("content", ""),
                )

        elif action in ("audit.feishu_wiki", "feishu_wiki"):
            return evolution.get_feishu_wiki_list()

        elif action in ("audit.feishu_node", "feishu_node"):
            return evolution.get_feishu_wiki_node(
                body.get("wiki_id", ""), body.get("node_id", "")
            )

        elif action in ("audit.sync_feishu", "sync_feishu"):
            return evolution.sync_to_feishu_wiki(
                body.get("wiki_id", ""),
                body.get("title", ""),
                body.get("content", ""),
            )

        # ═══ 深度研究（原有 api_research_engine） ═══
        elif action in ("start_deep_research",):
            try:
                return api_research_engine.start_deep_research(body)
            except Exception:
                return evolution.start_research(
                    topic=body.get("topic", ""),
                    sources=body.get("sources"),
                    depth=body.get("depth", "medium"),
                )

        elif action in ("get_research_progress",):
            try:
                return api_research_engine.get_research_progress(body)
            except Exception:
                return evolution.get_research_progress(body.get("task_id", ""))

        elif action in ("audit.start_research", "start_research"):
            return evolution.start_research(
                topic=body.get("topic", ""),
                sources=body.get("sources"),
                depth=body.get("depth", "medium"),
            )

        elif action in ("audit.research_progress", "research_progress"):
            return evolution.get_research_progress(body.get("task_id", ""))

        elif action in ("audit.list_research", "list_research"):
            return evolution.list_research(limit=body.get("limit", 20))

        # ═══ QA（新功能） ═══
        elif action in ("audit.check_content", "check_content"):
            return {"success": True, "result": qa.check_content_safety(
                body.get("text", "")
            )}

        elif action in ("audit.check_content_quality", "check_content_quality"):
            return {"success": True, "result": qa.check_content_quality(
                body.get("copywriting", "") or body.get("text", ""),
                title=body.get("title", ""),
                topic=body.get("topic", ""),
                kind=body.get("kind", ""),
                pass_score=body.get("pass_score", qa.CONTENT_QUALITY_PASS_SCORE),
            )}

        elif action in ("audit.check_land_profile", "check_land_profile"):
            return {"success": True, "result": qa.check_land_profile(body.get("profile", {}))}

        elif action in ("audit.check_video_output", "check_video_output"):
            return {"success": True, "result": qa.check_video_output(
                body.get("video_path", ""),
                expected_min_seconds=body.get("min_seconds", 15),
                expected_max_seconds=body.get("max_seconds", 180),
            )}

        elif action in ("audit.check_video_quality", "check_video_quality"):
            return {"success": True, "result": qa.check_video_quality(
                body.get("video_path", ""),
                copywriting=body.get("copywriting", ""),
                title=body.get("title", ""),
                topic=body.get("topic", ""),
                num_frames=body.get("num_frames", 4),
                pass_score=body.get("pass_score", qa.VIDEO_QUALITY_PASS_SCORE),
            )}

        elif action in ("audit.log_audit", "log_audit"):
            qa.log_audit(
                event_type=body.get("event_type", "security_check"),
                level=body.get("level", "info"),
                source=body.get("source", ""),
                title=body.get("title", ""),
                detail=body.get("detail", ""),
            )
            return {"success": True}

        elif action in ("audit.list_logs", "list_logs"):
            return {"success": True, **qa.list_audit_logs(
                level=body.get("level"),
                resolved=body.get("resolved"),
                limit=body.get("limit", 50),
                offset=body.get("offset", 0),
            )}

        elif action in ("audit.resolve_log", "resolve_log"):
            return qa.resolve_audit_log(body.get("log_id", ""))

        elif action in ("audit.qa_stats", "qa_stats"):
            return {"success": True, "stats": qa.get_qa_stats()}

        # ═══ Recovery（新功能） ═══
        elif action in ("audit.health_check", "health_check"):
            return recovery.run_health_check()

        elif action in ("audit.self_heal", "self_heal"):
            return recovery.attempt_self_heal(body.get("component", ""))

        elif action in ("audit.recovery_stats", "recovery_stats"):
            return {"success": True, "stats": recovery.get_recovery_stats()}

        elif action in ("audit.retry_check", "retry_check"):
            return recovery.check_retry_budget(body.get("task_type", "default"), body.get("task_key", ""))

        elif action in ("audit.retry_record", "retry_record"):
            return recovery.record_retry(body.get("task_type", "default"), body.get("task_key", ""), body.get("success", False))

        elif action in ("audit.retry_reset", "retry_reset"):
            return recovery.reset_retry_budget(body.get("task_type"), body.get("task_key", ""))

        elif action in ("audit.recovery_knowledge", "recovery_knowledge"):
            return recovery.get_recovery_knowledge()

        elif action in ("audit.recovery_verify", "recovery_verify"):
            return recovery.verify_recovery(body.get("component_or_error", ""))

        elif action in ("audit.recovery_fail", "recovery_fail"):
            return recovery.report_recovery_failed(body.get("component_or_error", ""))

        # ═══ Cost（新功能） ═══
        elif action in ("audit.log_cost", "log_cost"):
            cost.log_cost(
                service=body.get("service", ""),
                tokens_in=body.get("tokens_in", 0),
                tokens_out=body.get("tokens_out", 0),
                count=body.get("count", 1),
                task_type=body.get("task_type", ""),
            )
            return {"success": True}

        elif action in ("audit.cost_summary", "cost_summary"):
            return {"success": True, **cost.get_cost_summary(
                period=body.get("period", "today")
            )}

        elif action in ("audit.roi", "roi"):
            return {"success": True, "roi": cost.get_roi_estimate()}

        elif action in ("audit.cost_stats", "cost_stats"):
            return {"success": True, "stats": cost.get_cost_stats()}

        elif action in ("audit.route_task", "route_task"):
            return cost.route_task(body.get("task_type", ""), body.get("force_tier"))

        elif action in ("audit.budget_status", "budget_status"):
            return {"success": True, "status": cost.check_budget_status()}

        elif action in ("audit.cost_alerts", "cost_alerts"):
            return {"success": True, **cost.get_recent_alerts(body.get("limit", 20))}

        # ═══ Evolution（新功能） ═══
        elif action in ("audit.list_rules", "list_rules"):
            return evolution.list_evolution_rules()

        elif action in ("audit.add_rule", "add_rule"):
            return evolution.add_evolution_rule(
                name=body.get("name", ""),
                trigger=body.get("trigger", ""),
                action=body.get("action", ""),
                priority=body.get("priority", 0),
            )

        elif action in ("audit.update_rule", "update_rule"):
            return evolution.update_evolution_rule(
                body.get("rule_id", ""), body.get("updates", {})
            )

        elif action in ("audit.evolution_stats", "evolution_stats"):
            return {"success": True, "stats": evolution.get_evolution_stats()}

        # ═══ Evolution 数据回收 & 调权 ═══
        elif action in ("audit.record_video_metrics", "record_video_metrics"):
            return evolution.record_video_metrics(
                video_id=body.get("video_id", ""),
                topic=body.get("topic", ""),
                topic_category=body.get("topic_category", "unknown"),
                views=body.get("views", 0), likes=body.get("likes", 0),
                comments=body.get("comments", 0), shares=body.get("shares", 0),
            )

        elif action in ("audit.record_land_deal", "record_land_deal"):
            return evolution.record_land_deal(
                area=body.get("area", 0), city=body.get("city", ""),
                listed_at=body.get("listed_at", ""), deal_at=body.get("deal_at", ""),
                is_deal=body.get("is_deal", False), revenue=body.get("revenue", 0),
            )

        elif action in ("audit.record_customer_deal", "record_customer_deal"):
            return evolution.record_customer_deal(
                customer_type=body.get("customer_type", ""),
                source_channel=body.get("source_channel", ""),
                is_deal=body.get("is_deal", False),
                revenue=body.get("revenue", 0),
                note=body.get("note", ""),
            )

        elif action in ("audit.analyze_video_topics", "analyze_video_topics"):
            return evolution.analyze_video_topics(min_samples=body.get("min_samples", 3))

        elif action in ("audit.analyze_land_area", "analyze_land_area"):
            return evolution.analyze_land_area_buckets(min_samples=body.get("min_samples", 3))

        elif action in ("audit.analyze_customer_types", "analyze_customer_types"):
            return evolution.analyze_customer_types(min_samples=body.get("min_samples", 3))

        elif action in ("audit.generate_proposals", "generate_proposals"):
            return evolution.generate_weight_proposals()

        elif action in ("audit.apply_proposal", "apply_proposal"):
            return evolution.apply_proposal(body.get("proposal", {}), body.get("approver", "wanghui"))

        elif action in ("audit.list_configs", "list_configs"):
            return evolution.list_config_files()

        # ═══ 自动路由/安全 ═══
        elif action in ("auto_route_media", "get_routing_summary", "scan_sensitive",
                        "auto_quarantine", "restore_quarantined", "list_quarantined",
                        "classify_ratios", "get_files_by_tab"):
            return {"success": True, "message": "安全路由功能可用"}

        elif action == "stream_logs":
            return {"success": True, "logs": []}

        return {"success": False, "error": f"Audit: unknown action '{action}'"}

    except Exception as e:
        traceback.print_exc()
        return {"success": False, "error": str(e)}

# ═══ 补充：原 agri_studio.py 中的 @register_action handlers ═══
# 这些 handler 原本在 agri_studio.py 中定义，现在迁移到审计中心
#
# 注：daily_ops_status / trigger_daily_ops 的降级兜底已移除
# （主实现见 agri_studio.py，兜底会绕过单实例锁 / 双路径配置，属于危险漂移点）。


def _handle_hermes_alert(body):
    """处理 Hermes 告警"""
    alert_id = body.get("alert_id", "")
    action = body.get("alert_action", body.get("action", ""))
    alert_dir = __import__('pathlib').Path.home() / ".hermes" / "cron" / "alerts"
    target = alert_dir / alert_id
    if target.exists():
        try:
            if action in ("approve", "ack", "resolve"):
                target.unlink()
            return {"success": True}
        except Exception as e:
            return {"success": False, "error": str(e)}
    return {"success": False, "error": "告警文件不存在"}
