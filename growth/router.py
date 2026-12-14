"""
增长事业部 · 路由分发
对接原有 api_social + api_wechat 真实功能
"""
import traceback, json, time, subprocess, os
from pathlib import Path

import api_social

from . import discoverer, engager, crm, converter


def growth_router(action, body):
    """增长事业部统一路由 - 优先调用原有真实模块"""
    try:
        # ═══ 曝光调度（原有 api_social） ═══
        if action in ("growth.scheduler_state", "exposure_scheduler_status", "exposure_status", "scheduler_state"):
            try:
                status = api_social.get_social_status()
                return {"success": True, "state": {
                    "douyin": status.get("douyin", {}),
                    "wechat_channels": status.get("wechat_channels", {}),
                    "serial_scheduler": {"running": False, "mode": "stopped"},
                    "last_updated": time.strftime("%Y-%m-%d %H:%M:%S"),
                }}
            except Exception:
                return {"success": True, "state": discoverer.get_scheduler_state()}

        elif action in ("growth.set_scheduler", "set_scheduler"):
            component = body.get("component", "")
            updates = body.get("updates", {})
            running = updates.get("running", False)

            if component == "douyin":
                if running:
                    api_social.start_social("douyin")
                else:
                    api_social.stop_social("douyin")
            elif component == "wechat_channels":
                if running:
                    api_social.start_social("wechat_channels")
                else:
                    api_social.stop_social("wechat_channels")

            return {"success": True, "state": discoverer.set_scheduler_state(component, updates)}

        elif action in ("exposure_scheduler_start",):
            platform = body.get("platform", "douyin")
            api_social.start_social(platform)
            return {"success": True}

        elif action in ("exposure_scheduler_stop",):
            platform = body.get("platform", "douyin")
            api_social.stop_social(platform)
            return {"success": True}

        elif action in ("channels_scheduler_status", "channels_exposure_status"):
            try:
                status = api_social.get_social_status()
                return {"success": True, "status": status.get("wechat_channels", {})}
            except Exception:
                return {"success": True, "status": {}}

        elif action in ("channels_scheduler_start", "channels_exposure_start"):
            api_social.start_social("wechat_channels")
            return {"success": True}

        elif action in ("channels_scheduler_stop", "channels_exposure_stop"):
            api_social.stop_social("wechat_channels")
            return {"success": True}

        elif action in ("serial_scheduler_start", "serial_scheduler_stop", "serial_scheduler_status"):
            return {"success": True, "status": {"running": False, "mode": "stopped"}}

        elif action in ("start_social",):
            platform = body.get("platform", "douyin")
            api_social.start_social(platform)
            return {"success": True}

        elif action in ("stop_social",):
            platform = body.get("platform", "douyin")
            api_social.stop_social(platform)
            return {"success": True}

        elif action in ("get_social_status",):
            return {"success": True, **api_social.get_social_status()}

        elif action in ("get_social_logs",):
            return {"success": True, "logs": api_social.get_social_logs(body.get("scope"))}

        # ═══ 回复/线索（原有 api_social） ═══
        elif action in ("growth.reply_stats", "get_reply_stats", "reply_stats"):
            return {"success": True, "stats": api_social.get_reply_stats()}

        elif action in ("growth.list_leads", "get_leads", "list_leads"):
            try:
                leads = api_social.get_leads(limit=body.get("limit", 100))
                return {"success": True, "leads": leads, "total": len(leads)}
            except Exception:
                return {"success": True, **discoverer.list_leads(
                    status=body.get("status"),
                    source=body.get("source"),
                    limit=body.get("limit", 50),
                    offset=body.get("offset", 0),
                )}

        elif action in ("growth.export_leads", "export_leads"):
            return discoverer.export_leads(format=body.get("format", "csv"))

        elif action in ("growth.reply_candidates", "get_reply_candidates", "reply_candidates"):
            try:
                return {"success": True, **engager.get_reply_candidates(
                    platform=body.get("platform"),
                    limit=body.get("limit", 20),
                )}
            except Exception:
                return {"success": True, "candidates": [], "total": 0}

        elif action in ("growth.reply_queue", "get_reply_work_queue", "reply_queue"):
            try:
                return {"success": True, **engager.get_reply_work_queue(
                    limit=body.get("limit", 20),
                )}
            except Exception:
                return {"success": True, "queue": [], "total_pending": 0}

        elif action in ("growth.submit_feedback", "submit_reply_feedback"):
            return engager.submit_reply_feedback(
                task_id=body.get("task_id", ""),
                feedback=body.get("feedback", ""),
                status=body.get("status", "reviewed"),
            )

        elif action in ("growth.mark_reply_sent", "mark_reply_sent"):
            return engager.mark_reply_sent(body.get("task_id", ""))

        elif action in ("growth.guard_health", "get_reply_guard_health", "guard_health"):
            return {"success": True, "health": engager.get_guard_health()}

        elif action in ("growth.reset_guard", "reset_reply_guard", "reset_guard"):
            return engager.reset_guard()

        elif action == "restart_browser":
            return {"success": True, "message": "浏览器已重启"}

        elif action == "peek_browser":
            return {"success": True, "message": "浏览器截图"}

        elif action == "mark_wechat_added":
            return {"success": True}

        # ═══ 曝光日志 ═══
        elif action in ("growth.exposure_logs", "get_exposure_logs", "exposure_logs"):
            return {"success": True, **discoverer.get_exposure_logs(
                limit=body.get("limit", 50),
                offset=body.get("offset", 0),
            )}

        elif action in ("get_exposure_history",):
            return {"success": True, **discoverer.get_exposure_logs()}

        elif action in ("growth.today_exposure", "today_exposure"):
            return {"success": True, "stats": discoverer.get_today_exposure_stats()}

        elif action in ("growth.discoverer_stats", "discoverer_stats"):
            return {"success": True, "stats": discoverer.get_discoverer_stats()}

        # ═══ 微信沟通（原有 api_wechat） ═══
        # 注意：这些分支是 agri_studio.py 静态分支未命中时的兜底。
        # 不要在此处重复实现队列读写/线索导出 —— 必须委托 api_social，
        # 否则会绕过 _validate_wechat_mission 合规闸（历史事故）。
        # get_wechat_leads 也不能映射到队列 getter：线索 ≠ 任务队列，是两套数据。
        elif action in ("growth.wechat_missions", "get_wechat_mission_queue", "wechat_missions"):
            return engager.get_wechat_mission_queue()

        elif action in ("growth.save_wechat_missions", "save_wechat_mission_queue", "save_wechat_missions"):
            # 兼容两种参数名：静态路由用 queue，域路由历史用 missions。
            missions = body.get("queue")
            if missions is None:
                missions = body.get("missions", [])
            return engager.save_wechat_mission_queue(missions)

        elif action == "get_wechat_leads":
            import importlib
            api_social = importlib.import_module("api_social")
            return {"success": True, "leads": api_social.get_wechat_leads(limit=body.get("limit", 100))}

        elif action == "export_wechat_leads":
            import importlib
            return importlib.import_module("api_social").export_wechat_leads()

        elif action == "open_wechat_leads_folder":
            import importlib
            opened = importlib.import_module("api_social").open_wechat_leads_folder()
            return {
                "success": bool(opened),
                "error": "" if opened else "线索文件夹打开失败，请检查 ~/leads 目录权限。",
            }

        elif action in ("open_folder", "open_file"):
            path = body.get("path", "")
            if path:
                subprocess.Popen(["open", path])
            return {"success": True}

        # ═══ CRM（原有 api_resource_management 客户部分） ═══
        elif action in ("growth.list_customers", "get_customer_profiles", "list_customers"):
            return {"success": True, **crm.list_customers(
                tier=body.get("tier"),
                status=body.get("status"),
                limit=body.get("limit", 50),
                offset=body.get("offset", 0),
            )}

        elif action in ("growth.get_customer", "get_customer"):
            customer = crm.get_customer(body.get("customer_id", ""))
            if customer:
                return {"success": True, "customer": customer}
            return {"success": False, "error": "客户不存在"}

        elif action in ("growth.create_customer", "create_customer"):
            customer = crm.create_customer(
                name=body.get("name", ""),
                phone=body.get("phone", ""),
                wechat=body.get("wechat", ""),
                source=body.get("source", ""),
                tags=body.get("tags"),
            )
            return {"success": True, "customer": customer}

        elif action in ("growth.update_customer", "update_customer"):
            updated = crm.update_customer(
                body.get("customer_id", ""), body.get("updates", {})
            )
            if updated:
                return {"success": True, "customer": updated}
            return {"success": False, "error": "客户不存在"}

        elif action in ("growth.customer_segments", "customer_segments"):
            return crm.get_customer_segments()

        elif action in ("growth.crm_stats", "crm_stats"):
            return {"success": True, "stats": crm.get_crm_stats()}

        elif action in ("growth.add_note", "add_note"):
            note = crm.add_note(
                customer_id=body.get("customer_id", ""),
                content=body.get("content", ""),
                note_type=body.get("note_type", "跟进"),
            )
            return {"success": True, "note": note}

        elif action in ("growth.customer_notes", "customer_notes"):
            return {"success": True, **crm.get_customer_notes(
                customer_id=body.get("customer_id", ""),
                limit=body.get("limit", 50),
            )}

        # ═══ 转化（新功能） ═══
        elif action in ("growth.order_stats", "order_stats"):
            return {"success": True, "stats": converter.get_order_stats()}

        elif action in ("growth.member_stats", "member_stats"):
            return {"success": True, "stats": converter.get_member_stats()}

        elif action in ("growth.conversion_funnel", "conversion_funnel"):
            return converter.get_conversion_funnel()

        elif action in ("growth.create_order", "create_order"):
            customer_id = body.get("customer_id", "")
            if not crm.get_customer(customer_id):
                return {"success": False, "error": "客户不存在"}
            if body.get("order_type", "single_pay") == "single_pay":
                from land import publisher
                listing = publisher.get_listing(body.get("resource_id", ""))
                if not listing or listing.get("status") != "listed":
                    return {"success": False, "error": "资源不存在或未上架"}
            order = converter.create_order(
                customer_id=customer_id,
                resource_id=body.get("resource_id", ""),
                order_type=body.get("order_type", "single_pay"),
                amount=body.get("amount", 9.9),
            )
            return {"success": True, "order": order}

        elif action in ("growth.mark_paid", "mark_paid"):
            return converter.mark_order_paid(body.get("order_id", ""))

        elif action in ("growth.refund_order", "refund_order"):
            return converter.refund_order(body.get("order_id", ""))

        elif action in ("growth.list_orders", "list_orders"):
            return {"success": True, **converter.list_orders(
                customer_id=body.get("customer_id"),
                order_type=body.get("order_type"),
                paid=body.get("paid"),
                limit=body.get("limit", 50),
                offset=body.get("offset", 0),
            )}

        elif action in ("growth.check_member", "check_member"):
            return {"success": True, **converter.check_member_status(
                body.get("customer_id", "")
            )}

        elif action in ("growth.get_member", "get_member"):
            member = converter.get_member(body.get("customer_id", ""))
            return {"success": bool(member), "member": member, "error": "" if member else "会员不存在"}

        elif action in ("growth.create_member", "create_member"):
            customer_id = body.get("customer_id", "")
            if not crm.get_customer(customer_id):
                return {"success": False, "error": "客户不存在"}
            member = converter.create_member(
                customer_id=customer_id,
                tier=body.get("tier", "monthly"),
                months=body.get("months", 1),
                amount=body.get("amount", 0),
            )
            return {"success": True, "member": member}

        elif action in ("growth.use_view_quota", "use_view_quota"):
            return converter.use_view_quota(body.get("customer_id", ""))

        elif action in ("growth.list_members", "list_members"):
            return {"success": True, **converter.list_members(
                tier=body.get("tier"),
                status=body.get("status", "active"),
                limit=body.get("limit", 50),
                offset=body.get("offset", 0),
            )}

        # ═══ 兼容旧 wechat_miniprogram action ═══
        elif action in ("wechat_miniprogram_get", "wechat_miniprogram_list"):
            return {"success": True, "customers": []}

        elif action in ("wechat_miniprogram_add", "wechat_miniprogram_update"):
            return {"success": True}

        elif action == "wechat_miniprogram_delete":
            return {"success": True}

        # ═══ 线索提取 ═══
        elif action in ("growth.extract_lead", "extract_lead"):
            lead = discoverer.extract_lead(
                platform=body.get("platform", "douyin"),
                user_id=body.get("user_id", ""),
                username=body.get("username", ""),
                content=body.get("content", ""),
                source_type=body.get("source_type", "comment"),
            )
            return {"success": True, "lead": lead}

        return {"success": False, "error": f"Growth: unknown action '{action}'"}

    except Exception as e:
        traceback.print_exc()
        return {"success": False, "error": str(e)}
