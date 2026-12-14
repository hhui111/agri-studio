#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Yulinghui agricultural video transition library (50 Jianying/CapCut Standard)."""
import random

# The 50 most used transitions from Jianying (CapCut)
TRANSITION_LIBRARY = [
    {
        "id": "jy_cross_dissolve",
        "name": "叠化",
        "ffmpeg": "dissolve",
        "duration": 0.45,
        "style": "agri_promo",
        "tags": ["agri_promo", "常用", "经典", "自然"],
        "weight": 10,
        "desc": "剪映最经典的渐变过渡，柔和自然，百搭首选。",
    },
    {
        "id": "jy_fade_to_black",
        "name": "闪黑",
        "ffmpeg": "fadeblack",
        "duration": 0.50,
        "style": "ending",
        "tags": ["ending", "常用", "段落切换"],
        "weight": 8,
        "desc": "画面逐渐黑屏再淡入，适合大转折或视频收尾。",
    },
    {
        "id": "jy_fade_to_white",
        "name": "闪白",
        "ffmpeg": "fadewhite",
        "duration": 0.40,
        "style": "commerce",
        "tags": ["commerce", "常用", "爆点"],
        "weight": 9,
        "desc": "画面瞬间亮场白闪切入，极具短视频感与呼吸感。",
    },
    {
        "id": "jy_slide_left",
        "name": "运镜左移",
        "ffmpeg": "slideleft",
        "duration": 0.44,
        "style": "agri_promo",
        "tags": ["agri_promo", "常用", "平移"],
        "weight": 8,
        "desc": "镜头向左滑动平移，顺滑切换到右侧画面素材。",
    },
    {
        "id": "jy_slide_right",
        "name": "运镜右移",
        "ffmpeg": "slideright",
        "duration": 0.44,
        "style": "agri_promo",
        "tags": ["agri_promo", "常用", "平移"],
        "weight": 8,
        "desc": "镜头向右滑动平移，适合连续展示道路和空间。",
    },
    {
        "id": "jy_slide_up",
        "name": "运镜上移",
        "ffmpeg": "slideup",
        "duration": 0.45,
        "style": "agri_promo",
        "tags": ["agri_promo", "设施", "空间打开"],
        "weight": 7,
        "desc": "镜头向上平移拉升，适合展示大棚内部或高空视角。",
    },
    {
        "id": "jy_slide_down",
        "name": "运镜下移",
        "ffmpeg": "slidedown",
        "duration": 0.45,
        "style": "agri_promo",
        "tags": ["agri_promo", "细节", "土地"],
        "weight": 7,
        "desc": "镜头向下平移下沉，适用于切到近景土壤或作物特写。",
    },
    {
        "id": "jy_zoom_in",
        "name": "推进",
        "ffmpeg": "zoomin",
        "duration": 0.38,
        "style": "commerce",
        "tags": ["commerce", "常用", "卖点"],
        "weight": 8,
        "desc": "快速将画面向前拉近，瞬间聚焦特写或重点农产品。",
    },
    {
        "id": "jy_zoom_out",
        "name": "拉远",
        "ffmpeg": "distance",
        "duration": 0.38,
        "style": "commerce",
        "tags": ["commerce", "常用", "全景"],
        "weight": 8,
        "desc": "镜头平滑拉远，从特写自然过渡到宏观全景环境。",
    },
    {
        "id": "jy_wipe_left",
        "name": "左推",
        "ffmpeg": "wipeleft",
        "duration": 0.42,
        "style": "agri_promo",
        "tags": ["agri_promo", "擦除"],
        "weight": 8,
        "desc": "横向擦除过渡，经典的侧向擦除效果，简洁明了。",
    },
    {
        "id": "jy_wipe_right",
        "name": "右推",
        "ffmpeg": "wiperight",
        "duration": 0.42,
        "style": "agri_promo",
        "tags": ["agri_promo", "擦除"],
        "weight": 7,
        "desc": "与左推配合交替使用，保持视频多镜头切换的丰富度。",
    },
    {
        "id": "jy_wipe_up",
        "name": "上推",
        "ffmpeg": "wipeup",
        "duration": 0.40,
        "style": "talking",
        "tags": ["talking", "口播"],
        "weight": 7,
        "desc": "垂直向上擦除滑动，口播短视频高频使用的衔接手法。",
    },
    {
        "id": "jy_wipe_down",
        "name": "下推",
        "ffmpeg": "wipedown",
        "duration": 0.40,
        "style": "talking",
        "tags": ["talking", "条约"],
        "weight": 7,
        "desc": "垂直向下擦除滑动，常用于章节列表、要点展示。",
    },
    {
        "id": "jy_circle_open",
        "name": "圆形展开",
        "ffmpeg": "circleopen",
        "duration": 0.50,
        "style": "agri_promo",
        "tags": ["agri_promo", "形状", "开幕"],
        "weight": 7,
        "desc": "经典的镜头圆形向外展开，多用于开场或地块展示。",
    },
    {
        "id": "jy_circle_close",
        "name": "圆形聚焦",
        "ffmpeg": "circleclose",
        "duration": 0.50,
        "style": "ending",
        "tags": ["ending", "聚焦"],
        "weight": 6,
        "desc": "从四周圆心收缩聚焦，将视线汇聚到联系方式等卖点。",
    },
    {
        "id": "jy_blur_dissolve",
        "name": "模糊",
        "ffmpeg": "smoothleft",
        "duration": 0.45,
        "style": "talking",
        "tags": ["talking", "模糊", "顺滑"],
        "weight": 9,
        "desc": "带有高斯模糊的混合溶解，轻量无痕，非常优雅。",
    },
    {
        "id": "jy_pixelize",
        "name": "像素化",
        "ffmpeg": "pixelize",
        "duration": 0.38,
        "style": "commerce",
        "tags": ["commerce", "特效", "像素"],
        "weight": 6,
        "desc": "数码马赛克像素闪切过渡，自带动感与现代时尚属性。",
    },
    {
        "id": "jy_horz_slice",
        "name": "横向切片",
        "ffmpeg": "hlslice",
        "duration": 0.38,
        "style": "commerce",
        "tags": ["commerce", "切片"],
        "weight": 6,
        "desc": "画面分成多条横向滑出，带货短视频快节奏卡点利器。",
    },
    {
        "id": "jy_vert_slice",
        "name": "竖向切片",
        "ffmpeg": "vuslice",
        "duration": 0.38,
        "style": "commerce",
        "tags": ["commerce", "切片"],
        "weight": 6,
        "desc": "画面被分成多列竖向滑出，完美契合移动端竖屏美学。",
    },
    {
        "id": "jy_vertical_open",
        "name": "竖直门缝",
        "ffmpeg": "vertopen",
        "duration": 0.45,
        "style": "talking",
        "tags": ["talking", "遮罩"],
        "weight": 7,
        "desc": "像大门在中间竖向推开，营造更高级的空间开启感。",
    },
    {
        "id": "jy_horizontal_open",
        "name": "水平门缝",
        "ffmpeg": "horzopen",
        "duration": 0.45,
        "style": "talking",
        "tags": ["talking", "遮罩"],
        "weight": 7,
        "desc": "水平从中央往上下方向裂开，适用于政策要点出场。",
    },
    {
        "id": "jy_water_ripple",
        "name": "水波纹",
        "ffmpeg": "hblur",
        "duration": 0.48,
        "style": "agri_promo",
        "tags": ["agri_promo", "自然", "水波"],
        "weight": 8,
        "desc": "水面泛起涟漪的推开动画，非常适合绿色农业、鱼塘画面。",
    },
    {
        "id": "jy_fade_in_out",
        "name": "淡入淡出",
        "ffmpeg": "fade",
        "duration": 0.50,
        "style": "agri_promo",
        "tags": ["agri_promo", "极简", "无干扰"],
        "weight": 9,
        "desc": "最经典的黑场淡入淡出，绝对的低干扰，保证信息传达。",
    },
    {
        "id": "jy_radial_wipe",
        "name": "径向扫抹",
        "ffmpeg": "radial",
        "duration": 0.42,
        "style": "commerce",
        "tags": ["commerce", "旋转"],
        "weight": 7,
        "desc": "时钟指针旋转扫抹，展示出色的动感，适合节奏带货。",
    },
    {
        "id": "jy_flip",
        "name": "旋转",
        "ffmpeg": "radial",
        "duration": 0.45,
        "style": "commerce",
        "tags": ["commerce", "3D"],
        "weight": 7,
        "desc": "3D翻转页面过渡，突出强烈的前后对比与状态转换。",
    },
    {
        "id": "jy_smooth_right",
        "name": "右轻滑",
        "ffmpeg": "smoothright",
        "duration": 0.40,
        "style": "talking",
        "tags": ["talking", "轻滑"],
        "weight": 9,
        "desc": "极其平滑舒适的向右滑抹，适合文理清晰的口播解说。",
    },
    {
        "id": "jy_horz_close",
        "name": "横向收缩",
        "ffmpeg": "horzclose",
        "duration": 0.48,
        "style": "ending",
        "tags": ["ending", "收尾"],
        "weight": 6,
        "desc": "画面水平横向合并，适合用于强调品牌或最后联系方式。",
    },
    {
        "id": "jy_vert_close",
        "name": "竖向收缩",
        "ffmpeg": "vertclose",
        "duration": 0.48,
        "style": "ending",
        "tags": ["ending", "收尾"],
        "weight": 6,
        "desc": "画面垂直合上，有电影谢幕的感觉，品牌露出首选。",
    },
    {
        "id": "jy_pixel_swap",
        "name": "随机像素",
        "ffmpeg": "fadegrays",
        "duration": 0.38,
        "style": "commerce",
        "tags": ["commerce", "随机粒子"],
        "weight": 6,
        "desc": "利用噪点块像素进行随机置换，短视频转场潮酷感十足。",
    },
    {
        "id": "jy_soft_dissolve",
        "name": "渐变溶解",
        "ffmpeg": "smoothup",
        "duration": 0.50,
        "style": "agri_promo",
        "tags": ["agri_promo", "自然"],
        "weight": 9,
        "desc": "高斯柔和溶解，适用于自然原生态农业片或唯美空镜头。",
    },
    # 20 New Transitions from user's Jianying screenshots (Total 50)
    {
        "id": "jy_square_flip",
        "name": "方形翻转",
        "ffmpeg": "squeezeh",
        "duration": 0.46,
        "style": "commerce",
        "tags": ["commerce", "3D"],
        "weight": 7,
        "desc": "画面以正方形网格翻转进入下一帧，商业味十足的翻转动画。",
    },
    {
        "id": "jy_cube_3d",
        "name": "双生魔方",
        "ffmpeg": "coverleft",
        "duration": 0.48,
        "style": "commerce",
        "tags": ["commerce", "3D", "空间感"],
        "weight": 8,
        "desc": "魔方立方体翻滚旋转，展示极强的立体空间转换。",
    },
    {
        "id": "jy_contrast_split",
        "name": "前后对比",
        "ffmpeg": "revealright",
        "duration": 0.45,
        "style": "talking",
        "tags": ["talking", "擦除", "对比"],
        "weight": 8,
        "desc": "左右对折切入，展示产品、作物或地块的前后状态对比。",
    },
    {
        "id": "jy_stretch_zoom",
        "name": "拉伸放大",
        "ffmpeg": "squeezev",
        "duration": 0.40,
        "style": "commerce",
        "tags": ["commerce", "拉伸"],
        "weight": 7,
        "desc": "画面边缘向中心拉伸变焦切入，动感和呼入感拉满。",
    },
    {
        "id": "jy_reverse_clock",
        "name": "指针倒转",
        "ffmpeg": "radial",
        "duration": 0.45,
        "style": "ending",
        "tags": ["ending", "时针"],
        "weight": 7,
        "desc": "像时针逆向扫抹，非常适合倒计时或历史回顾感镜头。",
    },
    {
        "id": "jy_cube_slide",
        "name": "立方体",
        "ffmpeg": "coverright",
        "duration": 0.46,
        "style": "commerce",
        "tags": ["commerce", "3D"],
        "weight": 8,
        "desc": "模拟 3D 立方体横向平移滚动，动感流畅，过渡鲜明。",
    },
    {
        "id": "jy_spatial_rotate",
        "name": "空间旋转",
        "ffmpeg": "diagtr",
        "duration": 0.48,
        "style": "commerce",
        "tags": ["commerce", "旋转", "常用"],
        "weight": 7,
        "desc": "画面顺时针旋转同时进行微距变焦淡入，炫酷抢眼。",
    },
    {
        "id": "jy_window_blinds_blinds",
        "name": "百叶窗轮翻",
        "ffmpeg": "hrslice",
        "duration": 0.42,
        "style": "talking",
        "tags": ["talking", "百叶窗"],
        "weight": 7,
        "desc": "经典百叶窗格栅翻转效果，多片横向扇面交替翻转亮场。",
    },
    {
        "id": "jy_squeeze_in",
        "name": "吸入",
        "ffmpeg": "rectcrop",
        "duration": 0.44,
        "style": "commerce",
        "tags": ["commerce", "收缩"],
        "weight": 8,
        "desc": "画面向视觉中心快速塌陷卷入，衔接过渡紧凑而有张力。",
    },
    {
        "id": "jy_shake_rotate",
        "name": "旋转震动",
        "ffmpeg": "fadefast",
        "duration": 0.45,
        "style": "commerce",
        "tags": ["commerce", "旋转", "震动"],
        "weight": 6,
        "desc": "急速旋转切换的同时伴随画面震颤，动感短视频专属。",
    },
    {
        "id": "jy_spiral_zoom",
        "name": "螺旋推进",
        "ffmpeg": "circlecrop",
        "duration": 0.42,
        "style": "commerce",
        "tags": ["commerce", "常用"],
        "weight": 7,
        "desc": "螺旋轨迹向内极速突进，极具视觉吸附感与深邃感。",
    },
    {
        "id": "jy_light_beam",
        "name": "光束",
        "ffmpeg": "fadewhite",
        "duration": 0.40,
        "style": "agri_promo",
        "tags": ["agri_promo", "闪白"],
        "weight": 8,
        "desc": "光束扫抹掠过画面的过曝淡入，轻快夺目，适合切环境。",
    },
    {
        "id": "jy_page_curl",
        "name": "翻页",
        "ffmpeg": "diagbl",
        "duration": 0.46,
        "style": "agri_promo",
        "tags": ["agri_promo", "纸质"],
        "weight": 7,
        "desc": "书本翻页折叠过渡，展现文化、故事或民俗农耕的叙事感。",
    },
    {
        "id": "jy_photo_slide",
        "name": "相片切换",
        "ffmpeg": "slideleft",
        "duration": 0.45,
        "style": "agri_promo",
        "tags": ["agri_promo", "画册"],
        "weight": 8,
        "desc": "像相册平铺划过般向左推移，适用于多地块图片流转。",
    },
    {
        "id": "jy_fast_zoom",
        "name": "极速推进",
        "ffmpeg": "fadefast",
        "duration": 0.35,
        "style": "commerce",
        "tags": ["commerce", "爆点"],
        "weight": 8,
        "desc": "极其快速的推进切片，卡点爆款带货视频的高频第一首选。",
    },
    {
        "id": "jy_blur_zoom",
        "name": "推镜虚化",
        "ffmpeg": "hblur",
        "duration": 0.44,
        "style": "talking",
        "tags": ["talking", "模糊"],
        "weight": 9,
        "desc": "画面快速推近的同时伴随轻微虚化模糊，舒适护眼。",
    },
    {
        "id": "jy_shape_switch",
        "name": "方圆切换",
        "ffmpeg": "wipetr",
        "duration": 0.48,
        "style": "ending",
        "tags": ["ending", "形状"],
        "weight": 6,
        "desc": "圆形转为方形的复合遮罩收缩，极富现代海报的排版设计感。",
    },
    {
        "id": "jy_large_dial",
        "name": "大圆盘",
        "ffmpeg": "radial",
        "duration": 0.45,
        "style": "agri_promo",
        "tags": ["agri_promo", "圆盘"],
        "weight": 7,
        "desc": "以大圆形转盘形式顺时针横扫整个画面，视野开阔利落。",
    },
    {
        "id": "jy_zoom_in_2",
        "name": "推近 II",
        "ffmpeg": "zoomin",
        "duration": 0.40,
        "style": "commerce",
        "tags": ["commerce", "推进"],
        "weight": 8,
        "desc": "双重拉近变焦重叠切入，比普通推进更富冲击力与力量感。",
    },
    {
        "id": "jy_zoom_out_2",
        "name": "推远 II",
        "ffmpeg": "distance",
        "duration": 0.40,
        "style": "commerce",
        "tags": ["commerce", "拉远"],
        "weight": 8,
        "desc": "双重拉远视角组合，常用于大规模农田地块的退场过渡。",
    },
]

