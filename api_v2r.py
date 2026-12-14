# -*- coding: utf-8 -*-
import os
import re
import json
import sqlite3
import hashlib
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone, timedelta
from pathlib import Path
from urllib.parse import urlparse

CST = timezone(timedelta(hours=8))

class OpsError(ValueError):
    pass

def now():
    return datetime.now(CST)

def text_field(d, key, required=True, maximum=2000):
    v = str(d.get(key) if d.get(key) is not None else "").strip()
    if required and not v:
        raise OpsError(f"缺少必填字段: {key}")
    if len(v) > maximum:
        raise OpsError(f"字段 {key} 超过最大长度 {maximum}")
    return v

def numeric(d, key, low=0, high=1e9, integer=False):
    v = d.get(key)
    if v is None or v == "":
        raise OpsError(f"缺少数值字段: {key}")
    try:
        n = int(v) if integer else float(v)
    except (ValueError, TypeError):
        raise OpsError(f"字段 {key} 须为合法数值")
    if n < low or n > high:
        raise OpsError(f"字段 {key} 数值超出有效范围 [{low}, {high}]")
    return n

def date_field(d, key, future=False):
    v = text_field(d, key, True, 20)
    try:
        dt = datetime.strptime(v, "%Y-%m-%d").date()
    except ValueError:
        raise OpsError(f"字段 {key} 日期格式须为 YYYY-MM-DD")
    today = now().date()
    if future and dt < today:
        raise OpsError(f"字段 {key} 日期须为今天或未来日期")
    return v

