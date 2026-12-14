# -*- coding: utf-8 -*-
"""兼容层：豆包 feedcoop 搜索已停用（2026-11-04），统一转发到 web_search。

web_search = Tavily（多 key 轮换）优先 + Serper（Google）兜底。
保留本模块和 search() 签名，旧调用方无需改动。
旧实现备份：doubao_search.py.bak_20261104_feedcoop
"""
from web_search import search  # noqa: F401

__all__ = ["search"]


if __name__ == "__main__":
    import sys
    q = sys.argv[1] if len(sys.argv) > 1 else "农村土地流转合同注意事项"
    res = search(q, count=3)
    print(f"命中 {len(res)} 条")
    for r in res:
        print(f"  • [{r['origin']}] {r['title'][:50]} | {r['url'][:60]} | {r['site']}")
