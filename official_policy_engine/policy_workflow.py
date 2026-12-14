"""Persist a six-account plan before atomically queuing eligible account videos."""

import json
import uuid
from .operations import KEYS, OpsError, now
from .policy_allocation import build_allocation, profile_fingerprint, VERSION


class PolicyWorkflowMixin:
    def policy_accounts(self, include_recent=False):
        result = {}
        for key in KEYS:
            account, positioning = self.account(key)
            if not positioning.get("role"):
                raise OpsError("请先补齐六账号定位，再自动分配政策")
            result[key] = {"name": account["nickname"], "positioning": positioning}
        if include_recent:
            with self.db() as con:
                rows = [
                    json.loads(r["payload"])
                    for r in con.execute(
                        "SELECT payload FROM productions ORDER BY rowid DESC LIMIT 300"
                    )
                ]
            for key in result:
                result[key]["recent_topics"] = [
                    {
                        "title": p["title"],
                        "question": p.get("account_assignment", {}).get("question", ""),
                        "source_url": p.get("source_evidence", {}).get("url", ""),
                    }
                    for p in rows
                    if p["account_key"] == key and p.get("render")
                ][:8]
        return result

    def prepare_policy_allocation(self, row, payload, folder, progress):
        from .official_video import capture_source

        accounts = self.policy_accounts(include_recent=True)
        folder.mkdir(parents=True, exist_ok=True)
        progress("核验官方文件，先评估六账号，不预设制作数量", "verify", 10)
        evidence = capture_source(payload.get("source_url", ""), folder, "allocation")
        allocation = build_allocation(
            evidence, accounts, self.planner_config(), progress, folder
        )
        payload.update(
            allocation=allocation,
            source_evidence=evidence,
            allocation_folder=str(folder),
        )
        # A single-account selection is a restriction, never permission to bypass eligibility.
        selected = [
            r
            for r in allocation["accounts"]
            if r["decision"] == "ready"
            and (
                payload.get("allocation_scope") == "matrix"
                or r["account_key"] == payload["account_key"]
            )
        ]
        with self.db() as con:
            con.execute("BEGIN IMMEDIATE")
            current = con.execute(
                "SELECT phase FROM production_runs WHERE id=?", (row["id"],)
            ).fetchone()
            parent = self.get_production(row["production_id"], con)
            if (
                not current
                or current["phase"] != "assembling"
                or parent["revision"] != payload["revision"]
            ):
                raise OpsError("任务状态已变化，分配结果未覆盖")
            children = []
            for assignment in selected:
                key = assignment["account_key"]
                account, positioning = self.account(key)
                identifier = uuid.uuid4().hex
                production_id = "v2_" + uuid.uuid4().hex
                child = dict(
                    parent,
                    id=production_id,
                    account_key=key,
                    account_id=account["id"],
                    account_name=account["nickname"],
                    revision=1,
                    title=assignment["question"][:100],
                    script="",
                    facts="来源：" + evidence["url"],
                    role=positioning.get("role", ""),
                    taboos=positioning.get("taboo_topics", []),
                    state="选题与脚本",
                    clips=[],
                    cover="",
                    subtitles="",
                    audio_id="",
                    topic="",
                    memory_snapshot=[],
                    baseline_review_id=None,
                    policy_allocation=allocation,
                    policy_parent_id=row["id"],
                    created_at=now().isoformat(),
                    draft_method="政策议题与账号匹配通过，等待差异化脚本",
                    experiment=assignment["business_value"]
                    + "；观察："
                    + assignment["metric"],
                )
                for field in (
                    "render",
                    "audit",
                    "receipt",
                    "series_episodes",
                    "source_legacy_task_id",
                ):
                    child.pop(field, None)
                child_payload = dict(
                    payload,
                    account_key=key,
                    topic="",
                    interpretation_mode="full"
                    if payload.get("interpretation_mode") == "full"
                    and payload.get("allocation_scope") == "single"
                    else "account",
                    allocation_scope="single",
                    allocation_parent_id=row["id"],
                    revision=1,
                    source_url=evidence["url"],
                    message="账号分配通过，等待生成本账号脚本与成片",
                    progress={"stage": "queued", "percent": 0},
                    resume="queued_assembly",
                    created_at=now().isoformat(),
                )
                con.execute(
                    "INSERT INTO productions VALUES(?,?,?,?,?,?)",
                    (
                        production_id,
                        key,
                        "policy:" + row["id"] + ":" + key,
                        1,
                        json.dumps(child, ensure_ascii=False),
                        now().isoformat(),
                    ),
                )
                con.execute(
                    "INSERT INTO production_runs VALUES(?,?,?,?,?)",
                    (
                        identifier,
                        production_id,
                        "policy-" + row["id"] + "-" + key,
                        "queued_assembly",
                        json.dumps(child_payload, ensure_ascii=False),
                    ),
                )
                children.append(
                    {
                        "run_id": identifier,
                        "production_id": production_id,
                        "account_key": key,
                        "account_name": account["nickname"],
                    }
                )
            parent.update(
                policy_allocation=allocation,
                policy_children=children,
                title="账号分配：" + evidence["title"][:80],
                script="",
                clips=[],
                state="政策分配计划",
                draft_method="文件核验、议题拆解、六账号匹配与制作条件检验",
            )
            self.save_production(con, parent)
            payload.update(
                policy_children=children,
                message=f"分配完成：{len(children)}个账号进入制作；其余账号保留理由和待补条件",
                progress={"stage": "allocated", "percent": 100},
                updated_at=now().isoformat(),
            )
            con.execute(
                "UPDATE production_runs SET phase=?,payload=? WHERE id=?",
                ("allocated", json.dumps(payload, ensure_ascii=False), row["id"]),
            )
            self.event(
                con,
                "policy_accounts_allocated",
                {"run_id": row["id"], "children": children, "version": VERSION},
            )

    def verified_policy_assignment(self, payload):
        with self.db() as con:
            row = con.execute(
                "SELECT payload FROM production_runs WHERE id=? AND phase=?",
                (payload["allocation_parent_id"], "allocated"),
            ).fetchone()
        if not row:
            raise OpsError("缺少已完成的账号分配记录")
        allocation = json.loads(row["payload"])["allocation"]
        if allocation["version"] != VERSION or allocation[
            "accounts_sha256"
        ] != profile_fingerprint(self.policy_accounts()):
            raise OpsError("账号定位或分配规则已变化，请重新分析原文")
        if not any(
            r["account_key"] == payload["account_key"] and r["decision"] == "ready"
            for r in allocation["accounts"]
        ):
            raise OpsError("该账号未通过政策制作条件")
        return allocation
