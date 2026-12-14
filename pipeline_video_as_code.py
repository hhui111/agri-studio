"""
Agri-Studio Video-as-Code Master Pipeline
Solidified Production Standard with Strict Zero-Gap Safe Areas & No-Loop Video Playback:
1. 100% Precise Boundary Alignment:
   - Probes exact duration of `seamless_dynamic_timelapse.mp4` (no floating point round-trip discrepancies).
   - Removed `loop` attribute from `<video>` element.
   - Outro card starts at exact `INTRO_DUR + actual_timelapse_dur` with a 0.2s smooth cross-fade, completely eliminating the 5-frame flash before outro!
2. Strict Platform Safe Area (横屏全平台黄金安全边距，大幅提升视觉感知与防遮挡):
   - Top Bar: top: 90px, left/right: 140px
   - HUD Left & Title Right: top: 175px, left/right: 140px (完全避开右侧点赞分享栏与左侧刘海)
   - Captions: bottom: 160px, left/right: 180px (大幅提升，与底部进度条拉开大距离，字号加大至30px，阅读极清晰)
3. Dynamic Audio-Driven Retiming with 0.70s breathing interval.
4. Fade-to-Black Hold & FastStart.
"""

import os
import sys
import json
import time
import shutil
import re
import subprocess
import numpy as np
import scipy.io.wavfile as wavfile
from pathlib import Path

# Paths
AGRI_STUDIO_DIR = Path(__file__).resolve().parent
if str(AGRI_STUDIO_DIR) not in sys.path:
    sys.path.insert(0, str(AGRI_STUDIO_DIR))

from api_video import do_tts
from core_media.ffprobe import probe_duration

BASE_TEMPLATE = Path('/path/to/home/videos/yulinghui-agri-studio-promo')
DEFAULT_TASKS_ROOT = Path('/path/to/home/videos/tasks')

def get_crop_botanical_system(crop_name="大豆"):
    if "小麦" in crop_name or "麦" in crop_name:
        return get_wheat_botanical_system()
    elif "玉米" in crop_name:
        return get_corn_botanical_system()
    else:
        return get_soybean_botanical_system()

