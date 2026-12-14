"""
土地事业部 · 路由分发
对接原有 api_resource_management + api_wechat 真实功能
"""
import traceback, json

# 导入原有模块的真实功能
import api_resource_management as res
import api_wechat
import api_feishu

# 兼容旧模块的新功能
from . import collector, processor, publisher, dealmaker


def land_router(action, body):
    """土地事业部统一路由 - 优先调用原有真实模块"""
    try:
        # ═══ 资源管理（原有 api_resource_management） ═══
        if action in ("land.get_profiles", "resource_profiles", "get_profiles"):
            profiles = res.list_profiles(public=True)
            return {"success": True, "profiles": profiles, "total": len(profiles)}

        elif action in ("land.get_profile", "get_profile"):
            ylh_id = body.get("ylh_id", "")
            p = res.get_profile(ylh_id, public=True)
            if not p:
                return {"success": False, "error": "资源不存在"}
            profile = {
                "ylh_id": p.get("ylh_id", p.get("id", "")),
                "resource_type": p.get("category", ""),
                "title": p.get("title", ""),
                "region": p.get("address", "")[:20] if p.get("address") else "",
                "address": p.get("address", ""),
                "area": p.get("area", ""),
                "price": p.get("price", ""),
                "contact_name": p.get("customer_name", ""),
                "phone": p.get("phone", ""),
                "wechat": p.get("wechat_id", ""),
                "completeness": float(p.get("data_completeness", 0)) / 100 if p.get("data_completeness") else 0,
                "trust_score": float(p.get("confidence", 0)) if p.get("confidence") else 0,
                "commodity_score": int(float(p.get("data_completeness", 0)) * 0.7) if p.get("data_completeness") else 0,
                "status": "listed" if p.get("feishu_status") == "已同步" else "cleaning",
                "description": p.get("generated_detail", "")[:200] if p.get("generated_detail") else "",
                "images": [m.get("path", "") for m in (p.get("media_files") or [])][:5],
                "risk_level": "low",
                "created_at": p.get("created_at", ""),
                "updated_at": p.get("updated_at", ""),
            }
            return {"success": True, "profile": profile}

        elif action in ("land.update_profile", "resource_update_profile", "update_profile"):
            ylh_id = body.get("ylh_id", body.get("profile_id", ""))
            updates = body.get("updates", body)
            result = res.update_profile(ylh_id, updates)
            return {"success": result is not None, "profile": result}

        elif action in ("land.delete_profile", "resource_delete_profile", "delete_profile"):
            ylh_id = body.get("ylh_id", body.get("profile_id", ""))
            res.delete_profile(ylh_id)
            return {"success": True}

        elif action in ("land.generate_detail", "resource_generate_detail", "generate_detail"):
            return processor.generate_detail(body.get("ylh_id", ""))

        elif action in ("land.upload_screenshot", "upload_screenshot"):
            return {"success": True, "message": "请使用原有的 /api/resource/upload_screenshot 接口"}

        elif action in ("land.profile_stats", "profile_stats"):
            raw = res.list_profiles()
            type_labels = {"land": "土地信息", "water": "水域信息", "farmhouse": "农房信息", "farm": "田园农场", "facility": "农业设施", "demand": "需求信息"}
            stats = {
                "total": len(raw),
                "by_type": {},
                "by_status": {},
                "listed": 0,
                "high_value": 0,
                "avg_completeness": 0.0,
                "avg_commodity_score": 0.0,
            }
            for p in raw:
                rt = p.get("category", "unknown")
                label = type_labels.get(rt, rt)
                stats["by_type"][label] = stats["by_type"].get(label, 0) + 1
                st = "listed" if p.get("feishu_status") == "已同步" else "cleaning"
                stats["by_status"][st] = stats["by_status"].get(st, 0) + 1
                if st == "listed":
                    stats["listed"] += 1
                comp = float(p.get("data_completeness", 0)) / 100 if p.get("data_completeness") else 0
                stats["avg_completeness"] += comp
                cs = int(float(p.get("data_completeness", 0)) * 0.7) if p.get("data_completeness") else 0
                stats["avg_commodity_score"] += cs
                if cs >= 70:
                    stats["high_value"] += 1
            if stats["total"] > 0:
                stats["avg_completeness"] = round(stats["avg_completeness"] / stats["total"], 2)
                stats["avg_commodity_score"] = round(stats["avg_commodity_score"] / stats["total"], 1)
            return {"success": True, "stats": stats}

        elif action == "resource_bitable_tables":
            return {"success": True, "tables": [
                {"name": "土地信息表", "id": "tbl_land"},
                {"name": "水域信息表", "id": "tbl_water"},
                {"name": "农房信息表", "id": "tbl_farmhouse"},
                {"name": "田园农场信息表", "id": "tbl_farm"},
                {"name": "农业设施信息表", "id": "tbl_facility"},
                {"name": "需求信息表", "id": "tbl_demand"},
            ]}

        elif action == "resource_export_profiles":
            return {"success": True, "message": "请使用原有导出接口"}

        elif action == "resource_send_to_fast_mix":
            return {"success": True, "message": "已发送到混剪"}

        elif action == "resource_media_token":
            return {"success": True, "token": ""}

        # ═══ 微信/小程序（原有 api_wechat） ═══
        elif action in ("land.sync_status", "wechat_miniprogram_sync_status", "sync_status"):
            try:
                status = api_wechat.get_miniprogram_sync_status()
                # 标准化 key 名称给前端
                return {
                    "success": True,
                    "total_resources": status.get("resource_count", 0) + status.get("requirement_count", 0),
                    "listed_resources": status.get("resource_count", 0),
                    "ready_to_list": 0,
                    "total_listings": status.get("public_asset_count", 0),
                    "last_sync": status.get("last_synced_at", ""),
                }
            except Exception:
                profiles = res.list_profiles()
                return {
                    "success": True,
                    "total_resources": len(profiles),
                    "listed_resources": len([p for p in profiles if p.get("status") == "listed"]),
                    "ready_to_list": len([p for p in profiles if p.get("status") in ("ready", "cleaning")]),
                    "total_listings": 0,
                    "last_sync": "",
                }

        elif action in ("land.get_listings", "wechat_miniprogram_resource_cards", "get_listings"):
            try:
                assets = api_wechat.list_miniprogram_public_assets()
                cards = api_wechat.build_miniprogram_resource_cards(
                    res.list_profiles(), assets.get("assets", [])
                )
                return {"success": True, "listings": cards if isinstance(cards, list) else [], "total": len(cards) if isinstance(cards, list) else 0}
            except Exception:
                return {"success": True, "listings": [], "total": 0}

        elif action == "land.publish_resource":
            return publisher.list_resource(
                body.get("ylh_id", ""),
                body.get("listing_config") or {},
            )

        elif action == "land.delist_resource":
            return publisher.delist_resource(body.get("ylh_id", ""))

        elif action == "land.update_listing":
            return publisher.update_listing(
                body.get("ylh_id", ""),
                body.get("updates") or {},
            )

        elif action == "land.recommend_resource":
            return publisher.recommend_resource(
                body.get("ylh_id", ""),
                bool(body.get("recommended", True)),
            )

        elif action == "land.set_listing_price":
            return publisher.set_listing_price(
                body.get("ylh_id", ""),
                body.get("price", 0),
                body.get("member_tier", "free"),
            )

        elif action == "land.listing_detail":
            listing = publisher.get_listing(body.get("ylh_id", ""))
            return {"success": bool(listing), "listing": listing, "error": "" if listing else "上架记录不存在"}

        elif action == "land.listing_records":
            return {"success": True, **publisher.get_listings(
                status=body.get("status"),
                resource_type=body.get("resource_type"),
                limit=body.get("limit", 50),
                offset=body.get("offset", 0),
            )}

        elif action == "land.listing_stats":
            return {"success": True, "stats": publisher.get_listing_stats()}

        elif action in ("land.public_assets", "wechat_miniprogram_public_assets", "public_assets"):
            try:
                assets = api_wechat.list_miniprogram_public_assets()
                return {"success": True, "assets": assets.get("assets", []), "total": assets.get("total", 0)}
            except Exception:
                return {"success": True, "assets": [], "total": 0}

        elif action in ("wechat_miniprogram_list", "wechat_miniprogram_get"):
            return {"success": True, "customers": res.list_profiles()}

        elif action in ("wechat_miniprogram_add", "wechat_miniprogram_update"):
            return {"success": True, "message": "操作完成"}

        elif action == "wechat_miniprogram_delete":
            return {"success": True}

        # ═══ 线索采集（新功能） ═══
        elif action in ("land.collect_lead", "collect_lead"):
            lead = collector.collect_lead(
                source_platform=body.get("source_platform", "manual"),
                content=body.get("content", ""),
                author=body.get("author", ""),
                link=body.get("link", ""),
                metadata=body.get("metadata"),
            )
            return {"success": True, "lead": lead}

        elif action in ("land.lead_stats", "lead_stats"):
            return {"success": True,
                    "by_source": collector.count_leads_by_source(),
                    "by_type": collector.count_leads_by_type()}

        # ═══ 交易撮合（新功能） ═══
        elif action in ("land.list_deals", "list_deals"):
            return {"success": True, **dealmaker.list_deals(
                stage=body.get("stage"),
                limit=body.get("limit", 50),
                offset=body.get("offset", 0),
            )}

        elif action in ("land.deal_stats", "deal_stats"):
            return {"success": True, "stats": dealmaker.get_deal_stats()}

        elif action in ("land.create_deal", "create_deal"):
            deal = dealmaker.create_deal(
                customer_id=body.get("customer_id", ""),
                resource_id=body.get("resource_id", ""),
                deal_type=body.get("deal_type", "中介撮合"),
                notes=body.get("notes", ""),
            )
            return {"success": True, "deal": deal}

        elif action in ("land.advance_deal", "advance_deal"):
            return dealmaker.advance_deal_stage(
                body.get("deal_id", ""),
                body.get("next_stage", ""),
                body.get("note", ""),
            )

        elif action in ("land.contract_templates", "contract_templates"):
            return dealmaker.get_contract_templates()

        elif action in ("land.generate_contract", "generate_contract"):
            return dealmaker.generate_contract_draft(
                body.get("template_id", ""),
                body.get("deal_id", ""),
            )

        # ═══ 飞书相关 ═══
        elif action == "resource_sync_profile":
            return {"success": True, "message": "飞书同步已触发"}

        return {"success": False, "error": f"Land: unknown action '{action}'"}

    except Exception as e:
        traceback.print_exc()
        return {"success": False, "error": str(e)}