def file_digest(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(65536):
            h.update(chunk)
    return h.hexdigest()

CST = timezone(timedelta(hours=8))

DEFAULT_PRESETS = [
    {
        "id": "v2r_land_001",
        "title": "新都30亩高标准连栋温室大棚",
        "region": "四川·成都·新都区",
        "area_mu": 30.0,
        "rent_annual": 1800.0,
        "lease_years": 8,
        "reality": {
            "road_width_m": 4.5,
            "road_type": "水泥硬化路",
            "truck_access": "9.6米货车可直接进地掉头",
            "water_source": "深水井1口 + 喷滴灌管网完备",
            "electricity": "三相农业生产用电专线到棚 (50kVA)",
            "soil_type": "黄壤沙壤土，pH 6.5，土层深度>60cm",
            "flaws": [
                "雨季大棚东侧边沟有约15米处排水稍缓，需疏浚",
                "距主变压器约220米，末端压降需留意大负荷启动",
            ],
            "documents_verified": [
                "村集体土地流转合规决议",
                "不动产权登记底账",
                "水质常规送检合格单",
            ],
        },
        "virtual": {
            "theme": "现代果蔬立体微农场 / 草莓亲子采摘基地",
            "plan_1to1": "利用钢构骨架改建为双层立体草莓高架栽培 + 动线休闲采摘区",
            "budget_tier": "10-15万轻量改造级",
            "projected_capacity": "年出产高品质草莓约3.5万斤，引入周末采摘会员客流",
            "flow_prompt": "Drone shot panning across a pristine modern high-tech glass greenhouse with clean steel frames and automated misting systems, surrounded by lush Sichuan countryside under bright natural sunlight, 9:16 vertical cinematography.",
        },
    },
    {
        "id": "v2r_land_002",
        "title": "眉山丹棱50亩不知火柑橘成熟果园",
        "region": "四川·眉山·丹棱县",
        "area_mu": 50.0,
        "rent_annual": 1200.0,
        "lease_years": 12,
        "reality": {
            "road_width_m": 3.5,
            "road_type": "碎石硬底缓坡道",
            "truck_access": "4.2米轻卡可进，大车需在村口转驳",
            "water_source": "山坪塘储水池(800立方) + 重力自流管灌",
            "electricity": "单相生活用电，农业动力电需新架线约80米",
            "soil_type": "紫色页岩发育土，有机质丰富，排水优良",
            "flaws": [
                "坡度约12-15度，机械化作业受限，需小型手扶农机",
                "树龄8年正值盛产，但有约8%植株需疏枝复壮",
            ],
            "documents_verified": ["承包经营权权属证书", "村委流转鉴证表"],
        },
        "virtual": {
            "theme": "高山精品柑橘定制农庄 / 认养认种生态园",
            "plan_1to1": "坡地阶梯保水固土改造，林下套种绿肥，打造树冠定制认养标牌区",
            "budget_tier": "8-12万生态激活级",
            "projected_capacity": "盛产期优质柑橘年产约15万斤，高端认养直配溢价30%",
            "flow_prompt": "Cinematic aerial view of terraced citrus orchard on sunny green hills in Sichuan, neat rows of mature orange trees with ripe fruit, small stone path, realistic documentary texture, 9:16 vertical.",
        },
    },
]


# All new records are additive; existing demo and production data remain intact.
import hashlib
import math
from urllib.parse import urlparse

KINDS = {
    "original": "现场原片",
    "aerial": "航拍原片",
    "soil": "土壤报告",
    "water": "水质报告",
    "infrastructure": "基建测绘",
    "rights": "权属材料",
}




class V2RPlatformEngine:
    def __init__(self, db_path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.files = self.db_path.parent / "uploads" / "v2r"
        self.files.mkdir(parents=True, exist_ok=True, mode=0o700)
        with self.db() as con:
            con.executescript("""
            CREATE TABLE IF NOT EXISTS v2r_properties (
              id TEXT PRIMARY KEY,title TEXT NOT NULL,region TEXT NOT NULL,area_mu REAL NOT NULL,
              rent_annual REAL NOT NULL,lease_years INTEGER NOT NULL,status TEXT NOT NULL,
              reality_json TEXT NOT NULL,virtual_json TEXT NOT NULL,created_at TEXT NOT NULL,updated_at TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS v2r_memberships (
              id TEXT PRIMARY KEY,tier TEXT NOT NULL,user_alias TEXT NOT NULL,
              entitlements_json TEXT NOT NULL,created_at TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS v2r_records (
              id TEXT PRIMARY KEY,kind TEXT NOT NULL,property_id TEXT NOT NULL DEFAULT '',
              payload TEXT NOT NULL,created_at TEXT NOT NULL);
            CREATE INDEX IF NOT EXISTS v2r_records_kind ON v2r_records(kind,property_id);
            """)
            columns = {r[1] for r in con.execute("PRAGMA table_info(v2r_properties)")}
            if "revision" not in columns:
                con.execute(
                    "ALTER TABLE v2r_properties ADD COLUMN revision INTEGER NOT NULL DEFAULT 1"
                )
            if "meta_json" not in columns:
                con.execute(
                    "ALTER TABLE v2r_properties ADD COLUMN meta_json TEXT NOT NULL DEFAULT '{}'"
                )
            # Do not reseed an emptied production library. Demos are explicitly separate.
            if not con.execute(
                "SELECT 1 FROM v2r_records WHERE id='schema-v2r-v3'"
            ).fetchone():
                if not con.execute("SELECT 1 FROM v2r_properties").fetchone():
                    for p in DEFAULT_PRESETS:
                        con.execute(
                            "INSERT INTO v2r_properties(id,title,region,area_mu,rent_annual,lease_years,status,reality_json,virtual_json,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                            (
                                p["id"],
                                p["title"],
                                p["region"],
                                p["area_mu"],
                                p["rent_annual"],
                                p["lease_years"],
                                "demo",
                                json.dumps(p["reality"], ensure_ascii=False),
                                json.dumps(p["virtual"], ensure_ascii=False),
                                now().isoformat(),
                                now().isoformat(),
                            ),
                        )
                self.put(con, "migration", "", {"version": 3}, "schema-v2r-v3")
            con.execute(
                "UPDATE v2r_properties SET status='demo' WHERE id IN ('v2r_land_001','v2r_land_002') AND status='active'"
            )

    @contextmanager
    def db(self):
        c = sqlite3.connect(self.db_path, timeout=15)
        c.row_factory = sqlite3.Row
        try:
            with c:
                yield c
        finally:
            c.close()

    def records(self, con, kind, prop=None):
        rows = con.execute(
            "SELECT * FROM v2r_records WHERE kind=?"
            + (" AND property_id=?" if prop is not None else "")
            + " ORDER BY created_at DESC",
            (kind, prop) if prop is not None else (kind,),
        )
        return [
            dict(
                json.loads(r["payload"]),
                id=r["id"],
                property_id=r["property_id"],
                created_at=r["created_at"],
            )
            for r in rows
        ]

    def record(self, con, identifier, kind):
        r = con.execute(
            "SELECT * FROM v2r_records WHERE id=? AND kind=?", (identifier, kind)
        ).fetchone()
        if not r:
            raise OpsError("记录不存在，请刷新后重试")
        return dict(
            json.loads(r["payload"]),
            id=r["id"],
            property_id=r["property_id"],
            created_at=r["created_at"],
        )

    def put(self, con, kind, prop, data, identifier=None):
        identifier = identifier or uuid.uuid4().hex
        con.execute(
            "INSERT INTO v2r_records VALUES(?,?,?,?,?)",
            (
                identifier,
                kind,
                prop,
                json.dumps(data, ensure_ascii=False),
                now().isoformat(),
            ),
        )
        return identifier

    def replace(self, con, kind, item):
        con.execute(
            "UPDATE v2r_records SET payload=? WHERE id=? AND kind=?",
            (json.dumps(item, ensure_ascii=False), item["id"], kind),
        )

    def event(self, con, prop, action, note):
        self.put(con, "event", prop, {"action": action, "note": note})

    def _property(self, con, identifier):
        r = con.execute(
            "SELECT * FROM v2r_properties WHERE id=?", (identifier,)
        ).fetchone()
        if not r:
            raise OpsError("地块资产档案不存在")
        p = dict(r)
        p["reality"] = json.loads(p.pop("reality_json"))
        p["virtual"] = json.loads(p.pop("virtual_json"))
        p["meta"] = json.loads(p.pop("meta_json"))
        return p

    def get_property(self, identifier):
        with self.db() as con:
            return self._property(con, identifier)

    def list_properties(self):
        with self.db() as con:
            return [
                self._property(con, r["id"])
                for r in con.execute(
                    "SELECT id FROM v2r_properties ORDER BY created_at DESC"
                )
            ]

    def writable(self, con, body):
        p = self._property(con, text_field(body, "property_id", maximum=80))
        if p["status"] in {"demo", "withdrawn"}:
            raise OpsError("演示或已撤回地块不能编辑；请新建真实草稿")
        if body.get("revision") != p["revision"]:
            raise OpsError("地块版本已变化，请关闭详情并刷新后重试")
        return p

    def bump(self, con, p, action):
        self.put(con, "property_version", p["id"], p)
        con.execute(
            "UPDATE v2r_properties SET revision=revision+1,status='draft',updated_at=? WHERE id=?",
            (now().isoformat(), p["id"]),
        )
        self.event(con, p["id"], action, "原版本保留，需重新复核和生成交付包")

    def fields(self, body):
        reality = body.get("reality") or {}
        virtual = body.get("virtual") or {}
        # 如果顶层直接传了实勘字段，自动兼容聚合到 reality 和 virtual
        if "truck_access" in body and "truck_access" not in reality:
            reality["truck_access"] = body.get("truck_access")
        if "road_width_m" in body and "road_width_m" not in reality:
            reality["road_width_m"] = body.get("road_width_m")
        if "road_type" in body and "road_type" not in reality:
            reality["road_type"] = body.get("road_type")
        if "flaws" in body and "flaws" not in reality:
            reality["flaws"] = body.get("flaws")
        if not isinstance(reality, dict) or not isinstance(virtual, dict):
            raise OpsError("求真资料和筑梦方案须分别提供对象")
        allowed = {
            "road_width_m",
            "road_type",
            "truck_access",
            "water_source",
            "electricity",
            "soil_type",
            "flaws",
            "documents_verified",
        }
        r = {}
        for k, v in reality.items():
            if k not in allowed:
                continue
            if k in {"flaws", "documents_verified"}:
                if (
                    not isinstance(v, list)
                    or len(v) > 30
                    or any(not isinstance(x, str) or len(x) > 500 for x in v)
                ):
                    raise OpsError("瑕疵与材料清单格式不正确")
                r[k] = [x.strip() for x in v if x.strip()]
            elif k == "road_width_m":
                if v not in ("", None):
                    r[k] = numeric({"value": v}, "value", 0, 100)
            else:
                r[k] = text_field({k: v}, k, False, 1000)
        v = {
            k: text_field(virtual, k, False, 2000)
            for k in [
                "theme",
                "plan_1to1",
                "budget_tier",
                "projected_capacity",
                "flow_prompt",
            ]
            if k in virtual
        }
        return (
            text_field(body, "title", maximum=100),
            text_field(body, "region", maximum=200),
            numeric(body, "area_mu", 0.01, 1e7),
            numeric(body, "rent_annual", 0, 1e7),
            numeric(body, "lease_years", 1, 100, True),
            r,
            v,
        )

    def create_property(self, body):
        if not isinstance(body, dict):
            raise OpsError("地块草稿格式不正确")
        title, region, area, rent, years, r, v = self.fields(body)
        identifier = "v2r_" + uuid.uuid4().hex[:16]
        meta = {
            k: text_field(body, k, False, 1000)
            for k in [
                "owner",
                "due_date",
                "commissioned_by",
                "paid_by",
                "conflict_note",
            ]
        }
        with self.db() as con:
            con.execute(
                "INSERT INTO v2r_properties(id,title,region,area_mu,rent_annual,lease_years,status,reality_json,virtual_json,created_at,updated_at,meta_json) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    identifier,
                    title,
                    region,
                    area,
                    rent,
                    years,
                    "draft",
                    json.dumps(r, ensure_ascii=False),
                    json.dumps(v, ensure_ascii=False),
                    now().isoformat(),
                    now().isoformat(),
                    json.dumps(meta, ensure_ascii=False),
                ),
            )
            self.event(con, identifier, "建档", "真实资料草稿，尚未核验")
        return self.get_property(identifier)

    def file_path(self, item):
        name = item.get("storage", "")
        p = (self.files / name).resolve()
        if (
            not name
            or Path(name).name != name
            or not p.is_relative_to(self.files.resolve())
            or not p.is_file()
        ):
            raise OpsError("证据原件不可用")
        return p

    def register_file(self, path, name):
        path = Path(path)
        with self.db() as con:
            identifier = self.put(
                con,
                "file",
                "",
                {
                    "name": name,
                    "storage": path.name,
                    "sha256": file_digest(path),
                    "size": path.stat().st_size,
                },
            )
        return identifier

    def ready(self, con, p):
        evidence = self.records(con, "evidence", p["id"])
        today = now().date().isoformat()
        accepted = [
            e
            for e in evidence
            if e.get("decision") == "accepted" and e.get("valid_until", "") >= today
        ]
        missing = [
            label
            for kind, label in KINDS.items()
            if not any(e["category"] == kind for e in accepted)
        ]
        if p["status"] != "verified":
            missing.insert(0, "地块尚未签署复核")
        if not p.get("meta", {}).get("reviewed_at"):
            missing.append("缺少复核签署")
        return list(dict.fromkeys(missing))

    def check_files(self, con, prop):
        for e in self.records(con, "evidence", prop):
            if e.get("decision") != "accepted":
                continue
            f = self.record(con, e["file_id"], "file")
            if file_digest(self.file_path(f)) != f["sha256"]:
                raise OpsError("证据原件已变化，需重新上传并复核")

    def public_package(self, con, p):
        missing = self.ready(con, p)
        if missing:
            raise OpsError("不能交付：" + "、".join(missing))
        self.check_files(con, p["id"])
        plans = [
            v
            for v in self.records(con, "plan", p["id"])
            if v.get("property_revision") == p["revision"]
        ]
        if not plans:
            raise OpsError("请先为当前地块版本登记筑梦方案")
        # Explicit public field allowlist: no document paths, originals, contacts or private notes.
        return {
            "schema_version": 1,
            "property_id": p["id"],
            "property_revision": p["revision"],
            "title": p["title"],
            "region": p["region"],
            "area_mu": p["area_mu"],
            "rent_per_mu_year": p["rent_annual"],
            "lease_years": p["lease_years"],
            "reality": {
                k: p["reality"].get(k)
                for k in [
                    "road_width_m",
                    "road_type",
                    "truck_access",
                    "water_source",
                    "electricity",
                    "soil_type",
                    "flaws",
                ]
            },
            "verification": {
                "reviewed_at": p["meta"]["reviewed_at"],
                "valid_until": min(
                    e["valid_until"]
                    for e in self.records(con, "evidence", p["id"])
                    if e.get("decision") == "accepted"
                ),
                "scope": "仅限已登记证据与签署范围",
            },
            "virtual": [
                {
                    k: v.get(k)
                    for k in [
                        "id",
                        "title",
                        "assumptions",
                        "budget_low",
                        "budget_high",
                        "cost_basis",
                        "scale_basis",
                        "disclosure",
                    ]
                }
                for v in plans
            ],
            "commission_rate": 0,
            "generated_at": now().isoformat(),
        }

    def command(self, body):
        op = text_field(body, "op", maximum=40)
        if op == "create":
            prop = self.create_property(body)
            return {"success": True, "message": "地块草稿已创建", "property": prop}
        with self.db() as con:
            con.execute("BEGIN IMMEDIATE")
            if op in {
                "update",
                "evidence",
                "review_evidence",
                "submit",
                "verify",
                "withdraw",
                "plan",
                "package",
                "contact",
            }:
                p = self.writable(con, body)
                if op == "update":
                    title, region, area, rent, years, r, v = self.fields(body)
                    self.bump(con, p, "修改地块")
                    meta = {
                        k: text_field(body, k, False, 1000)
                        for k in [
                            "owner",
                            "due_date",
                            "commissioned_by",
                            "paid_by",
                            "conflict_note",
                        ]
                    }
                    con.execute(
                        "UPDATE v2r_properties SET title=?,region=?,area_mu=?,rent_annual=?,lease_years=?,reality_json=?,virtual_json=?,meta_json=? WHERE id=?",
                        (
                            title,
                            region,
                            area,
                            rent,
                            years,
                            json.dumps(r, ensure_ascii=False),
                            json.dumps(v, ensure_ascii=False),
                            json.dumps(meta, ensure_ascii=False),
                            p["id"],
                        ),
                    )
                elif op == "evidence":
                    category = text_field(body, "category", maximum=30)
                    if category not in KINDS:
                        raise OpsError("请选择有效证据类别")
                    f = self.record(
                        con, text_field(body, "file_id", maximum=80), "file"
                    )
                    path = self.file_path(f)
                    if category in {
                        "original",
                        "aerial",
                    } and path.suffix.lower() not in {".mp4", ".mov", ".m4v"}:
                        raise OpsError("现场及航拍证据必须是原始视频")
                    if (
                        body.get("original_confirmed") is not True
                        or body.get("rights_confirmed") is not True
                    ):
                        raise OpsError(
                            "请确认原件来源与使用授权，AI素材不得作为验真证据"
                        )
                    e = {
                        k: text_field(body, k, maximum=1000)
                        for k in ["collector", "location", "description"]
                    }
                    e.update(
                        category=category,
                        file_id=f["id"],
                        sha256=f["sha256"],
                        captured_at=date_field(body, "captured_at"),
                        valid_until=date_field(body, "valid_until", True),
                        decision="pending",
                        original_confirmed=True,
                        rights_confirmed=True,
                    )
                    if any(
                        x["file_id"] == f["id"] and x["category"] == category
                        for x in self.records(con, "evidence", p["id"])
                    ):
                        raise OpsError("同类别原件已登记，请勿重复提交")
                    self.bump(con, p, "登记证据")
                    self.put(con, "evidence", p["id"], e)
                elif op == "review_evidence":
                    e = self.record(
                        con, text_field(body, "evidence_id", maximum=80), "evidence"
                    )
                    if e["property_id"] != p["id"]:
                        raise OpsError("证据不属于该地块")
                    reviewer = text_field(body, "reviewer", maximum=60)
                    if reviewer == e["collector"]:
                        raise OpsError("复核人须与采集人不同")
                    decision = body.get("decision")
                    if decision not in {"accepted", "rejected"}:
                        raise OpsError("请选择通过或退回")
                    note = text_field(body, "note", maximum=1000)
                    f = self.record(con, e["file_id"], "file")
                    if file_digest(self.file_path(f)) != e["sha256"]:
                        raise OpsError("证据原件已变化")
                    if e.get("decision") != "pending":
                        self.bump(con, p, "变更证据结论")
                    e.update(
                        decision=decision,
                        reviewer=reviewer,
                        review_note=note,
                        reviewed_at=now().isoformat(),
                    )
                    self.replace(con, "evidence", e)
                    self.event(
                        con,
                        p["id"],
                        "证据复核",
                        f"{KINDS[e['category']]} · {reviewer} · {decision} · {note}",
                    )
                elif op == "submit":
                    missing = [
                        label
                        for k, label in KINDS.items()
                        if not any(
                            e["category"] == k
                            for e in self.records(con, "evidence", p["id"])
                        )
                    ]
                    if missing:
                        raise OpsError("请先登记：" + "、".join(missing))
                    con.execute(
                        "UPDATE v2r_properties SET status='in_review',updated_at=? WHERE id=?",
                        (now().isoformat(), p["id"]),
                    )
                    self.event(con, p["id"], "送审", "等待逐项复核与签署")
                elif op == "verify":
                    if p["status"] != "in_review":
                        raise OpsError("请先送审，再完成签署")
                    missing = [
                        m
                        for m in self.ready(con, p)
                        if m not in {"地块尚未签署复核", "缺少复核签署"}
                    ]
                    if missing:
                        raise OpsError("尚未通过或已过期：" + "、".join(missing))
                    reviewer = text_field(body, "reviewer", maximum=60)
                    if any(
                        e["collector"] == reviewer
                        for e in self.records(con, "evidence", p["id"])
                    ):
                        raise OpsError("签署人须独立于本地块采集人")
                    if body.get("confirmed") is not True:
                        raise OpsError("请确认范围和利益关系已核对")
                    if not all(
                        p["meta"].get(k)
                        for k in [
                            "owner",
                            "commissioned_by",
                            "paid_by",
                            "conflict_note",
                        ]
                    ):
                        raise OpsError(
                            "请先补齐负责人、委托方、费用承担方与利益关系说明"
                        )
                    self.check_files(con, p["id"])
                    meta = dict(
                        p["meta"],
                        reviewer=reviewer,
                        review_note=text_field(body, "note", maximum=2000),
                        reviewed_at=now().isoformat(),
                    )
                    con.execute(
                        "UPDATE v2r_properties SET status='verified',meta_json=?,updated_at=? WHERE id=?",
                        (
                            json.dumps(meta, ensure_ascii=False),
                            now().isoformat(),
                            p["id"],
                        ),
                    )
                    self.event(
                        con, p["id"], "签署复核", reviewer + "：" + meta["review_note"]
                    )
                elif op == "withdraw":
                    note = text_field(body, "note", maximum=1000)
                    con.execute(
                        "UPDATE v2r_properties SET status='withdrawn',updated_at=? WHERE id=?",
                        (now().isoformat(), p["id"]),
                    )
                    self.event(con, p["id"], "撤回", note)
                elif op == "plan":
                    low = numeric(body, "budget_low")
                    high = numeric(body, "budget_high", low)
                    plan = {
                        k: text_field(body, k, maximum=2000)
                        for k in ["title", "assumptions", "cost_basis", "scale_basis"]
                    }
                    plan.update(
                        property_revision=p["revision"],
                        budget_low=low,
                        budget_high=high,
                        disclosure="AI概念方案，非现场实景；预算为估算，非施工报价或收益承诺",
                    )
                    self.put(con, "plan", p["id"], plan)
                    self.event(con, p["id"], "新增筑梦方案", plan["title"])
                elif op == "package":
                    package = self.public_package(con, p)
                    canonical = dict(package)
                    canonical.pop("generated_at")
                    digest = hashlib.sha256(
                        json.dumps(
                            canonical, ensure_ascii=False, sort_keys=True
                        ).encode()
                    ).hexdigest()
                    old = next(
                        (
                            x
                            for x in self.records(con, "package", p["id"])
                            if x.get("sha256") == digest
                        ),
                        None,
                    )
                    identifier = (
                        old["id"]
                        if old
                        else self.put(
                            con,
                            "package",
                            p["id"],
                            {
                                "property_revision": p["revision"],
                                "sha256": digest,
                                "package": package,
                                "state": "prepared",
                            },
                        )
                    )
                    return {
                        "success": True,
                        "id": identifier,
                        "package": old["package"] if old else package,
                        "message": "本地交付包已准备，尚未同步小程序",
                    }
                elif op == "contact":
                    contact = {
                        k: text_field(body, k, maximum=500)
                        for k in ["name", "contact", "authorization"]
                    }
                    contact["valid_until"] = date_field(body, "valid_until", True)
                    if body.get("confirmed") is not True:
                        raise OpsError("须确认联系人已授权会员直联")
                    contact["active"] = True
                    self.put(con, "contact", p["id"], contact)
                    self.event(
                        con,
                        p["id"],
                        "联系人授权",
                        "已登记；仅在单独授权查看时返回联系方式",
                    )
            elif op == "package_receipt":
                pack = self.record(con, text_field(body, "id", maximum=80), "package")
                p = self._property(con, pack["property_id"])
                if self.ready(con, p) or pack["property_revision"] != p["revision"]:
                    raise OpsError("地块已失效或版本变化，不能登记交付成功")
                url = text_field(body, "url", maximum=1000)
                if urlparse(url).scheme != "https" or not urlparse(url).hostname:
                    raise OpsError("请填写实际CMS的HTTPS详情链接")
                if pack.get("state") == "recorded":
                    raise OpsError("回执已登记，不可覆盖")
                pack.update(
                    state="recorded",
                    url=url,
                    receipt=text_field(body, "receipt", maximum=1000),
                    operator=text_field(body, "operator", maximum=60),
                    recorded_at=now().isoformat(),
                )
                self.replace(con, "package", pack)
                self.event(
                    con, p["id"], "人工登记CMS回执", "仅为人工留痕，未自动验证CMS"
                )
            elif op == "lead":
                prop = text_field(body, "property_id", False, 80)
                if prop and self._property(con, prop)["status"] in {
                    "demo",
                    "withdrawn",
                }:
                    raise OpsError("线索不能关联演示或已撤回地块")
                lead = {
                    k: text_field(body, k, maximum=500)
                    for k in [
                        "alias",
                        "region",
                        "purpose",
                        "budget",
                        "timeline",
                        "source",
                    ]
                }
                lead["production_id"] = text_field(body, "production_id", False, 80)
                if lead["production_id"]:
                    row = con.execute(
                        "SELECT payload FROM productions WHERE id=?",
                        (lead["production_id"],),
                    ).fetchone()
                    if not row or (
                        prop and json.loads(row["payload"]).get("property_id") != prop
                    ):
                        raise OpsError("来源作品须属于所选地块")
                if body.get("consent") is not True:
                    raise OpsError("请确认对方有联系意愿")
                lead.update(state="new", consent=True)
                self.put(con, "lead", prop, lead)
            elif op == "lead_state":
                lead = self.record(con, text_field(body, "id", maximum=80), "lead")
                if body.get("state") not in {"new", "qualified", "serving", "closed"}:
                    raise OpsError("线索状态不正确")
                lead.update(
                    state=body["state"], note=text_field(body, "note", maximum=1000)
                )
                self.replace(con, "lead", lead)
            elif op == "order":
                lead = self.record(con, text_field(body, "lead_id", maximum=80), "lead")
                order = {
                    k: text_field(body, k, maximum=1000)
                    for k in ["tier", "deliverables"]
                }
                order.update(
                    lead_id=lead["id"],
                    user_alias=lead["alias"],
                    amount=numeric(body, "amount", 0.01, 1e6),
                    valid_until=date_field(body, "valid_until", True),
                    state="pending",
                    channel="manual",
                    commission=0,
                )
                self.put(con, "order", lead["property_id"], order)
            elif op == "order_state":
                order = self.record(con, text_field(body, "id", maximum=80), "order")
                target = body.get("state")
                if (order["state"], target) not in {
                    ("pending", "paid"),
                    ("pending", "cancelled"),
                    ("paid", "refunded"),
                }:
                    raise OpsError("订单状态不允许此变更")
                operator = text_field(body, "operator", maximum=60)
                proof = text_field(body, "proof", maximum=1000)
                if target == "paid":
                    transaction = text_field(body, "transaction", maximum=160)
                    if any(
                        o.get("transaction") == transaction
                        for o in self.records(con, "order")
                    ):
                        raise OpsError("该收款凭证编号已被登记")
                    if order["valid_until"] < now().date().isoformat():
                        raise OpsError("订单权益已到期，请新建订单")
                    order["transaction"] = transaction
                order.update(
                    state=target,
                    operator=operator,
                    proof=proof,
                    updated_at=now().isoformat(),
                )
                self.replace(con, "order", order)
                self.event(
                    con,
                    order["property_id"],
                    "订单" + target,
                    order["id"] + " · 人工核对记录，不触发转账或退款",
                )
            elif op == "revoke_contact":
                contact = self.record(
                    con, text_field(body, "id", maximum=80), "contact"
                )
                contact["active"] = False
                self.replace(con, "contact", contact)
                self.event(
                    con,
                    contact["property_id"],
                    "撤回联系人授权",
                    text_field(body, "note", maximum=1000),
                )
            elif op == "access":
                order = self.record(
                    con, text_field(body, "order_id", maximum=80), "order"
                )
                prop = text_field(body, "property_id", maximum=80)
                p = self._property(con, prop)
                if (
                    order["state"] != "paid"
                    or order["valid_until"] < now().date().isoformat()
                    or order["property_id"] != prop
                    or self.ready(con, p)
                ):
                    raise OpsError("订单未核对收款、权益已到期或地块不在有效授权范围")
                operator = text_field(body, "operator", maximum=60)
                contacts = [
                    x
                    for x in self.records(con, "contact", prop)
                    if x.get("active") and x["valid_until"] >= now().date().isoformat()
                ]
                if not contacts:
                    raise OpsError("没有有效的联系人授权")
                self.put(
                    con,
                    "access",
                    prop,
                    {
                        "order_id": order["id"],
                        "operator": operator,
                        "contact_id": contacts[0]["id"],
                    },
                )
                return {
                    "success": True,
                    "contact": {
                        k: contacts[0][k] for k in ["name", "contact", "valid_until"]
                    },
                    "message": "已核对该订单权益并记录本次查看；未发送给任何人",
                }
            elif op == "delivery":
                order = self.record(
                    con, text_field(body, "order_id", maximum=80), "order"
                )
                if (
                    order["state"] != "paid"
                    or order["valid_until"] < now().date().isoformat()
                ):
                    raise OpsError("订单未收款或权益已失效")
                self.put(
                    con,
                    "delivery",
                    order["property_id"],
                    {
                        "order_id": order["id"],
                        "operator": text_field(body, "operator", maximum=60),
                        "note": text_field(body, "note", maximum=2000),
                    },
                )
            else:
                raise OpsError("未知业务操作")
        return {"success": True, "message": "已保存到新工作台"}

    def context(self):
        with self.db() as con:
            props = [
                self._property(con, r["id"])
                for r in con.execute(
                    "SELECT id FROM v2r_properties ORDER BY created_at DESC"
                )
            ]
            for p in props:
                p["blockers"] = self.ready(con, p)
                p["evidence_count"] = len(self.records(con, "evidence", p["id"]))
                p["effective_status"] = (
                    "expired"
                    if p["status"] == "verified" and p["blockers"]
                    else p["status"]
                )
            result = {
                "properties": props,
                "kinds": KINDS,
                "integration": {"cms": "manual_export", "payment": "manual_ledger"},
            }
            for kind in [
                "evidence",
                "plan",
                "package",
                "lead",
                "order",
                "delivery",
                "event",
                "access",
            ]:
                result[kind + "s"] = self.records(con, kind)
            result["contacts"] = [
                {
                    k: v
                    for k, v in c.items()
                    if k not in {"name", "contact", "authorization"}
                }
                for c in self.records(con, "contact")
            ]
            result["files"] = [
                {k: v for k, v in f.items() if k != "storage"}
                for f in self.records(con, "file")
            ]
            real = [p for p in props if p["status"] != "demo"]
            paid = [o for o in result["orders"] if o["state"] == "paid"]
            result["metrics"] = {
                "properties": len(real),
                "verified": sum(not p["blockers"] for p in real),
                "pending": sum(
                    p["status"] not in {"verified", "withdrawn"}
                    or p["effective_status"] == "expired"
                    for p in real
                ),
                "leads": len(result["leads"]),
                "paid_orders": len(paid),
                "manual_receipts": sum(o["amount"] for o in paid),
                "active_entitlements": sum(
                    o["valid_until"] >= now().date().isoformat() for o in paid
                ),
                "deliveries": len(result["deliverys"]),
            }
            return result

    def generate_miniprogram_markdown(self, prop_id):
        p = self.get_property(prop_id)
        label = (
            "演示数据，未实勘"
            if p["status"] == "demo"
            else "草稿，未实勘"
            if p["status"] == "draft"
            else "档案资料，核验范围以逐项证据为准"
        )
        docs = "\n".join(
            "- [ ] " + str(x) + "（待核对原件与权属）"
            for x in p["reality"].get("documents_verified", [])
        )
        return f"# {p['title']}\n\n状态：{label}。不能直接同步发布。\n\n区域：{p['region']}\n面积：{p['area_mu']}亩\n参考租金：{p['rent_annual']}元/亩/年\n\n## 求真资料草稿\n{json.dumps(p['reality'], ensure_ascii=False, indent=2)}\n{docs}\n\n## 筑梦概念\n{json.dumps(p['virtual'], ensure_ascii=False, indent=2)}\n\n仅供内部核验；正式交付请使用通过复核的版本化交付包。AI概念不是实景或收益承诺。"

    def content_gate(self, production, con=None):
        if not production.get("property_id"):
            return
        if con is None:
            with self.db() as c:
                return self.content_gate(production, c)
        p = self._property(con, production["property_id"])
        if production.get("property_revision") != p["revision"] or self.ready(con, p):
            raise OpsError("关联地块未通过复核、已失效或版本变化，请重新绑定有效版本")
        track = production.get("track")
        if track not in {"reality", "virtual"}:
            raise OpsError("地块内容必须选择求真或筑梦")
        self.check_files(con, p["id"])
        if track == "reality":
            if production.get("declaration_type") != "none":
                raise OpsError("求真内容须使用实拍声明，AI画面不能作为地块证据")
            evidence = [
                e
                for e in self.records(con, "evidence", p["id"])
                if e["category"] in {"original", "aerial"}
                and e.get("decision") == "accepted"
            ]
            hashes = {e["sha256"] for e in evidence}
            if not production.get("clips"):
                raise OpsError("求真内容须绑定已核验原片")
            for clip in production["clips"]:
                asset = con.execute(
                    "SELECT path FROM studio_assets WHERE id=?", (clip.get("asset_id"),)
                ).fetchone()
                if not asset or file_digest(asset["path"]) not in hashes:
                    raise OpsError("求真画面必须全部来自该地块已核验原片")
        else:
            if production.get("declaration_type") != "ai_generated":
                raise OpsError("筑梦内容须保留AI声明")
            plan = self.record(con, production.get("plan_id", ""), "plan")
            if (
                plan["property_id"] != p["id"]
                or plan["property_revision"] != p["revision"]
            ):
                raise OpsError("筑梦方案与地块版本不匹配")