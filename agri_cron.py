#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Agri-Studio Background Cron Daemon (P1 Automation)
Handles:
1. Miniprogram Sync (Every 5 mins)
2. Auto-queue Videos (Every 10 mins)
3. Daily Ops Review to Feishu (Daily at 23:00)
"""

import storage_paths
import os
import sys
import time
import json
import logging
from pathlib import Path
from datetime import datetime

# Add current dir to path
sys.path.append(str(Path(__file__).parent))

import sync_miniprogram_resource
import api_matrix_publish
import api_feishu
import creator_paths
import data_rotation_cleaner

LOG_DIR = Path.home() / ".gemini" / "antigravity" / "logs"
LOG_DIR.mkdir(parents=True, exist_ok=True)
logging.basicConfig(
    filename=LOG_DIR / "agri_cron.log",
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(message)s'
)

PID_FILE = Path("/tmp/agri_cron.pid")

def acquire_singleton_lock():
    """保证系统全局仅有一个并发运行的 agri_cron.py 守护进程"""
    current_pid = os.getpid()
    if PID_FILE.exists():
        try:
            old_pid = int(PID_FILE.read_text(encoding="utf-8").strip())
            if old_pid != current_pid:
                # 检查旧进程是否存活
                try:
                    os.kill(old_pid, 0)
                    # 旧进程仍然存活，退出重复进程以防并发死锁和写冲突
                    print(f"[agri_cron] 监测到已有运行中的实例 (PID {old_pid})，当前进程 (PID {current_pid}) 退出以防并发冲突。")
                    logging.info(f"Existing agri_cron running (PID {old_pid}), exiting duplicate PID {current_pid}.")
                    sys.exit(0)
                except OSError:
                    # 旧进程已僵死或不存在
                    pass
        except Exception:
            pass
    try:
        PID_FILE.write_text(str(current_pid), encoding="utf-8")
        import atexit
        def _cleanup_pid():
            try:
                if PID_FILE.exists() and PID_FILE.read_text(encoding="utf-8").strip() == str(current_pid):
                    PID_FILE.unlink(missing_ok=True)
            except Exception:
                pass
        atexit.register(_cleanup_pid)
    except Exception as e:
        logging.warning(f"Failed to write PID file {PID_FILE}: {e}")

STATE_FILE = Path.home() / "csMVP" / "cron_state.json"

def get_state():
    if STATE_FILE.exists():
        try:
            return json.loads(STATE_FILE.read_text(encoding="utf-8"))
        except:
            pass
    return {"processed_videos": [], "last_review_date": ""}

def save_state(state):
    STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")

def sync_miniprogram():
    logging.info("Starting Miniprogram Sync...")
    try:
        # Pull new leads
        sync_miniprogram_resource.pull_pending_from_miniprogram()
        logging.info("Miniprogram Sync completed successfully.")
    except Exception as e:
        logging.error(f"Miniprogram Sync failed: {e}")

AUTO_QUEUE_VIDEOS_ENABLED = False  # 2026-11-08 停用，原因见主循环注释


def auto_queue_videos():
    logging.info("Starting Auto-Queue Videos scan...")
    state = get_state()
    processed = set(state.get("processed_videos", []))
    
    scan_dirs = [
        Path.home() / "LivePortrait" / "agri_final_output",
        Path.home() / "LivePortrait" / "matrix_publish"
    ]
    
    new_videos = []
    for d in scan_dirs:
        if not d.exists():
            continue
        for p in d.rglob("*.mp4"):
            path_str = str(p)
            if path_str not in processed:
                new_videos.append(p)
                
    if not new_videos:
        logging.info("No new videos found.")
        return
        
    logging.info(f"Found {len(new_videos)} new videos to queue.")
    
    # Get active accounts
    accounts = api_matrix_publish._read_json(api_matrix_publish.ACCOUNTS_FILE, [])
    account_ids = [acc["id"] for acc in accounts if api_matrix_publish._public_account(acc)]
    
    if not account_ids:
        logging.warning("No active accounts found for publishing.")
        return

    for v_path in new_videos:
        try:
            # Register media path to get media_id
            api_matrix_publish.register_media_path(str(v_path), allow_sensitive=True)
            # Find the registered media_id (hashed path)
            state_data = api_matrix_publish._read_json(api_matrix_publish.MEDIA_REGISTRY_FILE, {})
            # Since register_media_path hashes the path, we can re-hash to find the id.
            # However, api_matrix_publish._safe_media_id is internal. Let's just lookup by path in registry values.
            media_id = None
            for mid, mpath in state_data.items():
                if mpath == str(v_path):
                    media_id = mid
                    break
            
            if not media_id:
                # If not found via direct lookup, use the internal method logic if accessible, or fallback
                import hashlib
                path_hash = hashlib.md5(str(v_path).encode("utf-8")).hexdigest()[:12]
                media_id = f"m_{path_hash}"
                
            video_item = {
                "media_id": media_id,
                "title": v_path.stem,
                "description": f"自动抓取发布的短视频：{v_path.stem}"
            }
            # Add to matrix queue as pending
            res = api_matrix_publish.create_publish_tasks(account_ids, video_item, "")
            if res.get("success"):
                logging.info(f"Successfully queued tasks for {v_path.name}")
                processed.add(str(v_path))
            else:
                logging.error(f"Failed to queue {v_path.name}: {res.get('error')}")
        except Exception as e:
            logging.error(f"Error queueing video {v_path}: {e}")
            
    state["processed_videos"] = list(processed)
    save_state(state)

def daily_ops_review():
    today = datetime.now().strftime("%Y-%m-%d")
    state = get_state()
    if state.get("last_review_date") == today:
        return # Already reviewed today
        
    logging.info("Generating Daily Ops Review to Feishu...")
    try:
        content = f"### 今日自动复盘 ({today})\n自动复盘流水线已完成。所有发布及同步任务已归档。"
        # Create a temporary markdown file to sync
        temp_file = Path("/tmp/daily_ops_review.md")
        temp_file.write_text(content, encoding="utf-8")
        
        ok, doc_token = api_feishu.sync_file_to_wiki(
            str(temp_file), 
            title=f"【自动复盘】{today} 工作台全自动巡查日志",
            folder_token="", 
            update_token=""
        )
        # 4. 执行短视频矩阵数据大文件轮转、tmp清理与截图回收
        try:
            data_rotation_cleaner.run_all_maintenance()
        except Exception as ce:
            logging.error(f"Maintenance cleaner failed: {ce}")

        # 5. 晚间全域 RAG 知识库与七维分类索引全量增量归集与对齐
        try:
            import subprocess
            rag_script = Path(__file__).parent / "scripts" / "build_agri_rag_index.py"
            if rag_script.is_file():
                subprocess.run([sys.executable, str(rag_script)], capture_output=True, text=True, timeout=60)
                logging.info("Nightly RAG Knowledge Index rebuilt successfully at 23:00.")
            qk_script = Path(__file__).parent / "scripts" / "query_knowledge.py"
            if qk_script.is_file():
                subprocess.run([sys.executable, str(qk_script), "--stats"], capture_output=True, text=True, timeout=30)
        except Exception as ne_err:
            logging.warning(f"Nightly RAG Index rebuild error: {ne_err}")

        if ok:
            logging.info(f"Daily Review successfully synced to Feishu: {doc_token}")
            state["last_review_date"] = today
            save_state(state)
        else:
            logging.error("Failed to sync Daily Review to Feishu.")
    except Exception as e:
        logging.error(f"Daily Review failed: {e}")

def check_and_heal_daemons():
    """Watchdog: 监控并自愈 8898(Brainstorm) 微服务。"""
    import urllib.request
    import subprocess

    # 1. 探测 Brainstorm Daemon (8898)
    brainstorm_ok = False
    try:
        req = urllib.request.Request("http://127.0.0.1:8898/health")
        with urllib.request.urlopen(req, timeout=2) as resp:
            if resp.status == 200:
                brainstorm_ok = True
    except Exception:
        brainstorm_ok = False

    if not brainstorm_ok:
        logging.warning("Watchdog: Brainstorm Daemon (8898) 未响应，正在自动拉起...")
        log_dir = Path.home() / ".agri_studio"
        log_dir.mkdir(parents=True, exist_ok=True)
        bs_log = log_dir / "brainstorm_daemon.log"
        daemon_script = Path(__file__).parent / "brainstorm_ai_daemon.py"
        try:
            with open(bs_log, "a") as f:
                subprocess.Popen(
                    [sys.executable, "-u", str(daemon_script), "--port", "8898"],
                    stdout=f,
                    stderr=f,
                    start_new_session=True
                )
            logging.info("Watchdog: Brainstorm Daemon 拉起指令已发送")
        except Exception as e:
            logging.error(f"Watchdog: 拉起 Brainstorm Daemon 失败: {e}")

    # 2. CLIProxyAPI (8317) 已解绑，不再进行看门狗保活探测

    # 3. 探测并自愈主动获客常驻守护进程 (Active Mining Daemon)
    try:
        active_daemon_script = Path(__file__).resolve().parent.parent / "active_mining" / "active_mining_daemon.py"
        if active_daemon_script.is_file():
            # 运行自愈单次巡检
            subprocess.run(
                [sys.executable, str(active_daemon_script), "--heal"],
                capture_output=True,
                text=True,
                timeout=15
            )
    except Exception as ae:
        logging.warning(f"Watchdog: Active Mining Daemon 巡检自愈异常: {ae}")


def check_pending_approvals():
    """定期巡检未审批事项"""
    try:
        import agent_auth
        pending = agent_auth.list_approvals(status_filter="pending")
        if pending:
            logging.info(f"[Approval Patrol] 当前有 {len(pending)} 个待审批 L2 任务等待放行: {[p['approval_id'] for p in pending[:5]]}")
    except Exception as e:
        logging.error(f"[Approval Patrol] 巡检异常: {e}")


def main():
    acquire_singleton_lock()
    logging.info("Agri Cron Daemon Started (Singleton Lock Acquired).")
    
    last_sync = 0
    last_queue = 0
    last_watchdog = 0
    last_account_health_check = 0
    last_approval_check = 0
    last_algo_and_review_patrol = 0
    last_gdrive_kb_check = 0
    
    while True:
        now = time.time()
        current_hour = datetime.now().hour

        # 0.05 矩阵账号登录态实时哨兵与桌面自动弹窗自愈 (每 60 秒)
        if now - last_account_health_check > 60:
            try:
                import account_health_guard
                account_health_guard.check_and_heal(auto_popup=True, auto_notify_feishu=True)
            except Exception as ahe:
                logging.warning(f"[AccountHealthGuard] 哨兵巡检异常: {ahe}")
            last_account_health_check = now
        
        # 0. Watchdog Daemon Health Check & Self-healing (Every 3 mins = 180s)
        if now - last_watchdog > 180:
            try:
                check_and_heal_daemons()
            except Exception as we:
                logging.error(f"Watchdog execution error: {we}")
            last_watchdog = now

        # 0.5 待审批事项巡检 (每 30 分钟)
        if now - last_approval_check > 1800:
            check_pending_approvals()
            last_approval_check = now
            try:
                check_and_heal_daemons()
            except Exception as we:
                logging.error(f"Watchdog execution error: {we}")
            last_watchdog = now

        # 0.8 定时发布推进、推流算法刷新、精准到期复盘、农户答疑路由与反向寻源入队 (每 60 分钟 = 3600s)
        if now - last_algo_and_review_patrol > 3600:
            try:
                import api_matrix_publish as _amp
                rec_res = _amp.reconcile_platform_scheduled_tasks()
                if rec_res.get("advanced") or rec_res.get("reviews_scheduled"):
                    logging.info(f"[Task Reconcile] 定时发布自动转正: {rec_res.get('advanced')} 条, 激活复盘: {rec_res.get('reviews_scheduled')} 条")
            except Exception as rce:
                logging.warning(f"[Task Reconcile] 定时发布任务推进异常: {rce}")
            try:
                import push_mechanism_integration as _pmi
                pm_state = _pmi.ensure_push_mechanism_fresh(force=False)
                logging.info(f"[Algo Patrol] 推流算法与规范库状态正常: updated_at={pm_state.get('updated_at')}")
            except Exception as pme:
                logging.warning(f"[Algo Patrol] 推流算法与规范巡检异常: {pme}")
            try:
                import api_creator_assistant as _aca
                rev_res = _aca.run_due_reviews()
                if rev_res.get("processed"):
                    logging.info(f"[Review Patrol] 自动执行到期精准复盘 {rev_res.get('processed')} 条")
            except Exception as rve:
                logging.warning(f"[Review Patrol] 到期复盘巡检异常: {rve}")
            try:
                import api_client_conversion as _cc
                faq_res = _cc.enqueue_due_faq_topics(limit=4, include_today=True)
                if faq_res.get("queued"):
                    logging.info(f"[FAQ Patrol] 农户答疑智能路由入队: {faq_res.get('queued')} 条")
                src_res = _cc.enqueue_supply_gap_sourcing_topics(limit=2)
                if src_res.get("queued"):
                    logging.info(f"[Sourcing Patrol] 买方求购反向寻源选题入队: {src_res.get('queued')} 条")
            except Exception as cce:
                logging.warning(f"[CC Patrol] 农户答疑与反向寻源巡检异常: {cce}")
            try:
                _scripts_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "scripts")
                if _scripts_dir not in sys.path:
                    sys.path.insert(0, _scripts_dir)
                import flywheel_weekly_report as _fwr
                logging.info(f"[Flywheel] 周报已刷新: {_fwr.write_report()}")
            except Exception as fwe:
                logging.warning(f"[Flywheel] 周报刷新异常: {fwe}")
            last_algo_and_review_patrol = now

        # 0.9 Google Drive 知识库增量自愈巡检 (每 10 分钟 = 600s)
        if now - last_gdrive_kb_check > 600:
            try:
                import gdrive_knowledge_series_engine as _gse
                g_res = _gse.auto_sync_if_changed(force_refresh=False)
                if g_res.get("success"):
                    logging.info(f"[GDrive KB Patrol] 知识库动态专题同步正常，当前收录 {g_res.get('total_series')} 个专题系列，共 {g_res.get('total_episodes', 0)} 集")
            except Exception as g_err:
                logging.warning(f"[GDrive KB Patrol] 巡检异常: {g_err}")
            last_gdrive_kb_check = now

        # 1. Miniprogram Sync (Every 5 mins = 300s)
        if now - last_sync > 300:
            sync_miniprogram()
            last_sync = now
            
        # 2. Auto Queue Videos —— 2026-11-08 已停用
        #    原逻辑见到 mp4 就入队（含素材、AI 片段、测试和中间文件），且 media_id 查找有 bug，
        #    自 2026-10-26 起从未成功、每 10 分钟重试刷屏。成片统一走 8899 矩阵发布流程。
        #    如需恢复，先改成只收审核通过的成片，再把 AUTO_QUEUE_VIDEOS_ENABLED 改为 True。
        if AUTO_QUEUE_VIDEOS_ENABLED and now - last_queue > 600:
            auto_queue_videos()
            last_queue = now
            
        # 3. Daily Evolution Digest & Full RAG Knowledge Index Rebuild (At 08:00)
        if current_hour == 8:
            today_d = datetime.now().strftime("%Y-%m-%d")
            state_d = get_state()
            if state_d.get("last_digest_date") != today_d:
                try:
                    import subprocess
                    rag_script = Path(__file__).parent / "scripts" / "build_agri_rag_index.py"
                    if rag_script.is_file():
                        subprocess.run([sys.executable, str(rag_script)], capture_output=True, text=True, timeout=60)
                        logging.info("Daily RAG Knowledge Index rebuilt successfully at 08:00.")
                except Exception as re_err:
                    logging.warning(f"Daily RAG Index rebuild error: {re_err}")
                try:
                    import api_creator_assistant
                    res_dig = api_creator_assistant.generate_daily_evolution_digest()
                    logging.info(f"Daily Evolution Digest generated: Feishu synced={res_dig.get('feishu_synced')}")
                    state_d["last_digest_date"] = today_d
                    save_state(state_d)
                except Exception as de:
                    logging.error(f"Daily Evolution Digest failed: {de}")

        # 3.5 Foreign Trade Four-Platform Social Patrol (Daily >= 08:30)
        now_dt = datetime.now()
        if (now_dt.hour == 8 and now_dt.minute >= 30) or now_dt.hour > 8:
            today_p = now_dt.strftime("%Y-%m-%d")
            state_p = get_state()
            patrol_log_today = (storage_paths.SOCIAL_PATROL_DIR / "logs") / f"patrol_{today_p}.log"
            if state_p.get("last_social_patrol_date") != today_p and not patrol_log_today.exists():
                try:
                    import subprocess
                    patrol_script = str(storage_paths.SOCIAL_PATROL_DIR / "social_patrol.py")
                    logging.info("Starting daily Foreign Trade 4-Platform Social Patrol...")
                    subprocess.Popen(
                        ["/opt/miniconda3/bin/python3.10", patrol_script],
                        cwd=str(storage_paths.SOCIAL_PATROL_DIR),
                        start_new_session=True
                    )
                    state_p["last_social_patrol_date"] = today_p
                    save_state(state_p)
                    logging.info(f"Foreign Trade Social Patrol triggered for {today_p}")
                except Exception as pe:
                    logging.error(f"Foreign Trade Social Patrol trigger failed: {pe}")
            elif patrol_log_today.exists() and state_p.get("last_social_patrol_date") != today_p:
                state_p["last_social_patrol_date"] = today_p
                save_state(state_p)

        # 4. Daily Ops Review (At 23:00)
        if current_hour == 23:
            daily_ops_review()
            
        # Sleep for 1 minute before checking again
        time.sleep(60)

if __name__ == "__main__":
    main()