SUPPORTED_XFADE_TRANSITIONS = {
    "fade", "wipeleft", "wiperight", "wipeup", "wipedown", "slideleft", "slideright", "slideup", "slidedown",
    "circlecrop", "rectcrop", "distance", "fadeblack", "fadewhite", "radial", "smoothleft", "smoothright",
    "smoothup", "smoothdown", "circleopen", "circleclose", "vertopen", "vertclose", "horzopen", "horzclose",
    "dissolve", "pixelize", "diagtl", "diagtr", "diagbl", "diagbr", "hlslice", "hrslice", "vuslice", "vdslice",
    "hblur", "fadegrays", "wipetl", "wipetr", "wipebl", "wipebr", "squeezeh", "squeezev", "zoomin", "fadefast",
    "fadeslow", "hlwind", "hrwind", "vuwind", "vdwind", "coverleft", "coverright", "coverup", "coverdown",
    "revealleft", "revealright", "revealup", "revealdown",
}

TRANSITION_CODE_ALIASES = {
    "zoomout": "distance",
    "ripple": "hblur",
    "rotatescalefade": "radial",
    "pixelswap": "fadegrays",
    "morph": "smoothup",
    "squareswire": "squeezeh",
    "cube": "coverleft",
    "directionalwipe": "revealright",
    "stretch": "squeezev",
    "polarfunction": "radial",
    "directionalwarp": "coverright",
    "swap": "diagtr",
    "windowblinds": "hrslice",
    "squeeze": "rectcrop",
    "shake": "fadefast",
    "pinwheel": "circlecrop",
    "undulatingburnout": "fadewhite",
    "invertedpagecurl": "diagbl",
    "moveleft": "slideleft",
    "fastswitch": "fadefast",
    "luminancemelt": "hblur",
    "crosshatch": "wipetr",
    "kaleidoscope": "radial",
    "zoomincircles": "zoomin",
    "simplezoom": "distance",
}


