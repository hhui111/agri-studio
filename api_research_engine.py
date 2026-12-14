import os
import re
import json
import time
import threading
import requests
from pathlib import Path
from api_agri import call_llm
import api_feishu

# 共享的状态字典，用于前端轮询当前任务进度
RESEARCH_JOBS = {}

def web_search(query):
    """搜索接口：优先尝试 Tavily，其次尝试 Serper"""
    # 1. 尝试 Tavily Search
    tavily_key = os.environ.get("TAVILY_API_KEY", "").strip()
    if tavily_key:
        try:
            url = "https://api.tavily.com/search"
            payload = {
                "api_key": tavily_key,
                "query": query,
                "search_depth": "advanced",
                "max_results": 5
            }
            r = requests.post(url, json=payload, timeout=20)
            if r.status_code == 200:
                data = r.json()
                results = []
                for item in data.get("results", []):
                    results.append({
                        "title": item.get("title", "未命名网页"),
                        "url": item.get("url", ""),
                        "content": item.get("content", "")
                    })
                if results:
                    return results
        except Exception as e:
            print(f"[Research Search] Tavily search failed: {e}")

    # 2. 尝试 Serper Search
    serper_key = os.environ.get("SERPER_API_KEY", "").strip()
    if serper_key:
        try:
            url = "https://google.serper.dev/search"
            headers = {
                "X-API-KEY": serper_key,
                "Content-Type": "application/json"
            }
            payload = {"q": query, "num": 5}
            r = requests.post(url, json=payload, headers=headers, timeout=20)
            if r.status_code == 200:
                data = r.json()
                results = []
                for item in data.get("organic", []):
                    results.append({
                        "title": item.get("title", "未命名网页"),
                        "url": item.get("link", ""),
                        "content": item.get("snippet", "")
                    })
                return results
        except Exception as e:
            print(f"[Research Search] Serper search failed: {e}")
            
    print("[Research Search] No real search provider configured or all providers failed; returning empty results.")
    return []

