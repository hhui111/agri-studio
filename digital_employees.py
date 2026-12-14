"""
数字员工花名册 · 角色层（Loop 5 指挥调度）

背景：LOOPS.md 描述了 6 个数字员工，但此前代码里没有任何 roster
数据结构——花名只作为零散提示词字符串出现。本模块补上「角色层」，
把每个数字员工映射到工作台里【已存在】的能力（action），使
「辉哥 → 数字员工 → 执行」的调度语义有据可依。

设计原则：
- 只做角色化封装，不新增业务逻辑；每个 bound_action 都指向主程序
  已注册的真实 action。
- 花名册是 8899 上的按钮。人设、记忆和派单在 DeepSeek Harness，不在这里。
- 尚无对应能力的角色（如人事）显式标记 implemented=False，作为占位，
  避免文档与代码再次脱节。
"""

# 数字员工花名册
# name        : 花名
# division    : 所属职能
# bound_action : 绑定的主程序 action（None 表示能力尚未实现）
# capability  : 能力说明
# implemented : 底层能力是否已存在
ROSTER = [
    {
        "name": "小芋",
        "division": "总裁办",
        "bound_action": "daily_video_workflow_quick_start",
        "capability": "每日运营编排：一键触发当日视频生产流水线",
        "implemented": True,
    },
    {
        "name": "九万",
        "division": "市场",
        "bound_action": "daily_video_workflow_start",
        "capability": "内容生产调度：按选题启动矩阵视频工作流",
        "implemented": True,
    },
    {
        "name": "九条",
        "division": "研发",
        "bound_action": "audit.start_research",
        "capability": "研究引擎：农业/AI 前沿情报深度研究",
        "implemented": True,
    },
    {
        "name": "发财",
        "division": "财务",
        "bound_action": "audit.cost_summary",
        "capability": "成本与 ROI 审计：模型调用成本核算",
        "implemented": True,
    },
    {
        "name": "二筒",
        "division": "技术",
        "bound_action": "audit.health_check",
        "capability": "健康巡检与自愈：组件探针与恢复预案",
        "implemented": True,
    },
    {
        "name": "幺鸡",
        "division": "人事",
        "bound_action": None,
        "capability": "组织与人事职能（能力待建，当前为占位）",
        "implemented": False,
    },
    {
        "name": "短视频运营助手",
        "division": "短视频运营",
        "bound_action": "creator_assistant_diagnose",
        "capability": "Hermes 短视频运营助手机器人：专门负责管理运行短视频，分管账号运营和曝光自动化两大子页签",
        "implemented": True,
    },
]


def list_roster():
    """返回数字员工花名册（只读）。

    供运营驾驶舱/Loop 全景展示，以及未来按角色分发调度使用。
    """
    return {
        "success": True,
        "total": len(ROSTER),
        "implemented": sum(1 for e in ROSTER if e["implemented"]),
        "roster": ROSTER,
    }


def get_employee(name):
    """按花名查一个数字员工。"""
    for e in ROSTER:
        if e["name"] == name:
            return e
    return None