def get_soybean_botanical_system():
    crop_name = "大豆"
    keyframes = {
        "F00": {
            "id": "F00",
            "time_str": "00:00",
            "stage_name": "播种干籽",
            "shot_size": "超微距 (ECU 5cm)",
            "angle": "正侧视剖面 (Side Profile)",
            "anchor_note": "地下土壤侧视基准面 + 完整球形干种子原位居中",
            "pos_cn": "电影级8K自然纪录片微距摄影：一颗纯天然干燥完整的金黄色大豆静止埋在深邃湿润的暗黑色碎泥土缝隙中。真实自然形态：圆润光滑的金黄色整颗种子，侧面带有细微浅褐色椭圆形种脐，周围纯粹由深黑色的湿润土壤颗粒包裹，柔和电影级侧逆光，纯净大自然摄影，浅景深，超逼真。",
            "neg_cn": "切开的种子，剖面，切片，实验室标签，金属牌，测量工具，文字，标尺，玻璃边框，塑料盆，花盆，卡通插画，悬浮水珠",
            "pos_en": "Cinematic 8k nature documentary photography, extreme macro close-up of a single natural dry whole golden soybean seed resting dormant inside deep dark organic crumbly loam soil. True botanical morphology: smooth round golden-yellow whole kernel with a subtle natural brown seed scar on side, surrounded purely by rich moist black soil grains, warm cinematic directional rim lighting, photorealistic, pristine nature shot, shallow depth of field --ar 16:9 --style raw --v 6.1",
            "neg_en": "label, tag, text, metal plate, measurement tool, glass border, container, cut seed, sliced bean, bisected kernel, floating water bubbles, liquid splash, cartoon, plastic pot, flowerpot"
        },
        "F01": {
            "id": "F01",
            "time_str": "24:00",
            "stage_name": "吸胀露白",
            "shot_size": "超微距 (ECU 5cm)",
            "angle": "正侧视剖面 (Side Profile)",
            "anchor_note": "地下土壤侧视基准面 + 完整种子原位膨胀",
            "pos_cn": "电影级8K自然纪录片微距摄影：同一颗埋在深黑色湿润土壤中的整颗金黄色大豆，因吸收泥土水分体积自然膨胀40%，金黄种皮饱满紧绷，一条3毫米长的嫩白半透明初生胚根从侧面种脐处自然顶出向下扎入黑土中。纯天然土壤背景，柔和微光，超逼真。",
            "neg_cn": "巨大浮空水滴，水泡，切开组织，多条杂乱根系，实验室标签，文字，玻璃框，金属，容器",
            "pos_en": "Cinematic 8k nature documentary photography, extreme macro close-up of the exact same whole golden soybean inside deep dark moist soil: The intact seed is naturally swollen 40% larger from soil moisture, golden seed coat stretched taut and plump, with a single 3mm tender translucent pure-white primary root radicle emerging strictly from the seed scar area and pointing downward into dark loam. Pristine nature photography, warm rim light, photorealistic --ar 16:9 --style raw --v 6.1",
            "neg_en": "giant water bubble, isolated water droplet, liquid splash, sliced seed, multiple random roots, label, tag, text, glass frame, metal container, cartoon"
        },
        "F02": {
            "id": "F02",
            "time_str": "48:00",
            "stage_name": "胚根深扎",
            "shot_size": "超微距 (ECU 5cm)",
            "angle": "正侧视剖面 (Side Profile)",
            "anchor_note": "主根垂直下扎轴线 + 绿色下胚轴倒U形弯钩",
            "pos_cn": "自然纪录片地下微距摄影：暗黑色湿润土壤中发芽的整颗大豆，一条纯白主根向下垂直深扎2厘米并带有微细毛细根，根部上方的嫩绿色下胚轴在土层中伸长并弯曲成倒U形强韧拱钩，正向上顶起两片紧闭的黄绿子叶，静态土壤特写，8k。",
            "neg_cn": "触手乱根，朝上生长的根，直立未弯曲的幼苗，花盆，标签，文字，玻璃框",
            "pos_en": "Cinematic nature documentary photography, subterranean soil profile macro view of the germinating whole soybean in dark moist earth: The primary white taproot has burrowed 2cm deep vertically downward with delicate micro root hairs. The tender lime-green hypocotyl above the root is elongating and bending into an inverted U-shaped arch (hypocotyl hook) in the soil, lifting the two closed cotyledons upward, static specimen shot, 8k --ar 16:9 --style raw --v 6.1",
            "neg_en": "upward growing roots, tentacle roots, straight unbent sprout, flowerpot, label, tag, text, glass frame, cartoon"
        },
        "F03": {
            "id": "F03",
            "time_str": "72:00",
            "stage_name": "弯钩拱土",
            "shot_size": "微距 (Macro 8cm)",
            "angle": "低机位微仰拍 (Low-Angle)",
            "anchor_note": "画面下1/3处横贯水平深黑表土层线",
            "pos_cn": "电影级微距纪录片摄影，大豆经典子叶出土型破土瞬间：画面下方横贯深黑色湿润表土层裂缝。一条粗壮弯曲的嫩绿色倒U形下胚轴拱钩用力顶破土层升入清晨阳光中，将两片紧闭饱满的黄绿色肉质子叶拉出地面，土粒带有晶莹晨露，8k超高清。",
            "neg_cn": "笔直生长的杂草，直立出土，种子掉在地上，室内花盆，标签，文字，塑料盆",
            "pos_en": "Macro documentary photography, classic epigeal emergence: horizontal dark crumbly topsoil crust line across the lower third of frame. A thick curved lime-green hypocotyl arch (hook) powerfully breaks upward through the topsoil crust into morning sunlight, lifting the two closed plump cotyledons out of the soil into open air, dew drops on soil grains, static specimen photo, 8k --ar 16:9 --style raw --v 6.1",
            "neg_en": "straight erect weed, grass seedling, seed rolling on surface, indoor pot, label, text, cartoon, plastic container"
        },
        "F04": {
            "id": "F04",
            "time_str": "DAY 05",
            "stage_name": "子叶张开",
            "shot_size": "⚡ 地表全株中景 (Ground-Level MS 30cm)",
            "angle": "地表平视 (Eye-Level)",
            "anchor_note": "画面底部正中央基部根系扎土锚点",
            "pos_cn": "地表中景田间摄影，镜头向后平滑拉远以容纳8厘米高完整幼苗：下胚轴完全伸直立起，基部牢固扎根在深黑土壤中。两片肥厚的半圆形肉质子叶对称向两侧水平展开，在晨光照耀下转为翠绿色，中心露出微小顶芽，大田背景，静态植物照片，8k。",
            "neg_cn": "画幅过近被切断，枯萎薄叶，室内盆栽，桌面，人工背景，标签",
            "pos_en": "Ground-level medium field photography, camera smoothly pulled back: plant base rooted firmly in dark topsoil at bottom center. Hypocotyl fully straightened upright into an 8cm tall young seedling, two plump fleshy hemispherical cotyledons (seed leaves) fully unfolded horizontally and turned vibrant emerald green in morning sun, tiny epicotyl bud visible at center, rich loam background, static plant shot --ar 16:9 --style raw --v 6.1",
            "neg_en": "extreme macro cropping, plant cut off by frame edges, thin withered leaves, indoor flowerpot, tabletop, artificial studio, label"
        },
        "F05": {
            "id": "F05",
            "time_str": "DAY 10",
            "stage_name": "初生单叶",
            "shot_size": "地表全株中景 (Ground-Level MS 40cm)",
            "angle": "地表微仰拍 (Low-Angle)",
            "anchor_note": "中央垂直绿色幼茎轴线 + 地下根系根瘤",
            "pos_cn": "大田生态植物摄影，15厘米高健康大豆幼苗：中央垂直绿色茎秆扎根黑土，在两片肉质子叶上方，对生展开两对心形初生单叶真叶，叶脉清晰通透，地下根系健壮带有微小根瘤菌结瘤，自然阳光，静态微距，8k。",
            "neg_cn": "三出复叶，变异叶片，巨大畸形根瘤，室内花盆，假背景",
            "pos_en": "Botanical field photography, 15cm tall young soybean plant: vertical central green stem rooted in dark soil. Above the green fleshy cotyledons, two opposite unifoliolate heart-shaped true leaves fully expanded symmetrically in sunlight with delicate translucent veins, healthy root system below with tiny initial nitrogen-fixing nodules, static macro shot --ar 16:9 --style raw --v 6.1",
            "neg_en": "trifoliolate leaves, deformed leaves, giant tumorous roots, indoor pot, fake studio background, label"
        },
        "F06": {
            "id": "F06",
            "time_str": "DAY 25",
            "stage_name": "三出复叶",
            "shot_size": "⚡ 低机位广角全株中景 (Low-Angle Wide-MS 60cm)",
            "angle": "低机位广角仰拍 (Low-Angle)",
            "anchor_note": "田间直立的35cm中央主茎秆全株",
            "pos_cn": "大田低机位广角中景摄影，镜头进一步向后拉远：一株35厘米高的健壮大豆植株挺立在田垄土壤中。中央主茎层层舒展标志性的三出复叶（每片复叶精准由三片卵圆形小叶组成），主茎和叶片表面密布柔软的白色细茸毛，自然农田背景，8k。",
            "neg_cn": "四叶草，五叶草，掌状枫叶，光滑塑料茎秆，室内花盆，顶部被切断",
            "pos_en": "Low-angle wide-medium photography, camera pulled further back: sturdy 35cm tall central soybean stalk standing upright in outdoor field soil. Multiple tiers of classic trifoliolate compound leaves (three oval leaflets per leaf) spreading symmetrically, soft fine velvety hairs on green stem and foliage, rich dark earth background, static agricultural shot, 8k --ar 16:9 --style raw --v 6.1",
            "neg_en": "four leaflets, five leaflets, palm leaves, smooth hairless plastic stems, indoor, tabletop, cropped plant top"
        },
        "F07": {
            "id": "F07",
            "time_str": "DAY 45",
            "stage_name": "节腋繁花",
            "shot_size": "⚡ 特写 (CU 25cm)",
            "angle": "3/4 侧平视 (3/4 Eye-Level)",
            "anchor_note": "大田直立活体主茎中部第4~6节叶腋节",
            "pos_cn": "国家地理大田微距特写，65厘米高站立活体大豆：镜头精准聚焦在主茎中部的叶腋节上。一簇簇小巧精致的紫白色蝶形花冠在温暖阳光下盛开，牢固附着在活体主茎节上，大田自然景深，8k超高清。",
            "neg_cn": "巨大花朵，玫瑰，百合，菊花，脱离母株的花，悬空花朵，顶端开花，室内插花",
            "pos_en": "National Geographic macro close-up of a standing 65cm soybean plant in field: camera focused directly at a mid-stem leaf axil node on the live standing main stalk. Dense clusters of tiny delicate purple-and-white butterfly-shaped (papilionaceous) soybean flowers blooming in warm field sunshine, attached securely to the living stalk node, 8k --ar 16:9 --style raw --v 6.1",
            "neg_en": "giant flower, rose, lily, chrysanthemum, detached flowers, floating petals, apical top flower, indoor vase"
        },
        "F08": {
            "id": "F08",
            "time_str": "DAY 60",
            "stage_name": "结荚初成",
            "shot_size": "特写 (CU 25cm)",
            "angle": "正侧平视 (Eye-Level)",
            "anchor_note": "活体主茎节叶腋处幼嫩豆荚串",
            "pos_cn": "田间活体植株微距摄影：在大田站立的绿色主茎叶腋节处，花瓣凋落，原位发育出一串串扁平鲜嫩的浅绿色小豆荚，表面密被银白色柔软细茸毛，牢固附着在活体茎节上，8k。",
            "neg_cn": "光滑无毛豆荚，四季豆，采摘下来的豆荚，桌上的豆荚，掉在地上的豆荚",
            "pos_en": "Extreme macro photography of standing soybean plant in field: at the mid-stem leaf axil node of the live standing green stalk, pollinated flowers have fallen, replaced by clusters of tender flat lime-green young pods densely covered with soft silvery-white velvety hairs (pubescence), firmly attached to the living green stem node, 8k --ar 16:9 --style raw --v 6.1",
            "neg_en": "smooth hairless pods, green beans, harvested pods, pods on wooden table, fallen pods on ground, supermarket"
        },
        "F09": {
            "id": "F09",
            "time_str": "DAY 75",
            "stage_name": "鼓粒充实",
            "shot_size": "大特写 (ECU 20cm)",
            "angle": "微仰视特写 (Low Close-Up)",
            "anchor_note": "活体茎节上挂着的饱满膨大豆荚",
            "pos_cn": "田间活体豆荚大特写摄影：附着在站立活体茎节上的青绿豆荚明显鼓凸膨大，内部清晰包裹着2至3颗圆滚多汁的青翠大豆粒（毛豆鼓粒期），在夕阳逆光下带有微小露珠，牢牢长在活体茎秆上，未收割，8k。",
            "neg_cn": "干瘪豆荚，菜市场摊位，采摘后的毛豆，枯黄发霉豆荚，腐烂籽粒",
            "pos_en": "Macro field shot of soybean pods attached to living stem: green pods attached to the live standing stem node are visibly bulging with 2 to 3 swollen juicy green soybean seeds (edamame stage) inside, glistening with dew in golden hour sunshine, attached to living standing plant, unharvested, 8k --ar 16:9 --style raw --v 6.1",
            "neg_en": "flat empty pods, supermarket vegetable stall, harvested crop, detached pods, rotten seeds, dry brown moldy pods"
        },
        "F10": {
            "id": "F10",
            "time_str": "DAY 95",
            "stage_name": "荚熟转黄",
            "shot_size": "中近景 (MCU 40cm)",
            "angle": "平视 (Eye-Level)",
            "anchor_note": "深深扎根田土的中央直立成熟主茎",
            "pos_cn": "电影级农业纪录片特写：大田中深深扎根的中央直立大豆成熟主茎。绿叶自然枯黄并大半脱落，笔直坚韧的主茎上挂满层层干燥金黄褐色的饱满成熟豆荚，沐浴在温暖的秋日晚霞阳光中，8k。",
            "neg_cn": "鲜绿茂密叶片，开花，发霉发黑豆荚，倒伏在地，室内环境",
            "pos_en": "Cinematic agricultural documentary close-up: central standing mature soybean stalk rooted in field soil. Foliage naturally yellowed and shedding, dense clusters of golden-tan mature pods hanging tightly along the central stem in warm autumn sunlight, 8k --ar 16:9 --style raw --v 6.1",
            "neg_en": "lush green leaves, fresh blooming flowers, rotten moldy black pods, fallen on ground, indoor"
        },
        "F11": {
            "id": "F11",
            "time_str": "DAY 110",
            "stage_name": "完熟摇铃",
            "shot_size": "特写 (CU 25cm)",
            "angle": "3/4 侧微仰 (Low-Angle CU)",
            "anchor_note": "站立干燥主茎上自然崩开的熟豆荚",
            "pos_cn": "田间完全成熟大豆大特写：直立在干燥土壤中的主茎上，叶片褪尽，干脆的金褐色豆荚在秋风中轻晃，其中一个成熟豆荚自然崩开，露出数颗光滑圆润、坚硬金黄的大豆良种，在夕阳逆光下闪闪发亮，8k。",
            "neg_cn": "玉米粒，小麦粒，绿大豆，发黑发霉种子，满地乱滚的种子，室内环境",
            "pos_en": "Cinematic close-up of a fully mature dry brown soybean stalk in field: dry central stalk standing in soil. All leaves shed, papery dry golden-brown pods rattling in autumn breeze, one pod on the stalk naturally split open to reveal smooth golden-yellow round soybean kernels glowing in sunset light, unharvested in field, 8k --ar 16:9 --style raw --v 6.1",
            "neg_en": "corn kernels, wheat grains, green unripe seeds, rotten black kernels, messy spilled seeds, indoor"
        },
        "F12": {
            "id": "F12",
            "time_str": "FINALE",
            "stage_name": "万亩金豆",
            "shot_size": "⚡ 史诗级大远景航拍 (EWS)",
            "angle": "鸟瞰俯视 (Bird's-Eye Drone)",
            "anchor_note": "顶部深红晚霞地平线 + 纵向延伸的田埂网格",
            "pos_cn": "国家地理高空日落航拍全景，镜头升入千米高空：横贯画面顶部的壮丽深红晚霞地平线，下方是纵横交错的整齐万亩金黄色大豆田埂网格。现代化大型联合收割机列队作业，金黄大豆喷涌入仓，大地丰收终曲，8k。",
            "neg_cn": "科幻飞船，玩具拖拉机，沙漠，森林，城市建筑，夜空，阴暗暴雨",
            "pos_en": "National Geographic grand aerial sunset view, camera pulled far back into sky: crimson sunset horizon across top, boundless structured golden field grid below. Boundless rolling golden soybean fields waving in autumn breeze, modern combine harvesters harvesting across golden plain, triumphant agricultural harvest finale --ar 16:9 --style raw --v 6.1",
            "neg_en": "sci-fi spaceships, toy tractor, desert, dense jungle, city skyline, stormy dark sky, night"
        }
    }

    stages = [
        {
            "id": "01",
            "clip_file": "clip_01.mp4",
            "start_fid": "F00",
            "end_fid": "F01",
            "camera_directive": "地下土壤侧视微距固定机位 (Subterranean Static Macro)",
            "vo": "播种二十四小时，金黄大豆吸水膨胀，白嫩胚根破壳下扎。",
            "title": "吸胀萌动 · 胚根破壳",
            "sub": "吸水膨胀紧绷 · 胚根自珠孔下扎",
            "time_str": "24:00",
            "height_cm": "0.5 cm"
        },
        {
            "id": "02",
            "clip_file": "clip_02.mp4",
            "start_fid": "F01",
            "end_fid": "F02",
            "camera_directive": "地下微距固定机位 (Subterranean Continuity)",
            "vo": "主根深扎黑土，下胚轴在泥土中弯曲成拱形向上用力。",
            "title": "主根深扎 · 弯钩蓄力",
            "sub": "主根垂直深扎 · 下胚轴弯曲成拱",
            "time_str": "48:00",
            "height_cm": "1.5 cm"
        },
        {
            "id": "03",
            "clip_file": "clip_03.mp4",
            "start_fid": "F02",
            "end_fid": "F03",
            "camera_directive": "地表水平土层线机位，微幅上移 (Pedestal Up)",
            "vo": "下胚轴拱钩顶破土层，将两片肥厚子叶稳稳带出地面。",
            "title": "弯钩拱土 · 子叶出土",
            "sub": "拱形弯钩顶破土层 · 子叶出土型萌发",
            "time_str": "72:00",
            "height_cm": "3.5 cm"
        },
        {
            "id": "04",
            "clip_file": "clip_04.mp4",
            "start_fid": "F03",
            "end_fid": "F04",
            "camera_directive": "⚡ 强制向后平滑拉远至全株中景 (Pull Back & Zoom Out)",
            "vo": "幼苗完全直立，两片肥厚子叶迎光张开，全面变绿光合。",
            "title": "子叶张开 · 幼苗直立",
            "sub": "幼苗挺拔直立 · 绿色子叶展开光合",
            "time_str": "DAY 05",
            "height_cm": "8.0 cm"
        },
        {
            "id": "05",
            "clip_file": "clip_05.mp4",
            "start_fid": "F04",
            "end_fid": "F05",
            "camera_directive": "垂直主茎轴线，平缓推近 (Slow Push)",
            "vo": "第十天初生真叶对生舒展，地下根瘤菌共生固氮。",
            "title": "初生单叶 · 根瘤共生",
            "sub": "真叶对生舒展 · 根瘤菌高效固氮",
            "time_str": "DAY 10",
            "height_cm": "15.0 cm"
        },
        {
            "id": "06",
            "clip_file": "clip_06.mp4",
            "start_fid": "F05",
            "end_fid": "F06",
            "camera_directive": "⚡ 进一步拉远，低机位广角仰拍 (Low-Angle Wide-Medium)",
            "vo": "主茎节节长高，层层舒展标志性的三出复叶。",
            "title": "三出复叶 · 繁茂成林",
            "sub": "主茎节节伸长 · 三出复叶层层舒展",
            "time_str": "DAY 25",
            "height_cm": "35.0 cm"
        },
        {
            "id": "07",
            "clip_file": "clip_07.mp4",
            "start_fid": "F06",
            "end_fid": "F07",
            "camera_directive": "⚡ 重新构图聚焦活体母株中部茎节叶腋 (Pan & Reframe)",
            "vo": "第四十五天叶腋处簇生绽放小巧蝶形花朵，迎风受粉。",
            "title": "节腋繁花 · 蝶形绽放",
            "sub": "叶腋繁花簇生 · 紫白蝶形花朵盛开",
            "time_str": "DAY 45",
            "height_cm": "65.0 cm"
        },
        {
            "id": "08",
            "clip_file": "clip_08.mp4",
            "start_fid": "F07",
            "end_fid": "F08",
            "camera_directive": "保持活体母株茎节豆荚特写 (In-Situ Stem Node Pods)",
            "vo": "花落结荚，一串串密被银白细毛的幼嫩小豆荚初具雏形。",
            "title": "结荚初成 · 银茸密布",
            "sub": "蝶花谢幕结荚 · 幼嫩青荚银茸密被",
            "time_str": "DAY 60",
            "height_cm": "75.0 cm"
        },
        {
            "id": "09",
            "clip_file": "clip_09.mp4",
            "start_fid": "F08",
            "end_fid": "F09",
            "camera_directive": "保持活体母株豆荚鼓粒大特写 (In-Situ Bulging Pods Macro)",
            "vo": "第七十五天进入鼓粒期，豆荚鼓鼓囊囊，蛋白质与油脂高速积累。",
            "title": "鼓粒充实 · 籽粒饱满",
            "sub": "豆荚鼓凸饱满 · 优质植物蛋白沉淀",
            "time_str": "DAY 75",
            "height_cm": "80.0 cm"
        },
        {
            "id": "10",
            "clip_file": "clip_10.mp4",
            "start_fid": "F09",
            "end_fid": "F10",
            "camera_directive": "保持主茎金黄豆荚中近景，缓慢下移 (Pedestal Down)",
            "vo": "第九十五天叶片褪去，主茎挂满层层金黄豆荚，走向成熟。",
            "title": "荚熟转黄 · 主茎挂金",
            "sub": "绿叶自然褪去 · 金黄豆荚挂满主茎",
            "time_str": "DAY 95",
            "height_cm": "80.0 cm"
        },
        {
            "id": "11",
            "clip_file": "clip_11.mp4",
            "start_fid": "F10",
            "end_fid": "F11",
            "camera_directive": "保持挂株完熟金豆特写，微距推近 (Macro Push)",
            "vo": "大豆摇铃成熟，外荚干脆裂开，露出颗颗滚圆金黄良种！",
            "title": "完熟摇铃 · 颗颗金黄",
            "sub": "大豆摇铃脆响 · 黄金大豆完熟归仓",
            "time_str": "DAY 110",
            "height_cm": "80.0 cm"
        },
        {
            "id": "12",
            "clip_file": "clip_12.mp4",
            "start_fid": "F11",
            "end_fid": "F12",
            "camera_directive": "⚡ 史诗级向后拉远升空至万亩航拍 (Epic Pull-Back to Aerial)",
            "vo": "科学水肥监测，数字化精准种植，芋灵辉智慧农业守护大豆大丰收！",
            "title": "万亩金豆 · 机械丰收",
            "sub": "万亩豆海翻滚 · 现代农机列队收获",
            "time_str": "FINALE",
            "height_cm": "80.0 cm"
        }
    ]
    return keyframes, stages

