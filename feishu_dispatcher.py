#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
feishu_dispatcher.py — 飞书多群精准分流与机器人专属署名调度器 (Plan 1)

功能：
1. 凭据复用：自动读取 ~/.hermes/.env 中的统一飞书开放平台凭证，免去重复配置。
2. 精准分流：依据机器人身份（bot_id/alias）自动查找对应群聊或单聊通道（chat_id）。
3. 专属署名：自动装载机器人专属身份徽章、主题色、图标与交互卡片。
4. 优雅降级：当目标群聊未配置或机器人未被拉入群时，智能自动回退至小芋总督办通道，附带降级提示，确保消息永不丢失。
5. 群组自省：支持 --discover-chats 一键检索机器人所在群组及 chat_id，方便随时为新业务建群纳管。
6. 全息审计：每次推送自动记录至本地审计日志。
"""

import os
import sys
import json
import time
import argparse
import requests
from pathlib import Path
from datetime import datetime

CONFIG_PATH = Path("/path/to/home/csMVP/feishu_router_config.json")
AUDIT_LOG_PATH = Path("/path/to/home/csMVP/agri_studio/data/feishu_dispatch_audit.log")

class FeishuDispatcher:
    def __init__(self, config_path=CONFIG_PATH):
        self.config_path = Path(config_path)
        self.config = self._load_config()
        self.app_id, self.app_secret = self._resolve_credentials()
        self.token = ""
        self.token_expiry = 0

    def _load_config(self):
        if self.config_path.exists():
            try:
                return json.loads(self.config_path.read_text(encoding="utf-8"))
            except Exception as e:
                print(f"[FeishuDispatcher] 警告: 读取配置文件失败 ({e})，使用内置默认配置", file=sys.stderr)
        return {
            "default_channel": {"chat_id": "oc_example_chat_id"},
            "bots": {}
        }

    def _resolve_credentials(self):
        app_id = os.environ.get("FEISHU_APP_ID")
        app_secret = os.environ.get("FEISHU_APP_SECRET")
        if app_id and app_secret:
            return app_id, app_secret

        env_path = Path(self.config.get("auth", {}).get("hermes_env_path", "~/.hermes/.env")).expanduser()
        if env_path.exists():
            try:
                for line in env_path.read_text(encoding="utf-8").splitlines():
                    line = line.strip()
                    if not line or line.startswith("#") or "=" not in line:
                        continue
                    k, v = line.split("=", 1)
                    k, v = k.strip(), v.strip().strip('"').strip("'")
                    if k == "FEISHU_APP_ID" and not app_id:
                        app_id = v
                    elif k == "FEISHU_APP_SECRET" and not app_secret:
                        app_secret = v
            except Exception as e:
                print(f"[FeishuDispatcher] 读取环境文件异常: {e}", file=sys.stderr)

        return app_id, app_secret

    def get_token(self):
        now = time.time()
        if self.token and now < self.token_expiry:
            return self.token

        if not self.app_id or not self.app_secret:
            raise RuntimeError("FEISHU_CREDENTIALS_MISSING: 未检测到 FEISHU_APP_ID 或 FEISHU_APP_SECRET")

        url = "https://open.feishu.cn/open-apis/auth/v3/tenant_access_token/internal"
        resp = requests.post(url, json={"app_id": self.app_id, "app_secret": self.app_secret}, timeout=10)
        data = resp.json()
        if data.get("code") == 0:
            self.token = data.get("tenant_access_token")
            self.token_expiry = now + data.get("expire", 7200) - 120
            return self.token
        else:
            raise RuntimeError(f"FEISHU_AUTH_FAILED: {data.get('msg')} (code: {data.get('code')})")

    def resolve_bot(self, bot_identifier):
        if not bot_identifier:
            bot_identifier = "xiaoyu"
        
        target = str(bot_identifier).strip().lower()
        bots = self.config.get("bots", {})
        
        # 1. 直接键名匹配
        if target in bots:
            return target, bots[target]

        # 2. 别名列表匹配
        for b_id, b_meta in bots.items():
            aliases = [a.lower() for a in b_meta.get("aliases", [])]
            if target == b_id.lower() or target in aliases:
                return b_id, b_meta

        # 3. 兜底小芋
        if "xiaoyu" in bots:
            return "xiaoyu", bots["xiaoyu"]

        return "unknown", {
            "name": bot_identifier,
            "badge": f"【{bot_identifier}】",
            "icon": "🤖",
            "chat_id": None,
            "color": "blue"
        }

    def list_active_chats(self):
        """列出机器人当前实际已加入的所有飞书群聊"""
        token = self.get_token()
        url = "https://open.feishu.cn/open-apis/im/v1/chats"
        headers = {"Authorization": f"Bearer {token}"}
        resp = requests.get(url, headers=headers, timeout=10)
        data = resp.json()
        if data.get("code") == 0:
            return data.get("data", {}).get("items", [])
        return []

    def dispatch(self, bot_id, content, title=None, msg_type="card", extra_meta=None, target_chat_id=None):
        """
        核心分流发送接口
        :param bot_id: 机器人标识符 (例如 jack, labor-budget, xiaoyu, semina, matrix-officer 等)
        :param content: 消息主体内容 (支持 Markdown)
        :param title: 消息标题 (可选，卡片类型时展示在卡片页眉)
        :param msg_type: "card" (交互卡片，推荐) 或 "text" (纯文本)
        :param extra_meta: 附带元数据字典
        :param target_chat_id: 显式指定目标通道 chat_id (可选，覆盖默认路由)
        :return: dict 包含 success, chat_id, message_id, is_fallback, note 等
        """
        token = self.get_token()
        canonical_id, bot_meta = self.resolve_bot(bot_id)
        
        name = bot_meta.get("name", canonical_id)
        badge = bot_meta.get("badge", f"【{name}】")
        icon = bot_meta.get("icon", "🤖")
        color = bot_meta.get("color", "blue")
        configured_chat_id = target_chat_id or bot_meta.get("chat_id")
        
        default_chat_id = self.config.get("default_channel", {}).get("chat_id", "oc_example_chat_id")
        target_chat_id = configured_chat_id or default_chat_id
        
        # 尝试投递到目标通道
        result = self._send_payload(
            token=token,
            chat_id=target_chat_id,
            bot_meta=bot_meta,
            content=content,
            title=title,
            msg_type=msg_type,
            is_fallback=False
        )

        # 若主通道失败（例如目标群尚未拉入机器人 230002，或群不存在），且目标非默认通道，则智能降级至默认通道
        if not result.get("success") and target_chat_id != default_chat_id:
            orig_err = result.get("error_msg", "")
            print(f"[FeishuDispatcher] ⚠️ 目标通道 {target_chat_id} 发送失败 ({orig_err})，自动降级至总督办通道...", file=sys.stderr)
            fallback_result = self._send_payload(
                token=token,
                chat_id=default_chat_id,
                bot_meta=bot_meta,
                content=content,
                title=title,
                msg_type=msg_type,
                is_fallback=True,
                original_target=target_chat_id
            )
            fallback_result["downgraded_from"] = target_chat_id
            fallback_result["downgrade_reason"] = orig_err
            result = fallback_result

        # 写入全息审计日志
        self._write_audit_log(canonical_id, name, result, content, title)
        return result

    def _send_payload(self, token, chat_id, bot_meta, content, title, msg_type, is_fallback=False, original_target=None):
        name = bot_meta.get("name")
        badge = bot_meta.get("badge", f"【{name}】")
        icon = bot_meta.get("icon", "🤖")
        color = bot_meta.get("color", "blue")
        card_title = f"{icon} {badge} {title or '业务动态'}"

        url = "https://open.feishu.cn/open-apis/im/v1/messages?receive_id_type=chat_id"
        headers = {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json; charset=utf-8"
        }

        if msg_type == "text":
            fallback_hint = f"\n(⚠️ 提示：原定群聊 {original_target} 未入群，已自动降级至此通道)" if is_fallback else ""
            full_text = f"{badge} {title or ''}\n{content}{fallback_hint}".strip()
            payload = {
                "receive_id": chat_id,
                "msg_type": "text",
                "content": json.dumps({"text": full_text}, ensure_ascii=False)
            }
        else: # 默认为 interactive 卡片
            elements = [
                {
                    "tag": "div",
                    "text": {
                        "tag": "lark_md",
                        "content": content
                    }
                }
            ]
            
            note_text = f"芋灵辉军团 · {badge} | {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"
            if is_fallback:
                elements.append({
                    "tag": "div",
                    "text": {
                        "tag": "lark_md",
                        "content": f"> ⚠️ **通道降级说明**：原定目标通道 `{original_target}` 尚未拉入机器人，已自动分流直投至总督办。"
                    }
                })

            elements.append({
                "tag": "note",
                "elements": [
                    {"tag": "plain_text", "content": note_text}
                ]
            })

            card_content = {
                "config": {"wide_screen_mode": True},
                "header": {
                    "title": {"tag": "plain_text", "content": card_title},
                    "template": color
                },
                "elements": elements
            }
            payload = {
                "receive_id": chat_id,
                "msg_type": "interactive",
                "content": json.dumps(card_content, ensure_ascii=False)
            }

        try:
            resp = requests.post(url, headers=headers, json=payload, timeout=12)
            data = resp.json()
            if data.get("code") == 0:
                return {
                    "success": True,
                    "chat_id": chat_id,
                    "message_id": data.get("data", {}).get("message_id"),
                    "is_fallback": is_fallback,
                    "badge": badge
                }
            else:
                return {
                    "success": False,
                    "chat_id": chat_id,
                    "code": data.get("code"),
                    "error_msg": data.get("msg", "Unknown error"),
                    "is_fallback": is_fallback
                }
        except Exception as e:
            return {
                "success": False,
                "chat_id": chat_id,
                "code": -1,
                "error_msg": str(e),
                "is_fallback": is_fallback
            }

    def _write_audit_log(self, bot_id, name, result, content, title):
        try:
            AUDIT_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
            entry = {
                "timestamp": datetime.now().isoformat(),
                "bot_id": bot_id,
                "bot_name": name,
                "title": title,
                "success": result.get("success"),
                "chat_id": result.get("chat_id"),
                "is_fallback": result.get("is_fallback"),
                "message_id": result.get("message_id"),
                "error": result.get("error_msg"),
                "content_preview": content[:100] if content else ""
            }
            with open(AUDIT_LOG_PATH, "a", encoding="utf-8") as f:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        except Exception:
            pass

# 统一快捷调用函数
def dispatch_feishu_message(bot_id, content, title=None, msg_type="card", target_chat_id=None):
    dispatcher = FeishuDispatcher()
    return dispatcher.dispatch(bot_id=bot_id, content=content, title=title, msg_type=msg_type, target_chat_id=target_chat_id)

def main():
    parser = argparse.ArgumentParser(description="飞书多群精准分流调度器 CLI")
    parser.add_argument("--bot", "-b", help="机器人标识 (如 xiaoyu, jack, labor-budget, semina 等)", default="xiaoyu")
    parser.add_argument("--msg", "-m", help="消息正文内容 (Markdown)")
    parser.add_argument("--title", "-t", help="卡片标题")
    parser.add_argument("--type", choices=["card", "text"], default="card", help="消息类型: card(默认) 或 text")
    parser.add_argument("--chat-id", "-c", help="显式指定目标通道 chat_id (覆盖默认路由)")
    parser.add_argument("--list-bots", action="store_true", help="列出已配置的机器人与路由映射表")
    parser.add_argument("--discover-chats", action="store_true", help="自省探测机器人当前实际加入的飞书群聊")
    parser.add_argument("--test-all", action="store_true", help="对所有 9 大业务机器人执行路由与署名自检")

    args = parser.parse_args()
    dispatcher = FeishuDispatcher()

    if args.list_bots:
        print("\n📋 【3080 & 军团机器人飞书路由配置表】")
        print(f"{'机器人ID':<20} {'显示名称':<18} {'专属徽章':<16} {'目标通道 (chat_id)':<35}")
        print("-" * 95)
        for b_id, b_meta in dispatcher.config.get("bots", {}).items():
            cid = b_meta.get("chat_id") or f"(降级至主通道)"
            print(f"{b_id:<20} {b_meta.get('name'):<18} {b_meta.get('badge'):<16} {cid:<35}")
        print()
        return

    if args.discover_chats:
        print("\n🔍 【飞书机器人群聊自省探测】")
        chats = dispatcher.list_active_chats()
        if not chats:
            print("当前未探测到任何群聊（机器人可能仅在私聊会话中，或尚未被拉入任何群聊）。")
        else:
            print(f"成功探测到 {len(chats)} 个群聊：")
            for c in chats:
                print(f"- 群名称: {c.get('name')}")
                print(f"  群ID (chat_id): {c.get('chat_id')}")
                print(f"  模式: {c.get('chat_mode')} | 群主: {c.get('owner_id')}")
                print()
        return

    if args.test_all:
        print("\n🚀 【执行 9 大前台业务机器人路由联调与署名自检】")
        test_bots = [
            ("xiaoyu", "总调度派单中枢就绪，指令分发链路全绿"),
            ("labor-budget", "全过程造价管理与定额套价引擎在线"),
            ("jack", "海外采购商询盘与跨境供应链比价专线正常"),
            ("matrix-officer", "三农矩阵内容排期与自动化视频分发就绪"),
            ("resource-officer", "产业资源库画像采集与货架同步就绪"),
            ("conversion-officer", "微信私域客户成交与跟进闭环通畅"),
            ("short-drama", "产业短剧剧本创作与分镜设计引擎就绪"),
            ("video-operator", "短视频账号健康度全天候巡检待命"),
            ("semina", "私人日程与生活事务专线独立待命")
        ]
        for bid, text in test_bots:
            res = dispatcher.dispatch(
                bot_id=bid,
                title="军团分流与署名联调",
                content=f"**机器人状态**：就绪\n**职责摘要**：{text}",
                msg_type="card"
            )
            status_symbol = "✅" if res.get("success") else "❌"
            fallback_note = " [自动降级]" if res.get("is_fallback") else ""
            print(f"{status_symbol} {bid:<18} -> chat_id: {res.get('chat_id')}{fallback_note} (msg_id: {res.get('message_id', 'N/A')})")
            time.sleep(0.3)
        print("\n🎉 9 大业务机器人全量联调完毕！\n")
        return

    if not args.msg:
        parser.print_help()
        return

    res = dispatcher.dispatch(
        bot_id=args.bot,
        content=args.msg,
        title=args.title,
        msg_type=args.type,
        target_chat_id=args.chat_id
    )
    if res.get("success"):
        fb = " (已智能降级至总督办通道)" if res.get("is_fallback") else ""
        print(f"✅ 发送成功！目标通道: {res.get('chat_id')}{fb}，消息ID: {res.get('message_id')}")
    else:
        print(f"❌ 发送失败！错误代码: {res.get('code')}, 错误信息: {res.get('error_msg')}", file=sys.stderr)

if __name__ == "__main__":
    main()
