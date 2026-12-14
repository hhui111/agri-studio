import sys
from video_daemon import call_llm

topic = "大棚草莓种植技巧"
prompt = (
    f"作为专业的农业短视频编导，请根据主题「{topic}」写一段口播文案。\n"
    "要求：40字以内、1句悬念勾子、1句技巧干货、1句引导关注「芋灵辉农业信息」。\n"
    "**注意：禁止输出任何标题、序号、分析、思考过程或解释，只输出文案正文。**"
)

out = call_llm(prompt)
print("=== CALL_LLM OUT ===")
print(out)