def normalize_transition_code(code, fallback="fade"):
    """Return a transition code supported by this machine's FFmpeg xfade filter."""
    raw = str(code or "").strip()
    normalized = raw.replace("_", "").lower()
    for supported in SUPPORTED_XFADE_TRANSITIONS:
        if supported.replace("_", "").lower() == normalized:
            return supported
    return TRANSITION_CODE_ALIASES.get(normalized, fallback)


def list_transitions(style=None):
    if not style or style == "all":
        return list(TRANSITION_LIBRARY)
    return [t for t in TRANSITION_LIBRARY if t.get("style") == style or style in t.get("tags", [])]


def pick_transition_codes(style="all", count=20):
    pool = list_transitions(style)
    if not pool:
        pool = TRANSITION_LIBRARY
    weighted = []
    for item in pool:
        weighted.extend([item] * max(1, int(item.get("weight", 1))))
    random.shuffle(weighted)
    codes = []
    for item in weighted:
        code = normalize_transition_code(item.get("ffmpeg", "fade"))
        if code not in codes:
            codes.append(code)
        if len(codes) >= count:
            break
    while len(codes) < count:
        codes.append(random.choice(pool).get("ffmpeg", "fade"))
    return codes


# ═══════════════════════════════════════════════════════════
# 2.5D 动态运镜系统（漫剧/短剧级电影感动态运镜）
# ═══════════════════════════════════════════════════════════