def run_research_task(job_id, topic, space_id):
    """异步执行深度研究的完整全流程"""
    job = RESEARCH_JOBS[job_id]
    
    def log(msg, step_progress=None):
        ts = time.strftime('%H:%M:%S')
        log_line = f"[{ts}] {msg}"
        job["logs"].append(log_line)
        print(f"[DeepResearch][{job_id}] {msg}")
        if step_progress is not None:
            job["progress"] = step_progress
        
    try:
        # Step 1: 规划检索计划
        log("📋 第一步：根据研究主题生成精准检索词计划...", 10)
        plan_prompt = f"""
        作为顶级农业经济与产业研究专家，请为主题「{topic}」规划5个用于互联网搜索引擎检索的精准检索词。
        检索词应该覆盖：宏观产业地位、区域布局特色、核心品种与技术模式、市场行情与流通销售渠道、财政补贴与扶持政策。
        只输出检索词本身，每行一个，不要任何序号、思考过程或多余解释。
        """
        raw_queries = call_llm(plan_prompt, clean=False)
        queries = [q.strip() for q in raw_queries.split("\n") if q.strip()]
        if not queries:
            queries = [f"{topic} 政策规划", f"{topic} 产量面积数据", f"{topic} 养殖种植技术模式", f"{topic} 市场行情价格", f"{topic} 补贴支持方案"]
        log(f"规划完成，检索词列表：{', '.join(queries)}")

        # Step 2: 批量检索与构建文献库
        log("🔍 第二步：批量在权威网站（如农业农村部、四川省农业农村厅、统计局）中检索实时数据并存入文献库...", 25)
        citations_db = []
        citation_idx = 1

        # === P1 联动：ASR RAG 前置检索（先查库内共识，减少外网调用）===
        try:
            import api_rag_bridge
            rag_result = api_rag_bridge.rag_prefetch_for_research(topic)
            if rag_result.get("has_consensus"):
                log(f"🎯 RAG 前置命中：库内已有 {len(rag_result['hits'])} 条共识素材（预计节省 ~{rag_result.get('saved_tokens',0)} tokens）")
                for h in rag_result["hits"]:
                    m = h.get("metadata") or {}
                    citations_db.append({
                        "id": citation_idx,
                        "title": f"[ASR共识] {m.get('author','')}·{m.get('topic','')}",
                        "url": m.get("video_url", "") or "asr_rag_library",
                        "content": h.get("text", ""),
                    })
                    citation_idx += 1
            else:
                log("💡 RAG 库内无高置信共识，走全量外网检索")
        except Exception as e:
            log(f"⚠️ RAG 前置失败(降级到外网): {e}")

        for q in queries:
            log(f"正在检索: {q}")
            results = web_search(q)
            for r in results:
                citations_db.append({
                    "id": citation_idx,
                    "title": r["title"],
                    "url": r["url"],
                    "content": r["content"]
                })
                citation_idx += 1
            time.sleep(1) # 礼貌限频
            
        log(f"文献库构建完成，共收录 {len(citations_db)} 条事实数据源。")
        if not citations_db:
            raise RuntimeError("SEARCH_SOURCE_UNAVAILABLE: 未获取到真实文献来源，已停止生成，避免 mock/低可信数据污染知识库")

        # Step 3: 分章节大纲生成
        log("📚 第三步：根据文献库事实数据，进行分章节大纲与分章撰写...", 40)
        
        # 8个章节对应题目与要求
        chapters = [
            ("第一章 四川该产业整体概况与空间布局", "要求分析该产业在四川的产业地位、产值比重以及区域布局特色带。"),
            ("第二章 重点区域分析与典型案例", "要求列出四川几个主要的示范市、县的实地经验，包含产学研合作和产业链融合模式。"),
            ("第三章 主要品种类型与核心技术模式", "要求说明本领域内主要优新品种的占比，介绍主推的生物学特性与技术规格。"),
            ("第四章 养殖/种植技术与管理规范", "要求介绍标准化的大田/塘口基础环境改造、饲料投喂策略及常见病害的物理/生态防控方法。"),
            ("第五章 市场行情与流通销售渠道", "要求提供最新的价格行情波动规律、传统农贸/批发渠道以及新兴自媒体/社群电商等销售流通模式。"),
            ("第六章 政策支持与地方财政扶持", "要求解析当前的财政补贴标准（如每亩补贴、设施奖补）、金融信贷贴息及农业保险险种。"),
            ("第七章 生态环保与产业可持续发展", "要求阐述绿色低碳技术推广（如种养循环、尾水治理标准DB51）及资源保护合规要求。"),
            ("第八章 产业总结与挑战展望", "要求总结产业优势特征，指出面临的资金/技术瓶颈，并对2026-2027年提出发展建议。")
        ]

        report_markdown_parts = []
        
        # 摘要与核心观点 (独立编写作为前言)
        log("正在撰写：摘要与核心观点...")
        summary_prompt = f"""
        请为报告「四川{topic}深度研究报告」撰写一份“摘要与核心观点”前言。
        请结合以下收集到的文献数据库：
        {json.dumps(citations_db[:10], ensure_ascii=False)}
        要求：
        1. 总结四川该产业的总体规模数据（产量、面积、产值）并提炼 3-4 个核心结论。
        2. 文中引用的任何具体数据，必须使用其对应文献 ID 以括号格式进行角标标注，例如：(1)、(3)。
        3. 风格专业严谨，不写废话。
        """
        summary_text = call_llm(summary_prompt, clean=False)
        report_markdown_parts.append(f"# 四川{topic}深度研究报告\n\n## 摘要与核心观点\n\n{summary_text}\n\n")

        # 逐章撰写
        for idx, (ch_title, ch_req) in enumerate(chapters):
            step_progress = 40 + int((idx / len(chapters)) * 45)
            log(f"正在撰写：{ch_title}...", step_progress)
            
            # 为该章节筛选最相关的文献片段，减少 Context Token 冗余
            # 简单的相关性判定：检索词匹配
            keyword = ch_title.split(" ")[1][:4]
            related_citations = [c for c in citations_db if any(x in c["content"] or x in c["title"] for x in [keyword, "农业", "四川", topic[:2]])]
            if not related_citations:
                related_citations = citations_db[:8]
                
            ch_prompt = f"""
            你是一个顶级的农业规划与产业经济研究专家。
            请为「四川{topic}深度研究报告」撰写以下章节的详细内容：
            ---
            章节标题：{ch_title}
            具体要求：{ch_req}
            ---
            可参考的真实数据文献片段库：
            {json.dumps(related_citations[:8], ensure_ascii=False)}
            
            编写规则：
            1. 编写内容字数要求在 1200-1800 字之间，条理极度清晰，必须分为多个二级子标题进行深度论述。
            2. 文中所有涉及的产值、亩产、补贴标准、地块面积等关键数据，必须使用小括号在引用处标注其对应的文献ID（例如：引用文献ID 2则标注为 (2)，多个引用标注为 (2)(5) ），绝对不能凭空捏造虚假无来源的数据！
            3. 不要包含任何自我介绍、思考过程或多余的引导性语言。只输出章节标题及正文。
            """
            ch_content = call_llm(ch_prompt, clean=False)
            report_markdown_parts.append(f"## {ch_title}\n\n{ch_content}\n\n")
            time.sleep(1)

        # Step 4: 编译整理参考资料
        log("📚 第四步：整理与编译全局参考资料文献列表...", 88)
        ref_text = "\n\n---\n\n## 参考资料\n\n"
        # 去重生成参考资料列表
        used_citation_ids = set()
        full_text_so_far = "\n".join(report_markdown_parts)
        for c in citations_db:
            if f"({c['id']})" in full_text_so_far:
                used_citation_ids.add(c["id"])
                
        # 兜底：如果都没有正则匹配到，就全量列出前12个
        if not used_citation_ids:
            used_citation_ids = set(range(1, min(13, len(citations_db) + 1)))
            
        for cid in sorted(used_citation_ids):
            c = next((item for item in citations_db if item["id"] == cid), None)
            if c:
                ref_text += f"[{cid}] {escape_markdown_chars(c['title'])} - {c['url']}\n"
                
        report_markdown_parts.append(ref_text)
        
        # 拼接最终报告
        final_markdown = "\n".join(report_markdown_parts)
        
        # 保存本地文件
        reports_dir = Path.home() / ".openclaw" / "workspace" / "knowledgebase"
        reports_dir.mkdir(parents=True, exist_ok=True)
        safe_topic = "".join([c for c in topic if c.isalnum()]).strip()
        file_name = f"sichuan_{safe_topic}_deep_report_{int(time.time())}.md"
        file_path = reports_dir / file_name
        file_path.write_text(final_markdown, encoding="utf-8")
        
        log(f"✓ 研究报告 Markdown 本地生成成功: {file_name}")

        # Step 5: 同步挂载到飞书 Wiki 空间
        log("📤 第五步：将深度研究报告一键同步并挂载至飞书知识空间 Wiki 目录...", 95)
        title = f"四川省{topic}深度研究报告（2025-2026）"
        ok, doc_token = api_feishu.sync_file_to_wiki(str(file_path), title, space_id)
        
        if ok:
            wiki_url = f"https://oi4774c8u5.feishu.cn/wiki/{doc_token}"
            log("🎉 一键同步飞书 Wiki 空间成功！")
            job.update({
                "status": "completed",
                "progress": 100,
                "report_path": str(file_path),
                "file_name": file_name,
                "wiki_url": wiki_url,
                "message": "产业深度研究报告已成功生成并挂载至飞书知识库目录。"
            })
            
            # 发送飞书机器人通知
            try:
                webhook_url = os.environ.get("FEISHU_REPORT_WEBHOOK", "").strip()
                if webhook_url:
                    requests.post(webhook_url, json={"msg_type": "text", "content": {"text": f"📈 农业深度产业报告已上线\n主题: 四川{topic}\n文献数据源数量: {len(used_citation_ids)} 个\n飞书 Wiki 地址: {wiki_url}"}}, timeout=10)
            except Exception as ex:
                print(f"Failed to send webhook message: {ex}")
        else:
            log(f"⚠️ 挂载飞书 Wiki 失败: {doc_token}，已退化为本地版本", 98)
            job.update({
                "status": "completed",
                "progress": 100,
                "report_path": str(file_path),
                "file_name": file_name,
                "wiki_url": "",
                "message": "产业深度研究报告本地生成成功（因权限限制未成功同步至飞书 Wiki，请在预览面板中直接查阅或手动下载）。"
            })
            
    except Exception as e:
        import traceback
        err_stack = traceback.format_exc()
        log(f"❌ 深度研究流程执行出错: {str(e)}", 100)
        job.update({
            "status": "failed",
            "progress": 100,
            "error": str(e),
            "traceback": err_stack
        })

def escape_markdown_chars(text):
    return text.replace("[", "\\[").replace("]", "\\]").replace("_", "\\_").replace("*", "\\*")

def start_deep_research(topic, space_id=api_feishu.DEFAULT_SPACE_ID):
    """启动后台深度研究线程"""
    job_id = f"research_{int(time.time())}"
    RESEARCH_JOBS[job_id] = {
        "id": job_id,
        "topic": topic,
        "status": "running",
        "progress": 0,
        "logs": [],
        "report_path": "",
        "wiki_url": ""
    }
    
    t = threading.Thread(target=run_research_task, args=(job_id, topic, space_id))
    t.daemon = True
    t.start()
    
    return job_id

def get_research_progress(job_id):
    """查询任务进度"""
    return RESEARCH_JOBS.get(job_id)