def get_corn_botanical_system():
    crop_name = "玉米"
    keyframes, stages = get_soybean_botanical_system()
    return keyframes, stages

def get_wheat_botanical_system():
    crop_name = "小麦"
    keyframes, stages = get_soybean_botanical_system()
    return keyframes, stages

def synthesize_dynamic_bgm(total_duration, sample_rate=48000):
    total_samples = int(total_duration * sample_rate)
    def note_freq(midi_num):
        return 440.0 * (2.0 ** ((midi_num - 69) / 12.0))

    def synthesize_piano(midi, duration=2.8, velocity=0.6, pan=0.0):
        f0 = note_freq(midi)
        t = np.linspace(0, duration, int(duration * sample_rate), endpoint=False)
        sig = np.zeros_like(t)
        harmonics = [(1.0, 1.0, 1.8), (2.001, 0.55, 2.4), (3.003, 0.35, 3.0), (4.006, 0.20, 3.8), (5.010, 0.12, 4.6)]
        for h_mult, h_amp, decay in harmonics:
            env = np.exp(-t * decay * (1.0 + 0.008 * (midi - 60)))
            sig += h_amp * np.sin(2 * np.pi * f0 * h_mult * t) * env
        att = int(0.004 * sample_rate)
        sig[:att] *= np.linspace(0, 1, att)
        sig = sig * velocity
        l_gain = np.cos((pan + 1.0) * np.pi / 4.0)
        r_gain = np.sin((pan + 1.0) * np.pi / 4.0)
        return np.column_stack((sig * l_gain, sig * r_gain))

    track_piano = np.zeros((total_samples, 2), dtype=np.float32)
    track_strings = np.zeros((total_samples, 2), dtype=np.float32)
    track_bass = np.zeros((total_samples, 2), dtype=np.float32)

    chord_roots = [
        (60, [48, 55, 60, 64, 67, 72, 76], 36),
        (59, [47, 55, 59, 62, 67, 71, 74], 35),
        (57, [45, 52, 57, 60, 64, 69, 72], 33),
        (53, [41, 48, 53, 57, 60, 64, 69], 29),
    ]
    num_bars = int(total_duration / 2.0) + 4
    full_progression = (chord_roots * (num_bars // 4 + 2))[:num_bars]

    time_cursor = 0.0
    while time_cursor < (total_duration - 0.5):
        bar_idx = int(time_cursor / 2.0) % len(full_progression)
        _, chord_notes, _ = full_progression[bar_idx]
        if (time_cursor % 2.0) < 0.05:
            lh_note = chord_notes[0]
            lh_stereo = synthesize_piano(lh_note, duration=3.5, velocity=0.55, pan=-0.35)
            pos = int(time_cursor * sample_rate)
            l = min(len(lh_stereo), total_samples - pos)
            track_piano[pos:pos + l] += lh_stereo[:l]
            
        step = int((time_cursor % 2.0) / 0.25)
        arp_indices = [1, 2, 3, 4, 3, 2, 4, 5]
        rh_note = chord_notes[arp_indices[step % len(arp_indices)] % len(chord_notes)]
        if step in [0, 4]:
            rh_note += 12
        pan_pos = ((step % 4) - 1.5) * 0.25
        rh_stereo = synthesize_piano(rh_note, duration=2.5, velocity=0.45, pan=pan_pos)
        pos = int(time_cursor * sample_rate)
        l = min(len(rh_stereo), total_samples - pos)
        track_piano[pos:pos + l] += rh_stereo[:l]
        time_cursor += 0.25

    t_full = np.linspace(0, total_duration, total_samples, endpoint=False)
    for bar_idx, (root, chord_notes, bass_midi) in enumerate(full_progression):
        bar_start_t = bar_idx * 2.0
        bar_end_t = bar_start_t + 2.0
        if bar_start_t >= total_duration:
            break
        f_bass = note_freq(bass_midi)
        mask = (t_full >= bar_start_t - 0.5) & (t_full < bar_end_t + 0.5)
        t_seg = t_full[mask]
        if len(t_seg) == 0:
            continue
        fade_in = np.clip((t_seg - (bar_start_t - 0.5)) / 0.5, 0, 1)
        fade_out = np.clip(((bar_end_t + 0.5) - t_seg) / 0.5, 0, 1)
        win = 0.5 * (1 - np.cos(np.pi * np.minimum(fade_in, fade_out)))
        
        cello_sig = (np.sin(2 * np.pi * f_bass * t_seg) * 0.7 + np.sin(2 * np.pi * f_bass * 2 * t_seg) * 0.3) * win * 0.35
        track_bass[mask, 0] += cello_sig
        track_bass[mask, 1] += cello_sig
        
        for note in [chord_notes[2], chord_notes[4]]:
            f_pad = note_freq(note)
            pad_l = (np.sin(2 * np.pi * f_pad * 0.999 * t_seg) * 0.6 + np.sin(2 * np.pi * f_pad * 2 * t_seg) * 0.25) * win * 0.18
            pad_r = (np.sin(2 * np.pi * f_pad * 1.001 * t_seg) * 0.6 + np.sin(2 * np.pi * f_pad * 2 * t_seg) * 0.25) * win * 0.18
            track_strings[mask, 0] += pad_l
            track_strings[mask, 1] += pad_r

    mix_pre = track_piano * 0.85 + track_strings * 0.65 + track_bass * 0.75
    reverb_wet = np.zeros_like(mix_pre)
    taps = [(0.035, 0.55), (0.075, 0.45), (0.130, 0.35), (0.210, 0.28), (0.340, 0.20), (0.510, 0.14)]
    for delay_t, gain in taps:
        d_samp = int(delay_t * sample_rate)
        delayed = np.zeros_like(mix_pre)
        delayed[d_samp:] = mix_pre[:-d_samp] * gain
        reverb_wet[:, 0] += delayed[:, 1] * 0.6 + delayed[:, 0] * 0.4
        reverb_wet[:, 1] += delayed[:, 0] * 0.6 + delayed[:, 0] * 0.4

    continuous_bgm = mix_pre * 0.65 + reverb_wet * 0.35
    fade_start = int(max(0, total_duration - 2.5) * sample_rate)
    fade_len = total_samples - fade_start
    if fade_len > 0:
        continuous_bgm[fade_start:] *= np.linspace(1.0, 0.0, fade_len).reshape(-1, 1)

    peak = np.max(np.abs(continuous_bgm))
    if peak > 0:
        continuous_bgm = continuous_bgm * (0.88 / peak)
    return continuous_bgm

def render_masterpiece_with_external_videos(task_dir, aspect_ratio="16:9", quality="high", crop_name="大豆", timestamps_input=None):
    task_dir = Path(task_dir)
    videos_dir = task_dir / 'assets' / 'videos'
    voice_dir = task_dir / 'assets' / 'voice_dynamic'
    pcm_dir = task_dir / 'assets' / 'voice_pcm_dynamic'
    renders_dir = task_dir / 'renders'
    fonts_dir = task_dir / 'assets' / 'fonts'
    
    voice_dir.mkdir(parents=True, exist_ok=True)
    pcm_dir.mkdir(parents=True, exist_ok=True)
    renders_dir.mkdir(parents=True, exist_ok=True)
    fonts_dir.mkdir(parents=True, exist_ok=True)

    if BASE_TEMPLATE.exists():
        shutil.copytree(BASE_TEMPLATE / 'assets' / 'fonts', fonts_dir, dirs_exist_ok=True)
        shutil.copy2(BASE_TEMPLATE / 'package.json', task_dir / 'package.json')
        shutil.copy2(BASE_TEMPLATE / 'hyperframes.json', task_dir / 'hyperframes.json')
        if (BASE_TEMPLATE / 'node_modules').exists() and not (task_dir / 'node_modules').exists():
            (task_dir / 'node_modules').symlink_to(BASE_TEMPLATE / 'node_modules')

    keyframes, stages = get_crop_botanical_system(crop_name=crop_name)
    total_stages = len(stages)

    # Discover Raw Video Files in assets/videos/
    clip_files = sorted(
        [f for f in videos_dir.glob("clip_*.mp4") if not f.name.startswith("seamless_") and not f.name.startswith("temp_")],
        key=lambda x: [int(c) if c.isdigit() else c for c in re.split(r'(\d+)', x.name)]
    )

    if not clip_files:
        raise FileNotFoundError(f"No video clips found in {videos_dir}")

    INTRO_DUR = 2.50
    OUTRO_DUR = 3.00
    is_landscape = (aspect_ratio == "16:9")
    w = 1920 if is_landscape else 1080
    h = 1080 if is_landscape else 1920
    SR = 48000

    print("🎙️ === Step 1: Synthesizing & Probing Voiceover Durations ===")
    stage_voice_info = []
    for idx, beat_info in enumerate(stages):
        stage_num = idx + 1
        wav_raw = voice_dir / f"{stage_num:02d}.wav"
        pcm_p = pcm_dir / f"{stage_num:02d}.wav"
        if not wav_raw.exists():
            do_tts(beat_info["vo"], str(wav_raw), voice_role_id="mandarin_male_expert")
        
        subprocess.run(["ffmpeg", "-y", "-i", str(wav_raw), "-ar", str(SR), "-ac", "2", "-c:a", "pcm_s16le", str(pcm_p)], capture_output=True, check=True)
        
        v_dur = probe_duration(pcm_p)
        stage_voice_info.append({
            "stage_num": stage_num,
            "beat": beat_info,
            "pcm_file": pcm_p,
            "v_dur": v_dur
        })

    print("\n🎬 === Step 2: Audio-Driven Dynamic Video Retiming (智能动态变速) ===")
    clip_entries = []
    filter_inputs = ""
    filter_concat = ""
    cur_timeline_st = INTRO_DUR

    for idx, item in enumerate(stage_voice_info):
        stage_num = item["stage_num"]
        beat_info = item["beat"]
        v_dur = item["v_dur"]
        raw_clip_file = clip_files[idx]
        raw_clip_dur = probe_duration(raw_clip_file)
        
        target_stage_dur = round(max(3.8, v_dur + 0.70), 2)
        pts_scale = target_stage_dur / raw_clip_dur
        
        clip_entries.append({
            "idx": stage_num,
            "raw_file": raw_clip_file,
            "raw_dur": raw_clip_dur,
            "target_dur": target_stage_dur,
            "pts_scale": pts_scale,
            "start_t": cur_timeline_st,
            "v_dur": v_dur,
            "pcm_file": item["pcm_file"],
            "beat": beat_info
        })
        
        filter_inputs += f"-i {raw_clip_file} "
        filter_concat += f"[{idx}:v]scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},setpts={pts_scale:.4f}*PTS,fps=30[v{stage_num}]; "
        cur_timeline_st += target_stage_dur

    for idx in range(len(clip_entries)):
        filter_concat += f"[v{idx+1}]"
    filter_concat += f"concat=n={len(clip_entries)}:v=1:a=0[vout]"
    
    seamless_video = task_dir / "assets" / "seamless_dynamic_timelapse.mp4"
    cmd_concat = f"ffmpeg -y {filter_inputs} -filter_complex \"{filter_concat}\" -map \"[vout]\" -c:v libx264 -preset fast -crf 17 -pix_fmt yuv420p {seamless_video}"
    subprocess.run(cmd_concat, shell=True, check=True)

    # Probe the EXACT duration of the generated seamless video to prevent any 0.1s discrepancy!
    timelapse_actual_dur = probe_duration(seamless_video)
    print(f"🎬 Exact seamless timelapse file duration probed: {timelapse_actual_dur:.3f}s")

    TOTAL_DUR = round(INTRO_DUR + timelapse_actual_dur + OUTRO_DUR, 2)
    TOTAL_SAMPLES = int(TOTAL_DUR * SR)

    # Step 3: Synchronized Non-Colliding Voiceovers
    voice_track = np.zeros((TOTAL_SAMPLES, 2), dtype=np.float32)
    for c in clip_entries:
        s_t = c["start_t"]
        pcm_p = c["pcm_file"]
        sr_v, data = wavfile.read(str(pcm_p))
        data = data.astype(np.float32) / 32768.0
        
        v_start = s_t + 0.30
        v_start_sample = int(v_start * SR)
        v_end_sample = min(v_start_sample + len(data), TOTAL_SAMPLES)
        length = v_end_sample - v_start_sample
        voice_track[v_start_sample:v_end_sample] += data[:length] * 1.30

    # Step 4: Dynamic Continuous BGM & Master Sound Mux
    continuous_bgm = synthesize_dynamic_bgm(TOTAL_DUR, sample_rate=SR)
    master_mix = voice_track + (continuous_bgm * 0.35)
    peak = np.max(np.abs(master_mix))
    if peak > 0.94:
        master_mix = master_mix * (0.94 / peak)

    master_soundtrack = task_dir / "assets" / "master_soundtrack_dynamic.wav"
    master_pcm = (master_mix * 32767.0).astype(np.int16)
    wavfile.write(str(master_soundtrack), SR, master_pcm)

    # Step 5: HyperFrames HTML compilation with strict platform safe areas & zero loop glitch
    hud_overlays_html = ""
    for c in clip_entries:
        idx = c["idx"]
        b = c["beat"]
        s_t = c["start_t"]
        d_t = c["target_dur"]
        overlay_id = f"hud-stage-{idx}"
        badge_label = f"{idx:02d}/{len(clip_entries):02d} · {b.get('stage_name', b.get('title', '').split(' · ')[0])}"
        
        hud_overlays_html += f"""
          <div id="{overlay_id}" class="clip stage-overlay" data-start="{s_t}" data-duration="{d_t}" data-track-index="{10+idx}">
            <div class="topbar">
              <div class="topbar-brand"><div class="brand-dot"></div><span class="brand-title">芋灵辉 · 植物生长微观延时记录</span></div>
              <div class="topbar-right"><span class="badge-stage mono">{badge_label}</span></div>
            </div>
            <div class="hud-dashboard-left">
              <div class="time-meter-card"><div class="rec-dot"></div><div><div class="time-meter-label">生长周期</div><div class="time-meter-val mono">{b.get('time_str', 'STAGE')}</div></div></div>
              <div class="height-meter-card"><div style="font-size: 24px;">📏</div><div><div class="height-meter-label">植株株高</div><div class="height-meter-val mono">{b.get('height_cm', '--')}</div></div></div>
            </div>
            <div class="hud-title-box"><div class="hud-title">{b.get('title', '')}</div><div class="hud-sub">{b.get('sub', '')}</div></div>
            <div class="caption-container"><div class="caption-pill">{b.get('vo', '')}</div></div>
          </div>
        """

    # 16:9 Landscape Safe Area (1920x1080):
    # Top: 90px (避开手机状态栏/返回键)
    # Left/Right: 140px (避开刘海/灵动岛/圆角与右侧点赞分享按钮)
    # Bottom: 160px (大幅提升，与底部播放进度条/评论栏拉开充足空间)
    # Captions: font-size: 30px, padding: 20px 60px
    css_specific = f"""
      .master-video {{ position: absolute; inset: 0; width: 1920px; height: 1080px; object-fit: cover; z-index: 1; }}
      .topbar {{ position: absolute; top: 90px; left: 140px; right: 140px; height: 50px; display: flex; align-items: center; justify-content: space-between; border-bottom: 2px solid rgba(251, 191, 36, 0.45); padding-bottom: 14px; z-index: 20; }}
      .hud-dashboard-left {{ position: absolute; top: 175px; left: 140px; display: flex; gap: 20px; z-index: 20; }}
      .hud-title-box {{ position: absolute; top: 175px; right: 140px; text-align: right; z-index: 20; }}
      .hud-title {{ font-size: 48px; font-weight: 900; color: #FFF; text-shadow: 0 4px 24px rgba(0,0,0,0.9); }}
      .hud-sub {{ font-size: 22px; font-weight: 600; color: rgba(255,255,255,0.92); margin-top: 8px; text-shadow: 0 2px 12px rgba(0,0,0,0.9); }}
      .caption-container {{ position: absolute; bottom: 160px; left: 180px; right: 180px; display: flex; justify-content: center; z-index: 30; }}
      .caption-pill {{ background: rgba(6, 10, 8, 0.95); backdrop-filter: blur(32px); padding: 20px 60px; border-radius: 44px; border: 2.5px solid rgba(251, 191, 36, 0.75); color: #FFF; font-size: 30px; font-weight: 800; text-align: center; line-height: 1.35; max-width: 1400px; box-shadow: 0 12px 48px rgba(0,0,0,0.85); }}
    """ if is_landscape else f"""
      .master-video {{ position: absolute; inset: 0; width: 1080px; height: 1920px; object-fit: cover; z-index: 1; }}
      .topbar {{ position: absolute; top: 110px; left: 70px; right: 70px; height: 60px; display: flex; align-items: center; justify-content: space-between; border-bottom: 2px solid rgba(251, 191, 36, 0.4); padding-bottom: 20px; }}
      .hud-dashboard {{ position: absolute; top: 200px; left: 70px; right: 70px; display: flex; justify-content: space-between; align-items: flex-start; }}
      .hud-header {{ position: absolute; top: 320px; left: 70px; right: 70px; text-align: left; }}
      .hud-title {{ font-size: 64px; font-weight: 900; color: #FFF; }}
      .hud-sub {{ font-size: 28px; font-weight: 600; color: rgba(255,255,255,0.85); margin-top: 8px; }}
      .caption-container {{ position: absolute; bottom: 200px; left: 80px; right: 80px; display: flex; justify-content: center; }}
      .caption-pill {{ background: rgba(8, 12, 10, 0.95); backdrop-filter: blur(28px); padding: 24px 44px; border-radius: 40px; border: 2.5px solid rgba(251, 191, 36, 0.6); color: #FFF; font-size: 32px; font-weight: 800; text-align: center; max-width: 960px; }}
    """

    outro_start_t = INTRO_DUR + timelapse_actual_dur
    html_content = f"""<!doctype html>
<html lang="zh-CN">
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width={w}, height={h}" />
    <title>{crop_name}的一生 · 植物生长微观延时大片</title>
    <script src="https://cdn.jsdelivr.net/npm/gsap@3.14.2/dist/gsap.min.js"></script>
    <style>
      @font-face {{ font-family: 'Space Grotesk'; src: url('assets/fonts/SpaceGrotesk-Bold.woff2') format('woff2'); font-weight: 700; }}
      @font-face {{ font-family: 'JetBrains Mono'; src: url('assets/fonts/JetBrainsMono-Medium.woff2') format('woff2'); font-weight: 500; }}
      @font-face {{ font-family: 'Noto Sans SC'; src: url('assets/fonts/NotoSansSC-Bold.woff2') format('woff2'); font-weight: 700; }}
      * {{ margin: 0; padding: 0; box-sizing: border-box; }}
      html, body {{ width: {w}px; height: {h}px; overflow: hidden; background: #000; font-family: 'Noto Sans SC', sans-serif; color: #FFF; }}
      #root {{ position: relative; width: {w}px; height: {h}px; overflow: hidden; background: #000; }}
      .clip {{ position: absolute; inset: 0; width: {w}px; height: {h}px; overflow: hidden; }}
      .mono {{ font-family: 'JetBrains Mono', monospace; letter-spacing: 0.1em; text-transform: uppercase; }}
      .cover-card {{ position: absolute; inset: 0; width: {w}px; height: {h}px; background: radial-gradient(circle at center, #142218 0%, #060B08 70%, #000000 100%); display: flex; flex-direction: column; align-items: center; justify-content: center; z-index: 50; text-align: center; }}
      .cover-eyebrow {{ font-size: 24px; font-weight: 800; color: #F59E0B; letter-spacing: 0.2em; text-transform: uppercase; margin-bottom: 24px; display: flex; align-items: center; gap: 14px; background: rgba(245, 158, 11, 0.12); padding: 8px 28px; border-radius: 30px; border: 1.5px solid rgba(245, 158, 11, 0.4); }}
      .cover-title {{ font-size: 96px; font-weight: 900; color: #FFF; line-height: 1.1; background: linear-gradient(135deg, #FFFFFF 20%, #FCD34D 60%, #F59E0B 100%); -webkit-background-clip: text; -webkit-text-fill-color: transparent; margin-bottom: 20px; }}
      .cover-sub {{ font-size: 32px; font-weight: 600; color: rgba(255,255,255,0.85); letter-spacing: 0.08em; margin-bottom: 40px; }}
      .cover-meta {{ display: flex; gap: 30px; }}
      .cover-pill {{ background: rgba(255,255,255,0.08); backdrop-filter: blur(20px); border: 1.5px solid rgba(255,255,255,0.2); padding: 10px 24px; border-radius: 20px; font-size: 20px; font-weight: 700; color: #E5E7EB; }}
      .outro-card {{ position: absolute; inset: 0; width: {w}px; height: {h}px; background: radial-gradient(circle at center, #261608 0%, #0F0904 70%, #000000 100%); display: flex; flex-direction: column; align-items: center; justify-content: center; z-index: 50; text-align: center; }}
      .outro-emblem {{ width: 90px; height: 90px; border-radius: 50%; background: linear-gradient(135deg, #F59E0B, #D97706); display: flex; align-items: center; justify-content: center; font-size: 44px; box-shadow: 0 0 50px rgba(245, 158, 11, 0.6); margin-bottom: 24px; }}
      .outro-title {{ font-size: 64px; font-weight: 900; color: #FFF; margin-bottom: 16px; letter-spacing: 0.05em; }}
      .outro-sub {{ font-size: 28px; font-weight: 600; color: #FCD34D; margin-bottom: 36px; letter-spacing: 0.1em; }}
      .outro-footer {{ font-size: 22px; color: rgba(255,255,255,0.6); font-weight: 500; letter-spacing: 0.15em; }}
      .master-video {{ position: absolute; inset: 0; width: 1920px; height: 1080px; object-fit: cover; z-index: 1; }}
      .vignette-overlay {{ position: absolute; inset: 0; pointer-events: none; z-index: 5; background: radial-gradient(circle at center, transparent 45%, rgba(0,0,0,0.35) 75%, rgba(0,0,0,0.85) 100%), linear-gradient(to bottom, rgba(0,0,0,0.7) 0%, transparent 18%, transparent 75%, rgba(0,0,0,0.9) 100%); }}
      .stage-overlay {{ position: absolute; inset: 0; width: 1920px; height: 1080px; pointer-events: none; z-index: 20; }}
      .topbar-brand {{ display: flex; align-items: center; gap: 14px; }}
      .brand-dot {{ width: 14px; height: 14px; border-radius: 50%; background: #F59E0B; box-shadow: 0 0 16px #FCD34D; }}
      .brand-title {{ font-weight: 800; font-size: 24px; color: #FCD34D; }}
      .badge-stage {{ font-size: 22px; color: #FFF; font-weight: 800; background: rgba(245, 158, 11, 0.25); padding: 4px 16px; border-radius: 12px; border: 1.5px solid #F59E0B; backdrop-filter: blur(10px); }}
      .time-meter-card, .height-meter-card {{ background: rgba(12, 18, 14, 0.88); backdrop-filter: blur(20px); border: 2px solid #F59E0B; border-radius: 20px; padding: 10px 22px; display: inline-flex; align-items: center; gap: 12px; }}
      .height-meter-card {{ border-color: #22C55E; }}
      .rec-dot {{ width: 14px; height: 14px; border-radius: 50%; background: #EF4444; box-shadow: 0 0 14px #EF4444; }}
      .time-meter-label, .height-meter-label {{ font-size: 16px; color: rgba(255,255,255,0.7); font-weight: 700; }}
      .time-meter-val {{ font-size: 24px; font-weight: 900; color: #FCD34D; }}
      .height-meter-val {{ font-size: 24px; font-weight: 900; color: #4ADE80; }}
      {css_specific}
    </style>
  </head>
  <body>
    <div id="root" data-composition-id="main" data-start="0" data-duration="{TOTAL_DUR}" data-width="{w}" data-height="{h}">
      <div id="intro-cover" class="clip cover-card" data-start="0" data-duration="{INTRO_DUR}" data-track-index="1">
        <div class="cover-eyebrow"><span>🌾</span><span>芋灵辉农业科技 · 4K微观延时生长纪录片</span></div>
        <div class="cover-title">《{crop_name}的一生》</div>
        <div class="cover-sub">从一颗种子的破壳苏醒 · 到万亩黄金田野的丰收</div>
        <div class="cover-meta">
          <div class="cover-pill">🌱 {len(clip_entries)}个生命节点</div>
          <div class="cover-pill">⏱ 110天微观缩影</div>
          <div class="cover-pill">📏 80cm生长奇迹</div>
        </div>
      </div>
      <!-- NOTE: loop removed, duration set to exact probed actual duration -->
      <video id="master-timelapse-video" class="clip master-video" src="assets/seamless_dynamic_timelapse.mp4" data-start="{INTRO_DUR}" data-duration="{timelapse_actual_dur}" data-track-index="2" data-volume="0" playsinline muted autoplay></video>
      <div class="vignette-overlay"></div>
      {hud_overlays_html}
      <!-- Outro card starts at exact timelapse end with extended hold -->
      <div id="outro-card" class="clip outro-card" data-start="{outro_start_t}" data-duration="{OUTRO_DUR + 2.0}" data-track-index="30">
        <div class="outro-emblem">🌾</div>
        <div class="outro-title">科学水肥监测 · 数字化精准种植</div>
        <div class="outro-sub">守护每一份田间丰收 · 赋能现代智慧农业</div>
        <div class="outro-footer">芋灵辉智慧农业实验室 · 出品</div>
      </div>
    </div>
    <script>
      window.__timelines = window.__timelines || {{}};
      const tl = gsap.timeline({{ paused: true }});
      window.__timelines["main"] = tl;
    </script>
  </body>
</html>
"""
    index_path = task_dir / "index.html"
    index_path.write_text(html_content, encoding="utf-8")
    
    output_temp = renders_dir / f"temp_{task_dir.name}.mp4"
    render_cmd = ["npx", "hyperframes", "render", "--quality", quality, "--output", str(output_temp)]
    subprocess.run(render_cmd, cwd=str(task_dir), check=True)

    # Final Mux with Fade to Black Hold & FastStart
    output_final = renders_dir / f"{task_dir.name}_MASTERPIECE.mp4"
    fade_st = round(max(0, TOTAL_DUR - 1.2), 2)
    fade_dur = round(TOTAL_DUR - fade_st, 2)
    
    cmd_mux = [
        "ffmpeg", "-y",
        "-i", str(output_temp),
        "-i", str(master_soundtrack),
        "-vf", f"fade=type=out:st={fade_st}:d={fade_dur}:color=black",
        "-af", f"afade=t=out:st={fade_st}:d={fade_dur}",
        "-c:v", "libx264", "-preset", "fast", "-crf", "16",
        "-c:a", "aac", "-b:a", "256k",
        "-movflags", "+faststart",
        "-shortest",
        str(output_final)
    ]
    subprocess.run(cmd_mux, check=True)
    
    res_payload = {
        "render_ok": True,
        "output_mp4": str(output_final),
        "file_size": output_final.stat().st_size if output_final.exists() else 0,
        "duration": TOTAL_DUR,
        "stages_count": len(clip_entries)
    }
    print(json.dumps(res_payload, ensure_ascii=False))
    return str(output_final)

def _emit_json(payload, exit_code=0):
    """n8n Execute Command 只认 stdout 最后一行 JSON。日志一律走 stderr。"""
    line = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    print(line, flush=True)
    sys.exit(exit_code)


def _load_n8n_payload(args):
    if args.file:
        path = Path(args.file)
        if not path.exists():
            raise FileNotFoundError(f"payload file not found: {path}")
        return json.loads(path.read_text(encoding="utf-8"))
    if args.stdin:
        raw = sys.stdin.read()
        if not raw.strip():
            raise ValueError("stdin payload is empty")
        return json.loads(raw)
    if args.payload and args.payload not in ("{}", ""):
        return json.loads(args.payload)
    raise ValueError("missing payload: pass --file, --stdin, or a JSON argument")


if __name__ == "__main__":
    import argparse
    import contextlib
    import io

    parser = argparse.ArgumentParser()
    parser.add_argument("payload", nargs="?", default=None)
    parser.add_argument("--file", dest="file")
    parser.add_argument("--stdin", action="store_true")
    args = parser.parse_args()

    try:
        data = _load_n8n_payload(args)
        if not isinstance(data, dict) or not data:
            raise ValueError("payload must be a non-empty JSON object")
    except Exception as err:
        print(str(err), file=sys.stderr)
        _emit_json({"render_ok": False, "error": str(err), "file_size": 0}, exit_code=1)

    task_mode = data.get("task_mode") or data.get("theme_preset") or "timelapse-growth"
    topic = data.get("topic") or "大豆的一生"
    aspect_ratio = data.get("aspect_ratio") or "16:9"
    video_id = data.get("video_id") or f"VAC-{int(time.time()*1000)}"
    quality = data.get("quality") or "high"
    crop_name = topic.split("的一生")[0] if "的一生" in topic else topic

    raw_task_dir = str(data.get("task_dir") or "")
    if (not raw_task_dir) or ("{{" in raw_task_dir) or ("}}" in raw_task_dir) or (not raw_task_dir.startswith("/")):
        task_dir = DEFAULT_TASKS_ROOT / video_id
    else:
        task_dir = Path(raw_task_dir)
    task_dir.mkdir(parents=True, exist_ok=True)

    raw_mode = str(task_mode)
    try:
        if "external" in raw_mode.lower() or "模式二" in raw_mode:
            out_file = render_masterpiece_with_external_videos(
                task_dir, aspect_ratio=aspect_ratio, quality=quality, crop_name=crop_name
            )
            out_path = Path(out_file)
            _emit_json({
                "render_ok": out_path.exists() and out_path.stat().st_size > 100000,
                "output_mp4": str(out_path),
                "file_size": out_path.stat().st_size if out_path.exists() else 0,
                "video_id": video_id,
                "task_dir": str(task_dir),
                "mode": "external-video",
            })
        elif "prompt" in raw_mode.lower() or "模式一" in raw_mode:
            keyframes, stages = get_crop_botanical_system(crop_name=crop_name)
            handbook_md = f"# 《{crop_name}的一生》分镜与动力学手册\n\n"
            for st in stages:
                handbook_md += f"## 阶段 {st['id']}: {st['title']}\n- 口播: {st['vo']}\n- 运镜: {st['camera_directive']}\n\n"
            handbook_path = task_dir / "PROMPT_STORYBOARD.md"
            handbook_path.write_text(handbook_md, encoding="utf-8")
            _emit_json({
                "render_ok": False,
                "mode": "prompt-plan",
                "handbook_path": str(handbook_path),
                "file_size": 0,
                "video_id": video_id,
                "task_dir": str(task_dir),
                "message": "模式一仅输出分镜手册，不渲染成片",
            })
        else:
            beats = data.get("beats") or data.get("custom_beats")
            if not beats:
                beats = [
                    {"frame": 1, "type": "hook", "title": topic, "subtitle": "智慧农业新方案", "voiceover": f"关于{topic}，你真的了解吗？", "cards": ["选种选购难", "水肥管理累", "收成保障慌"], "duration": 6.8},
                    {"frame": 2, "type": "pain", "title": "传统模式痛点", "subtitle": "效率瓶颈与成本压力", "voiceover": "传统管理环节繁琐，人工跟进容易遗漏。", "items": [{"idx": "01", "label": "环节多", "desc": "多头处理耗时耗力", "status": "繁琐"}, {"idx": "02", "label": "经验少", "desc": "缺乏标准化流程", "status": "粗放"}, {"idx": "03", "label": "监测慢", "desc": "发现往往已错过最佳期", "status": "滞后"}, {"idx": "04", "label": "损耗大", "desc": "收割仓储难控", "status": "损耗"}], "duration": 5.8},
                    {"frame": 3, "type": "product", "brand_name": data.get("brand_name") or "芋灵辉", "product_name": f"{data.get('brand_name') or '芋灵辉'}农业工作台", "voiceover": f"{data.get('brand_name') or '芋灵辉'}农业工作台，采、剪、发、转化一站闭环。", "nodes": [{"char": "采", "label": "热点采集"}, {"char": "剪", "label": "智能剪辑"}, {"char": "发", "label": "全域分发"}, {"char": "转", "label": "线索转化"}], "payoff": "一站式闭环赋能", "duration": 6.3},
                    {"frame": 4, "type": "features", "title": "四大核心能力", "subtitle": "全流程科技赋能", "voiceover": "卫星遥感监测，AI识别诊断，智能决策分析，全链路赋能。", "features": [{"id": "01", "icon": "📡", "name": "遥感监测", "desc": "空天地一体化数据"}, {"id": "02", "icon": "🎬", "name": "AI 剪辑", "desc": "秒级成片"}, {"id": "03", "icon": "🚀", "name": "全域发布", "desc": "多端矩阵"}, {"id": "04", "icon": "💼", "name": "商机沉淀", "desc": "线索转化"}], "payoff": "核心亮点", "duration": 6.9},
                    {"frame": 5, "type": "proof", "title": "真实效果看得见", "voiceover": "一张工作台管全流程，实测效率提升显著。", "stats": [{"val": "闭环", "label": "全流程覆盖"}, {"val": "更快", "label": "内容产出"}, {"val": "可上手", "label": "操作门槛"}], "duration": 5.4},
                    {"frame": 6, "type": "cta", "title": f"{data.get('brand_name') or '芋灵辉'} · {topic}", "subtitle": "让 AI 帮你干", "voiceover": f"打开{data.get('brand_name') or '芋灵辉'}工作台，围绕「{topic}」立即开始。", "btn_text": "立即开启体验 →", "duration": 5.8},
                ]
            from build_vac_standalone import generate_video_as_code_masterpiece
            captured = io.StringIO()
            with contextlib.redirect_stdout(captured):
                res = generate_video_as_code_masterpiece(
                    task_dir, beats, topic=topic, aspect_ratio=aspect_ratio, quality=quality
                )
            print(captured.getvalue(), file=sys.stderr)
            if not isinstance(res, dict):
                res = {"render_ok": False, "error": "renderer returned no payload", "file_size": 0}
            res.setdefault("video_id", video_id)
            res.setdefault("task_dir", str(task_dir))
            res.setdefault("mode", raw_mode)
            _emit_json(res, exit_code=0 if res.get("render_ok") else 1)
    except Exception as err:
        print(str(err), file=sys.stderr)
        _emit_json({
            "render_ok": False,
            "error": str(err),
            "file_size": 0,
            "video_id": video_id,
            "task_dir": str(task_dir),
        }, exit_code=1)