CAMERA_MOTIONS = [
    {
        "id": "slow_zoom_in",
        "name": "缓推 (Slow Zoom In)",
        "desc": "焦点向前聚焦推近，增强主体张力与细节关注，适合痛点或特写",
        "weight": 10,
        "style": "focus"
    },
    {
        "id": "slow_zoom_out",
        "name": "缓拉 (Slow Zoom Out)",
        "desc": "视角平滑向外拉开，宏观展现全景环境与全貌，适合成果展示",
        "weight": 9,
        "style": "reveal"
    },
    {
        "id": "pan_left",
        "name": "向左慢移 (Pan Left)",
        "desc": "镜头平稳向左横扫，展现空间延展性与广阔农田/设施",
        "weight": 8,
        "style": "scan"
    },
    {
        "id": "pan_right",
        "name": "向右慢移 (Pan Right)",
        "desc": "镜头平稳向右横扫，符合视觉阅读习惯，展现多主体对比",
        "weight": 8,
        "style": "scan"
    },
    {
        "id": "pan_up",
        "name": "向上平移 (Pan Up)",
        "desc": "镜头向上抬升，适合高大作物、大棚结构或天空空间打开",
        "weight": 6,
        "style": "elevation"
    },
    {
        "id": "pan_down",
        "name": "向下沉降 (Pan Down)",
        "desc": "镜头向下俯瞰下沉，适合聚焦土壤、根系或近景果实",
        "weight": 6,
        "style": "ground"
    },
]


def build_camera_motion_filter(motion_type: str, duration: float, fps: int = 30, width: int = 1080, height: int = 1920) -> str:
    """生成原生 FFmpeg zoompan 滤镜字符串，实现平滑稳定的 2.5D 运镜。"""
    m = str(motion_type or "slow_zoom_in").lower().strip()
    n_frames = max(1, int(duration * fps))
    
    # 针对 1080x1920 竖屏和 1920x1080 横屏的平滑计算
    if m == "slow_zoom_in":
        # 从 1.0 缓慢推到 1.15
        step = 0.15 / max(1, n_frames)
        return f"zoompan=z='min(zoom+{step:.5f},1.15)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={n_frames}:s={width}x{height}:fps={fps}"
    elif m == "slow_zoom_out":
        # 从 1.15 缓慢拉回到 1.0
        step = 0.15 / max(1, n_frames)
        return f"zoompan=z='if(lte(zoom,1.0),1.15,max(1.001,zoom-{step:.5f}))':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={n_frames}:s={width}x{height}:fps={fps}"
    elif m == "pan_left":
        # 放大 1.12x，x 坐标从右向左移
        return f"zoompan=z='1.12':x='if(lte(on,1),iw-iw/zoom,max(0,x-1.5))':y='ih/2-(ih/zoom/2)':d={n_frames}:s={width}x{height}:fps={fps}"
    elif m == "pan_right":
        # 放大 1.12x，x 坐标从左向右移
        return f"zoompan=z='1.12':x='if(lte(on,1),0,min(iw-iw/zoom,x+1.5))':y='ih/2-(ih/zoom/2)':d={n_frames}:s={width}x{height}:fps={fps}"
    elif m == "pan_up":
        # 放大 1.12x，y 坐标从下向上移
        return f"zoompan=z='1.12':x='iw/2-(iw/zoom/2)':y='if(lte(on,1),ih-ih/zoom,max(0,y-1.5))':d={n_frames}:s={width}x{height}:fps={fps}"
    elif m == "pan_down":
        # 放大 1.12x，y 坐标从上向下移
        return f"zoompan=z='1.12':x='iw/2-(iw/zoom/2)':y='if(lte(on,1),0,min(ih-ih/zoom,y+1.5))':d={n_frames}:s={width}x{height}:fps={fps}"
    else:
        # 默认温和缓推
        step = 0.12 / max(1, n_frames)
        return f"zoompan=z='min(zoom+{step:.5f},1.12)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={n_frames}:s={width}x{height}:fps={fps}"


def pick_camera_motion_sequence(count: int, start_with_hook: bool = True) -> list:
    """生成一组不重复、富于节奏变化的运镜组合计划。"""
    motions = []
    pool = ["slow_zoom_in", "slow_zoom_out", "pan_left", "pan_right", "pan_up", "pan_down"]
    
    # 黄金3秒首镜头默认强推近（Focus Hook）
    if start_with_hook and count > 0:
        motions.append("slow_zoom_in")
        count -= 1
        
    last = motions[0] if motions else None
    for _ in range(count):
        candidates = [m for m in pool if m != last]
        chosen = random.choice(candidates)
        motions.append(chosen)
        last = chosen
        
    return motions

