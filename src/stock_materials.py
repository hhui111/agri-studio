"""
Stock materials search and download module (inspired by MoneyPrinterTurbo).
Integrates Pexels, Pixabay, and Vecteezy free stock video/image APIs for video pipelines.
Supports auto-proxy (127.0.0.1:7897), vertical 9:16 aspect matching, local asset caching,
and strict ethnic profile filtering (strictly excludes Caucasian/Western faces, prefers Asian/Chinese/Southeast Asian faces or pure scenic/agricultural footage).
"""

import os
import re
import json
import logging
import subprocess
import urllib.request
import urllib.parse
from pathlib import Path
from typing import List, Dict, Any, Optional, Tuple

logger = logging.getLogger("stock_materials")

# Default proxy configuration (Clash Verge / local proxy)
LOCAL_PROXY = os.getenv("HTTP_PROXY", "http://127.0.0.1:7897")

def _load_stock_credential(env_name: str) -> str:
    val = os.getenv(env_name, "").strip()
    if val:
        return val
    keys_file = Path.home() / ".agri_studio" / "keys.json"
    if keys_file.exists():
        try:
            data = json.loads(keys_file.read_text(encoding="utf-8"))
            return str(data.get(env_name.lower()) or data.get(env_name) or "").strip()
        except Exception:
            pass
    return ""

VECTEEZY_ACCOUNT_ID = _load_stock_credential("VECTEEZY_ACCOUNT_ID")
VECTEEZY_SECRET_KEY = _load_stock_credential("VECTEEZY_SECRET_KEY")
PEXELS_API_KEY = _load_stock_credential("PEXELS_API_KEY")
PIXABAY_API_KEY = _load_stock_credential("PIXABAY_API_KEY")

# ==============================================================================
# 辉哥最高铁律：杜绝欧美面孔，倾向亚洲中国及东南亚面孔；优先纯三农田园农机物景
# ==============================================================================
WESTERN_NEGATIVE_TERMS = {
    "caucasian", "white person", "white man", "white woman", "white people",
    "blonde", "blond", "european", "westerner", "western", "nordic",
    "russian", "american", "fair skin", "fair-skinned", "german", "british",
    "french", "italian", "spanish", "caucasus"
}

ASIAN_POSITIVE_TERMS = {
    "asian", "chinese", "oriental", "thailand", "thai", "vietnam", "vietnamese",
    "east asian", "southeast asian", "indonesian", "japanese", "korean", "malaysian"
}

HUMAN_INDICATOR_TERMS = {
    "person", "people", "man", "woman", "girl", "boy", "farmer", "worker",
    "human", "face", "portrait", "hands", "model", "lady", "guy"
}

# 中文农事关键词到海外英文搜索词的标准映射（严格绑定亚洲或纯客观自然/农机物景）
CN_EN_AGRICULTURE_MAP = {
    "水稻": "Asian rice paddy harvest agriculture",
    "大米": "Asian rice field farming drone",
    "小麦": "wheat field harvest agriculture drone",
    "玉米": "corn field harvest farmland",
    "丰收": "Asian harvest agriculture farm",
    "农业": "Asian agriculture farming countryside",
    "农田": "farmland drone agriculture field",
    "农机": "tractor combine harvester farm machine",
    "收割机": "combine harvester field agriculture",
    "拖拉机": "tractor plowing field agriculture",
    "大棚": "agricultural greenhouse vegetables farm",
    "温室": "modern greenhouse agriculture vegetable",
    "蔬菜": "greenhouse vegetable farm planting",
    "果园": "fruit orchard farm harvest",
    "种植": "Asian planting crops agricultural field",
    "茶园": "tea garden terrace Asian landscape",
    "土地": "farmland soil field agriculture drone",
    "泥土": "agricultural soil farm ground field",
    "土壤": "agricultural soil farming fertile land",
    "灌溉": "farmland irrigation water canal field",
    "水利": "irrigation canal farmland water agricultural",
    "农民": "Asian farmer agriculture countryside working",
    "老乡": "Asian Chinese farmer smiling agriculture",
    "专家": "Asian agricultural expert farm inspection",
    "采摘": "Asian fruit picking harvest farm",
    "租地": "farmland landscape drone view countryside",
    "包地": "rural farmland inspection drone agriculture",
    "实勘": "farmland aerial drone countryside inspection",
    "合同": "farmland countryside landscape field",
    "算账": "farmland harvest rice agriculture grain",
    "成都": "Sichuan Chengdu farmland countryside agriculture",
    "四川": "Sichuan rural agriculture terrace farmland"
}


def is_safe_ethnic_profile(title: str = "", tags: str = "", desc: str = "") -> bool:
    """
    检查素材元数据是否符合人种与题材铁律：
    1. 坚决杜绝欧美/高加索面孔（命中负向词一律过滤）；
    2. 若涉及人物，倾向/必须为亚洲中国及东南亚面孔；
    3. 若为纯风景/航拍/作物/机械（无人物），直接安全放行。
    """
    text = f"{title} {tags} {desc}".lower()
    
    # 1. 任何命中欧美高加索负向词汇，一票否决
    for neg in WESTERN_NEGATIVE_TERMS:
        if re.search(r"\b" + re.escape(neg) + r"\b", text):
            return False

    # 2. 判断是否出现人物
    has_human = False
    for h in HUMAN_INDICATOR_TERMS:
        if re.search(r"\b" + re.escape(h) + r"\b", text):
            has_human = True
            break

    # 3. 如果有人物，必须具备亚洲/中国/东南亚特征，或者不能有西方面孔痕迹
    if has_human:
        has_asian = False
        for a in ASIAN_POSITIVE_TERMS:
            if re.search(r"\b" + re.escape(a) + r"\b", text):
                has_asian = True
                break
        # 若有人物且缺少任何亚洲标识，为防欧美面孔混入，予以剔除
        if not has_asian:
            return False

    return True


def translate_query_for_stock(query: str, prefer_asian: bool = True) -> str:
    """将中文查询词转换为高召回、高相关、符合亚洲三农要求的英文检索词。"""
    clean_q = re.sub(r"[^\w\s\u4e00-\u9fa5]", " ", query).strip()
    if not clean_q:
        return "Asian rice paddy agriculture drone"

    # 先从预设字典中匹配
    for cn, en in CN_EN_AGRICULTURE_MAP.items():
        if cn in clean_q:
            return en

    # 若未命中预设词，做基础清洗并追加亚洲三农限定词
    if prefer_asian:
        return f"{clean_q} Asian agriculture farmland drone"
    return f"{clean_q} agriculture farmland"


def _get_opener(proxy: Optional[str] = None):
    p = proxy or LOCAL_PROXY
    if p:
        handler = urllib.request.ProxyHandler({'http': p, 'https': p})
        return urllib.request.build_opener(handler)
    return urllib.request.build_opener()


# ==============================================================================
# 1. Pexels 素材检索 (视频 + 图片)
# ==============================================================================

def search_pexels_videos(
    query: str,
    api_key: Optional[str] = None,
    per_page: int = 15,
    orientation: str = "portrait",
    min_duration: int = 3,
    proxy: Optional[str] = None,
    prefer_asian: bool = True
) -> List[Dict[str, Any]]:
    """从 Pexels 检索高清竖屏视频，严格过滤欧美面孔。"""
    key = api_key or os.getenv("PEXELS_API_KEY", PEXELS_API_KEY)
    if not key:
        logger.warning("Pexels API key not provided.")
        return []

    search_term = translate_query_for_stock(query, prefer_asian=prefer_asian)
    params = {
        "query": search_term,
        "per_page": per_page,
        "orientation": orientation
    }
    url = f"https://api.pexels.com/videos/search?{urllib.parse.urlencode(params)}"

    results = []
    # 优先使用 curl subprocess（抗 macOS TUN / 代理断连）
    try:
        use_proxy = proxy or LOCAL_PROXY
        cmd = ["curl", "-s", "--max-time", "15", "-H", f"Authorization: {key}"]
        if use_proxy:
            cmd += ["-x", use_proxy]
        cmd.append(url)
        out_bytes = subprocess.check_output(cmd)
        data = json.loads(out_bytes.decode("utf-8"))
        for v in data.get("videos", []):
            dur = v.get("duration", 0)
            if dur < min_duration:
                continue
            v_url = v.get("url", "")
            title = v.get("user", {}).get("name", "Pexels Video")
            tags = " ".join([t.get("name", "") for t in v.get("video_tags", []) if isinstance(t, dict)])
            
            # 人种与题材铁律审核
            if not is_safe_ethnic_profile(title=title, tags=tags, desc=v_url):
                continue

            files = v.get("video_files", [])
            # 优先 1080p 竖屏文件
            best_file = None
            for f in files:
                if f.get("quality") == "hd" and f.get("width", 0) < f.get("height", 0):
                    best_file = f
                    break
            if not best_file and files:
                best_file = files[0]

            if best_file and best_file.get("link"):
                results.append({
                    "provider": "pexels",
                    "id": f"pexels_v_{v.get('id')}",
                    "title": title,
                    "url": best_file["link"],
                    "duration": dur,
                    "width": best_file.get("width", 1080),
                    "height": best_file.get("height", 1920),
                    "thumbnail": v.get("image", ""),
                    "preview_url": best_file["link"],
                    "download_url": best_file["link"]
                })
        if results:
            logger.info(f"Pexels found {len(results)} valid videos for '{search_term}'")
            return results
    except Exception as e:
        logger.warning(f"Pexels video curl failed: {e}")

    return results


def search_pexels_photos(
    query: str,
    api_key: Optional[str] = None,
    per_page: int = 15,
    orientation: str = "portrait",
    proxy: Optional[str] = None,
    prefer_asian: bool = True
) -> List[Dict[str, Any]]:
    """从 Pexels 检索高清竖屏图片，严格过滤欧美面孔。"""
    key = api_key or os.getenv("PEXELS_API_KEY", PEXELS_API_KEY)
    if not key:
        logger.warning("Pexels API key not provided.")
        return []

    search_term = translate_query_for_stock(query, prefer_asian=prefer_asian)
    params = {
        "query": search_term,
        "per_page": per_page,
        "orientation": orientation
    }
    url = f"https://api.pexels.com/v1/search?{urllib.parse.urlencode(params)}"

    results = []
    try:
        use_proxy = proxy or LOCAL_PROXY
        cmd = ["curl", "-s", "--max-time", "15", "-H", f"Authorization: {key}"]
        if use_proxy:
            cmd += ["-x", use_proxy]
        cmd.append(url)
        out_bytes = subprocess.check_output(cmd)
        data = json.loads(out_bytes.decode("utf-8"))
        for p in data.get("photos", []):
            alt = p.get("alt", "")
            p_url = p.get("url", "")
            photographer = p.get("photographer", "")
            
            # 人种与题材铁律审核
            if not is_safe_ethnic_profile(title=alt, tags=photographer, desc=p_url):
                continue

            src = p.get("src", {})
            download_url = src.get("large2x") or src.get("large") or src.get("original") or src.get("portrait")
            if download_url:
                results.append({
                    "provider": "pexels",
                    "id": f"pexels_p_{p.get('id')}",
                    "title": alt or f"Photo by {photographer}",
                    "url": download_url,
                    "width": p.get("width", 1080),
                    "height": p.get("height", 1920),
                    "thumbnail": src.get("medium", download_url),
                    "preview_url": download_url,
                    "download_url": download_url
                })
        if results:
            logger.info(f"Pexels found {len(results)} valid photos for '{search_term}'")
            return results
    except Exception as e:
        logger.warning(f"Pexels photo search failed: {e}")

    return results


# ==============================================================================
# 2. Pixabay 素材检索 (视频 + 图片)
# ==============================================================================

def search_pixabay_videos(
    query: str,
    api_key: Optional[str] = None,
    per_page: int = 15,
    min_duration: int = 3,
    proxy: Optional[str] = None,
    prefer_asian: bool = True
) -> List[Dict[str, Any]]:
    """从 Pixabay 检索免费短视频，严格过滤欧美面孔。"""
    key = api_key or os.getenv("PIXABAY_API_KEY", PIXABAY_API_KEY)
    if not key:
        logger.warning("Pixabay API key not provided.")
        return []

    search_term = translate_query_for_stock(query, prefer_asian=prefer_asian)
    # Pixabay 官方约束：per_page 必须在 3 ~ 200 之间
    safe_per_page = max(3, min(200, per_page))
    params = {
        "q": search_term,
        "video_type": "all",
        "per_page": safe_per_page,
        "key": key
    }
    url = f"https://pixabay.com/api/videos/?{urllib.parse.urlencode(params)}"

    results = []
    try:
        use_proxy = proxy or LOCAL_PROXY
        cmd = ["curl", "-s", "--max-time", "15"]
        if use_proxy:
            cmd += ["-x", use_proxy]
        cmd.append(url)
        out_bytes = subprocess.check_output(cmd)
        data = json.loads(out_bytes.decode("utf-8"))
        hits = data.get("hits", [])
        for h in hits:
            dur = h.get("duration", 0)
            if dur < min_duration:
                continue
            tags = h.get("tags", "")
            # 人种与题材铁律审核
            if not is_safe_ethnic_profile(title=tags, tags=tags):
                continue

            vids = h.get("videos", {})
            best = vids.get("large") or vids.get("medium") or vids.get("small")
            if best and best.get("url"):
                results.append({
                    "provider": "pixabay",
                    "id": f"pixabay_v_{h.get('id')}",
                    "title": tags or "Pixabay Video",
                    "url": best["url"],
                    "duration": dur,
                    "width": best.get("width", 1080),
                    "height": best.get("height", 1920),
                    "preview_url": best["url"],
                    "download_url": best["url"],
                    "thumbnail": h.get("userImageURL", "")
                })
        if results:
            logger.info(f"Pixabay found {len(results)} valid videos for '{search_term}'")
            return results
    except Exception as e:
        logger.warning(f"Pixabay video search failed: {e}")

    return results


def search_pixabay_images(
    query: str,
    api_key: Optional[str] = None,
    per_page: int = 15,
    orientation: str = "vertical",
    proxy: Optional[str] = None,
    prefer_asian: bool = True
) -> List[Dict[str, Any]]:
    """从 Pixabay 检索免费高清图片，严格过滤欧美面孔。"""
    key = api_key or os.getenv("PIXABAY_API_KEY", PIXABAY_API_KEY)
    if not key:
        logger.warning("Pixabay API key not provided.")
        return []

    search_term = translate_query_for_stock(query, prefer_asian=prefer_asian)
    # Pixabay 官方约束：per_page 必须在 3 ~ 200 之间
    safe_per_page = max(3, min(200, per_page))
    params = {
        "q": search_term,
        "image_type": "photo",
        "orientation": orientation,
        "per_page": safe_per_page,
        "key": key
    }
    url = f"https://pixabay.com/api/?{urllib.parse.urlencode(params)}"

    results = []
    try:
        use_proxy = proxy or LOCAL_PROXY
        cmd = ["curl", "-s", "--max-time", "15"]
        if use_proxy:
            cmd += ["-x", use_proxy]
        cmd.append(url)
        out_bytes = subprocess.check_output(cmd)
        data = json.loads(out_bytes.decode("utf-8"))
        hits = data.get("hits", [])
        for h in hits:
            tags = h.get("tags", "")
            # 人种与题材铁律审核
            if not is_safe_ethnic_profile(title=tags, tags=tags):
                continue

            img_url = h.get("largeImageURL") or h.get("webformatURL")
            if img_url:
                results.append({
                    "provider": "pixabay",
                    "id": f"pixabay_p_{h.get('id')}",
                    "title": tags or "Pixabay Image",
                    "url": img_url,
                    "width": h.get("imageWidth", 1080),
                    "height": h.get("imageHeight", 1920),
                    "preview_url": img_url,
                    "download_url": img_url,
                    "thumbnail": h.get("previewURL", img_url)
                })
        if results:
            logger.info(f"Pixabay found {len(results)} valid images for '{search_term}'")
            return results
    except Exception as e:
        logger.warning(f"Pixabay image search failed: {e}")

    return results


# ==============================================================================
# 3. Vecteezy 素材检索
# ==============================================================================

def get_vecteezy_download_url(
    resource_id: Union[str, int],
    account_id: str = "",
    secret_key: str = ""
) -> Optional[str]:
    """通过 Vecteezy 官方授权端点获取原版高清无水印直链，彻底杜绝带水印的 preview 版本。"""
    acc = account_id or VECTEEZY_ACCOUNT_ID
    secret = secret_key or VECTEEZY_SECRET_KEY
    if not acc or not secret or not resource_id:
        return None
    clean_id = str(resource_id).replace("vecteezy_", "").strip()
    if not clean_id.isdigit():
        return None
    url = f"https://api.vecteezy.com/v2/{acc}/resources/{clean_id}/download"
    try:
        cmd = [
            "curl", "-s", "--max-time", "12", "--retry", "2",
            "-H", f"Authorization: Bearer {secret}",
            "-H", "Accept: application/json",
            url
        ]
        out_bytes = subprocess.check_output(cmd)
        data = json.loads(out_bytes.decode("utf-8"))
        dl_url = data.get("url")
        if dl_url and "watermarked" not in dl_url:
            return dl_url
        if dl_url and "watermarked" in dl_url:
            logger.error(f"❌ [Vecteezy] download 端点返回了带水印链接，拒绝采纳: {dl_url[:60]}")
    except Exception as e:
        logger.warning(f"Failed to fetch Vecteezy clean download url for {resource_id}: {e}")
    return None


def search_vecteezy_videos(
    query: str,
    account_id: str = "",
    secret_key: str = "",
    limit: int = 5,
    prefer_asian: bool = True
) -> List[Dict[str, Any]]:
    """从 Vecteezy 检索视频素材，严格过滤欧美面孔，并强制获取官方无水印下载原片直链。"""
    acc = account_id or VECTEEZY_ACCOUNT_ID
    secret = secret_key or VECTEEZY_SECRET_KEY
    if not acc or not secret:
        logger.warning("Vecteezy API credentials not provided.")
        return []

    search_term = translate_query_for_stock(query, prefer_asian=prefer_asian)
    url = f"https://api.vecteezy.com/v2/{acc}/resources?term={urllib.parse.quote(search_term)}&content_type=video&per_page={max(limit, 10)}"

    try:
        cmd = [
            "curl", "-s", "--max-time", "15",
            "-H", f"Authorization: Bearer {secret}",
            "-H", "Accept: application/json",
            url
        ]
        out_bytes = subprocess.check_output(cmd)
        data = json.loads(out_bytes.decode("utf-8"))
        results = []
        for item in data.get("resources", []):
            preview_url = item.get("preview_url") or ""
            if not preview_url:
                continue
            title = item.get("title") or ""
            desc = item.get("description") or ""
            
            # 人种与题材铁律审核
            if not is_safe_ethnic_profile(title=title, desc=desc):
                continue

            raw_id = str(item.get("id"))
            vz_id = f"vecteezy_{raw_id}"

            # 强制通过官方下载端点换取无水印真实下载链接
            clean_download_url = get_vecteezy_download_url(raw_id, acc, secret)
            if not clean_download_url:
                logger.warning(f"⚠️ [Vecteezy] 跳过素材 {vz_id}：未能获取到无水印官方直链")
                continue

            results.append({
                "id": vz_id,
                "title": title or f"Vecteezy Video {raw_id}",
                "duration": 6.0,
                "preview_url": preview_url,
                "download_url": clean_download_url,
                "thumbnail": item.get("thumbnail_url") or "",
                "source": "vecteezy",
                "width": (item.get("preview_dimensions") or {}).get("width", 1080),
                "height": (item.get("preview_dimensions") or {}).get("height", 1920)
            })
            if len(results) >= limit:
                break
        if results:
            logger.info(f"Vecteezy found {len(results)} valid videos for '{search_term}'")
            return results
    except Exception as e:
        logger.warning(f"Vecteezy search failed: {e}")

    return []


# ==============================================================================
# 4. 聚合检索与物理下载引擎
# ==============================================================================

def search_stock_videos(query: str, count: int = 6, prefer_asian: bool = True) -> List[Dict[str, Any]]:
    """多源聚合检索视频：Pexels -> Pixabay -> Vecteezy，直至集齐 count 条。"""
    gathered = []
    seen_urls = set()

    # 1. Pexels
    p_vids = search_pexels_videos(query, per_page=count * 2, prefer_asian=prefer_asian)
    for v in p_vids:
        u = v.get("download_url") or v.get("url")
        if u and u not in seen_urls:
            seen_urls.add(u)
            gathered.append(v)
            if len(gathered) >= count:
                return gathered

    # 2. Pixabay
    px_vids = search_pixabay_videos(query, per_page=count * 2, prefer_asian=prefer_asian)
    for v in px_vids:
        u = v.get("download_url") or v.get("url")
        if u and u not in seen_urls:
            seen_urls.add(u)
            gathered.append(v)
            if len(gathered) >= count:
                return gathered

    # 3. Vecteezy
    vz_vids = search_vecteezy_videos(query, limit=count, prefer_asian=prefer_asian)
    for v in vz_vids:
        u = v.get("download_url") or v.get("url")
        if u and u not in seen_urls:
            seen_urls.add(u)
            gathered.append(v)
            if len(gathered) >= count:
                return gathered

    return gathered


def search_stock_images(query: str, count: int = 6, prefer_asian: bool = True) -> List[Dict[str, Any]]:
    """多源聚合检索图片：Pexels -> Pixabay，直至集齐 count 条。"""
    gathered = []
    seen_urls = set()

    # 1. Pexels
    p_imgs = search_pexels_photos(query, per_page=count * 2, prefer_asian=prefer_asian)
    for img in p_imgs:
        u = img.get("download_url") or img.get("url")
        if u and u not in seen_urls:
            seen_urls.add(u)
            gathered.append(img)
            if len(gathered) >= count:
                return gathered

    # 2. Pixabay
    px_imgs = search_pixabay_images(query, per_page=count * 2, prefer_asian=prefer_asian)
    for img in px_imgs:
        u = img.get("download_url") or img.get("url")
        if u and u not in seen_urls:
            seen_urls.add(u)
            gathered.append(img)
            if len(gathered) >= count:
                return gathered

    return gathered


def download_stock_asset(url: str, output_path: str, proxy: Optional[str] = None) -> bool:
    """下载图片或视频素材并保存至本地物理路径，强制执行防水印硬门禁。"""
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    use_proxy = proxy or LOCAL_PROXY

    # 防水印硬门禁与自动换取无水印原版自愈
    if "watermarked" in url:
        logger.warning(f"🛡️ [素材防水印硬门禁] 拦截到含水印预览 URL: {url[:70]}")
        clean_cand = None
        if "vecteezy" in url:
            import re
            m = re.search(r'/(?:previews|files|thumbnails)/(?:\d+/)*0*(\d+)/', url)
            if m:
                clean_cand = get_vecteezy_download_url(m.group(1))
        if clean_cand:
            logger.info(f"✅ [素材防水印自愈] 成功换取 Vecteezy 原版无水印直链: {clean_cand[:70]}")
            url = clean_cand
        else:
            logger.error(f"❌ [素材防水印硬门禁] 无法获取免水印原版直链，坚决拒绝下载带水印素材！")
            return False

    # 优先使用 curl 下载（支持大文件和重定向）
    try:
        cmd = ["curl", "-sL", "--max-time", "60", "-A", "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)"]
        if use_proxy:
            cmd += ["-x", use_proxy]
        cmd += ["-o", str(out), url]
        res = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if res.returncode == 0 and out.exists() and out.stat().st_size > 1024:
            return True
    except Exception as e:
        logger.warning(f"curl download failed: {e}")

    # 回退 urllib
    opener = _get_opener(proxy)
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Accept": "*/*"
        }
    )
    try:
        with opener.open(req, timeout=60) as resp, open(out, "wb") as f:
            while True:
                chunk = resp.read(65536)
                if not chunk:
                    break
                f.write(chunk)
        return out.exists() and out.stat().st_size > 1024
    except Exception as e:
        logger.error(f"urllib download failed: {e}")
        if out.exists():
            out.unlink()
        return False


# ==============================================================================
# 5. 闭环核心：流水线自动补齐素材 (彻底消除素材不足降级，杜绝欧美面孔，非必要不用AI)
# ==============================================================================

ACCOUNT_DEFAULT_TOPICS = {
    "douyin_1": "实勘水利土地流转",
    "douyin_2": "农产品丰收供需采购",
    "douyin_3": "现代设施大棚温室政策",
    "wechat_1": "水稻种植农田核验",
    "wechat_2": "果园蔬菜供需对接",
    "wechat_3": "农机收割机土地经营"
}

# 6 账号多样性关键词池（按槽位轮换，彻底杜绝相邻槽位素材重复）
ACCOUNT_TOPIC_POOLS = {
    "douyin_1": ["土地", "农田", "土壤", "水利", "农田", "水稻"],
    "douyin_2": ["果园", "大棚", "蔬菜", "丰收", "采摘", "农田"],
    "douyin_3": ["农田", "温室", "大棚", "现代农业", "土地", "水稻"],
    "wechat_1": ["水稻", "农田", "茶园", "灌溉", "土壤", "果园"],
    "wechat_2": ["蔬菜", "大棚", "果园", "采摘", "丰收", "农田"],
    "wechat_3": ["农机", "收割机", "拖拉机", "小麦", "农田", "水稻"]
}

GLOBAL_USED_STOCK_URLS = set()


def extract_query_for_slot(row: Optional[Dict[str, Any]] = None, account_key: str = "", slot_ordinal: int = 1) -> str:
    """从行上下文或账号定位中提取专属精准农事实拍关键词"""
    if row:
        text = f"{row.get('title', '')} {row.get('copywriting', '')}"
        for cn_term in CN_EN_AGRICULTURE_MAP.keys():
            if cn_term in text:
                return cn_term
    pool = ACCOUNT_TOPIC_POOLS.get(account_key) or ["水稻", "农田", "果园", "大棚", "农机", "土壤"]
    idx = max(0, slot_ordinal - 1) % len(pool)
    return pool[idx]


def fetch_stock_material_for_slot(
    account_key: str,
    slot_ordinal: int,
    media_type: str = "image",
    row: Optional[Dict[str, Any]] = None,
    target_dir: Optional[Any] = None
) -> Optional[str]:
    """
    为单分镜槽位从三大素材库实时自愈拉取真实素材。
    杜绝欧美面孔，非必要不用 AI 生成！
    """
    out_dir = Path(target_dir or (Path.home() / "csMVP" / "input" / (f"content_loop_{media_type}s"))).expanduser()
    out_dir.mkdir(parents=True, exist_ok=True)
    ext = ".jpg" if media_type == "image" else ".mp4"
    target_file = out_dir / f"{account_key}_{slot_ordinal:02d}{ext}"
    if target_file.exists() and target_file.stat().st_size > 1024:
        return str(target_file.resolve())

    query = extract_query_for_slot(row, account_key, slot_ordinal)
    logger.info(f"槽位自愈：为 {account_key} 槽位 {slot_ordinal} ({media_type}) 检索三大素材库，关键词: {query}")

    if media_type == "image":
        candidates = search_stock_images(query, count=8, prefer_asian=True)
    else:
        candidates = search_stock_videos(query, count=8, prefer_asian=True)

    for item in candidates:
        u = item.get("download_url") or item.get("url")
        if not u or u in GLOBAL_USED_STOCK_URLS:
            continue
        if download_stock_asset(u, str(target_file)):
            GLOBAL_USED_STOCK_URLS.add(u)
            logger.info(f"槽位自愈成功：{target_file.name} 来自 {item.get('provider')}")
            return str(target_file.resolve())

    # 若特定词无结果，尝试通用农田风景兜底检索
    fallback_query = "farmland drone agriculture"
    if media_type == "image":
        fallback_candidates = search_stock_images(fallback_query, count=5, prefer_asian=True)
    else:
        fallback_candidates = search_stock_videos(fallback_query, count=5, prefer_asian=True)

    for item in fallback_candidates:
        u = item.get("download_url") or item.get("url")
        if not u or u in GLOBAL_USED_STOCK_URLS:
            continue
        if download_stock_asset(u, str(target_file)):
            GLOBAL_USED_STOCK_URLS.add(u)
            logger.info(f"槽位自愈通用兜底成功：{target_file.name} 来自 {item.get('provider')}")
            return str(target_file.resolve())

    return None


def auto_fill_content_loop_materials(
    account_keys: Optional[List[str]] = None,
    image_dir: Optional[str] = None,
    video_dir: Optional[str] = None,
    needed_per_account: int = 6
) -> Dict[str, Any]:
    """
    检查 6 账号在输入目录中的素材是否充足，不足时自动从海外免费素材库补齐。
    杜绝欧美面孔，全部采用亚洲三农或纯农机/田园物景，多槽位素材互不重复！
    """
    keys = account_keys or ["douyin_1", "douyin_2", "douyin_3", "wechat_1", "wechat_2", "wechat_3"]
    img_root = Path(image_dir or (Path.home() / "csMVP" / "input" / "content_loop_images")).expanduser()
    vid_root = Path(video_dir or (Path.home() / "csMVP" / "input" / "content_loop_videos")).expanduser()

    img_root.mkdir(parents=True, exist_ok=True)
    vid_root.mkdir(parents=True, exist_ok=True)

    downloaded_images = 0
    downloaded_videos = 0
    summary = {}

    for key in keys:
        summary[key] = {"images": 0, "videos": 0}

        # 1. 检查并补齐图片 (每个槽位不同关键词，杜绝千篇一律)
        for i in range(1, needed_per_account + 1):
            target_file = img_root / f"{key}_{i:02d}.jpg"
            # 兼容 .jpeg, .png, .webp
            existing = None
            for sfx in (".jpg", ".jpeg", ".png", ".webp"):
                f = img_root / f"{key}_{i:02d}{sfx}"
                if f.exists() and f.stat().st_size > 1024:
                    existing = f
                    break
            if existing:
                summary[key]["images"] += 1
                continue

            query = extract_query_for_slot(None, key, i)
            stock_imgs = search_stock_images(query, count=6, prefer_asian=True)
            saved = False
            for item in stock_imgs:
                u = item.get("download_url") or item.get("url")
                if not u or u in GLOBAL_USED_STOCK_URLS:
                    continue
                if download_stock_asset(u, str(target_file)):
                    GLOBAL_USED_STOCK_URLS.add(u)
                    downloaded_images += 1
                    summary[key]["images"] += 1
                    saved = True
                    break
            if not saved:
                # 尝试通用兜底
                fb_imgs = search_stock_images("Asian agriculture farming", count=4, prefer_asian=True)
                for item in fb_imgs:
                    u = item.get("download_url") or item.get("url")
                    if not u or u in GLOBAL_USED_STOCK_URLS:
                        continue
                    if download_stock_asset(u, str(target_file)):
                        GLOBAL_USED_STOCK_URLS.add(u)
                        downloaded_images += 1
                        summary[key]["images"] += 1
                        break

        # 2. 检查并补齐视频 (每个槽位不同关键词)
        for i in range(1, needed_per_account + 1):
            target_file = vid_root / f"{key}_{i:02d}.mp4"
            existing = None
            for sfx in (".mp4", ".mov", ".m4v"):
                f = vid_root / f"{key}_{i:02d}{sfx}"
                if f.exists() and f.stat().st_size > 1024:
                    existing = f
                    break
            if existing:
                summary[key]["videos"] += 1
                continue

            query = extract_query_for_slot(None, key, i)
            stock_vids = search_stock_videos(query, count=6, prefer_asian=True)
            saved = False
            for item in stock_vids:
                u = item.get("download_url") or item.get("url")
                if not u or u in GLOBAL_USED_STOCK_URLS:
                    continue
                if download_stock_asset(u, str(target_file)):
                    GLOBAL_USED_STOCK_URLS.add(u)
                    downloaded_videos += 1
                    summary[key]["videos"] += 1
                    saved = True
                    break
            if not saved:
                fb_vids = search_stock_videos("Asian rice paddy agriculture", count=4, prefer_asian=True)
                for item in fb_vids:
                    u = item.get("download_url") or item.get("url")
                    if not u or u in GLOBAL_USED_STOCK_URLS:
                        continue
                    if download_stock_asset(u, str(target_file)):
                        GLOBAL_USED_STOCK_URLS.add(u)
                        downloaded_videos += 1
                        summary[key]["videos"] += 1
                        break

    return {
        "success": True,
        "downloaded_images": downloaded_images,
        "downloaded_videos": downloaded_videos,
        "summary": summary
    }


# ==============================================================================
# 6. 辉哥最高铁律：真实资源素材 与 三大素材库素材 绝对互斥，默认严禁混用！
# ==============================================================================

MODE_REAL_ASSET = "real_asset"          # 纯真实商业资产模式（100% 真实土地/实勘/档案物料）
MODE_STOCK_LIBRARY = "stock_library"    # 纯三大素材库模式（100% Pexels/Pixabay/Vecteezy 免版税物料）

REAL_ASSET_MARKERS = [
    "/targets/", "ylhtd", "实勘", "02_实勘", 
    "resource_management", "真实档案", "/data/targets/",
    "04_成片与矩阵发布/02_招商海报成片", "01_实勘原始素材", "02_招商海报成片",
    "农业产业资源管理", "01_产业资源资产库", "25亩好田高质精炼切片库", "未用高质储备资产库"
]

STOCK_ASSET_MARKERS = [
    "stock_materials", "content_loop_images", "content_loop_videos",
    "三大素材库", "pexels", "pixabay", "vecteezy"
]

def is_real_asset_path(path: str) -> bool:
    """判定是否为真实资源素材"""
    p = str(path or "").replace("\\", "/").lower()
    return any(m.lower() in p for m in REAL_ASSET_MARKERS)

def is_stock_library_path(path: str) -> bool:
    """判定是否为三大素材库素材"""
    p = str(path or "").replace("\\", "/").lower()
    return any(m.lower() in p for m in STOCK_ASSET_MARKERS)

def enforce_material_source_exclusivity(
    material_paths: List[str],
    preferred_mode: Optional[str] = None
) -> Tuple[List[str], str]:
    """
    【辉哥铁律自愈门禁】视频制作时，要么全部采用真实资源素材，要么全部采用三大素材库素材，默认绝不能混用！
    如果检测到混用：
    1. 若指定了 preferred_mode，强行保留符合模式的素材，剔除违规混入的异类素材；
    2. 若未指定，按多数投票决定主模式，剔除异类；
    返回: (filtered_paths, determined_mode)
    """
    valid_paths = [p for p in material_paths if p and Path(str(p)).expanduser().exists()]
    if not valid_paths:
        return [], preferred_mode or MODE_STOCK_LIBRARY

    real_paths = [p for p in valid_paths if is_real_asset_path(p)]
    stock_paths = [p for p in valid_paths if is_stock_library_path(p)]
    other_paths = [p for p in valid_paths if not is_real_asset_path(p) and not is_stock_library_path(p)]

    # 判断模式
    if preferred_mode in (MODE_REAL_ASSET, MODE_STOCK_LIBRARY):
        target_mode = preferred_mode
    else:
        # 默认根据多数决定
        if len(stock_paths) >= len(real_paths):
            target_mode = MODE_STOCK_LIBRARY
        else:
            target_mode = MODE_REAL_ASSET

    if target_mode == MODE_STOCK_LIBRARY:
        # 纯三大素材库模式：严禁混入任何真实资源素材
        cleaned = [p for p in valid_paths if not is_real_asset_path(p)]
        if len(real_paths) > 0:
            logger.warning(f"🛡️ [素材互斥门禁拦截] 检测到在三大素材库模式中混入 {len(real_paths)} 个真实资源素材，已依据辉哥铁律强行剔除混杂项！")
        return cleaned, MODE_STOCK_LIBRARY
    else:
        # 纯真实资源模式：严禁混入三大素材库素材
        cleaned = [p for p in valid_paths if not is_stock_library_path(p)]
        if len(stock_paths) > 0:
            logger.warning(f"🛡️ [素材互斥门禁拦截] 检测到在真实资源模式中混入 {len(stock_paths)} 个三大素材库素材，已依据辉哥铁律强行剔除混杂项！")
        return cleaned, MODE_REAL_ASSET


def prepare_pure_stock_materials_for_video(
    title: str,
    copywriting: str,
    keywords: Optional[List[str]] = None,
    count: int = 4,
    out_dir: Optional[Path] = None,
    media_type: str = "video"
) -> List[str]:
    """
    为单条视频从三大素材库（Pexels, Pixabay, Vecteezy）专属拉取 100% 纯正素材：
    - 杜绝欧美高加索面孔；
    - 优先亚洲/中国面孔或纯田园/农机物景；
    - 保证单条视频内多槽位素材不重复、来源纯粹！
    """
    target_folder = out_dir or (Path("/path/to/home/Documents/账号管理与视频分发（Agri Matrix）/03_分镜与素材资产/三大素材库专区") / re.sub(r'[^\w\u4e00-\u9fa5]+', '_', title)[:30])
    target_folder.mkdir(parents=True, exist_ok=True)

    # 提炼关键词列表
    kw_candidates = list(keywords or [])
    if not kw_candidates:
        full_text = f"{title} {copywriting}"
        for cn_term in CN_EN_AGRICULTURE_MAP.keys():
            if cn_term in full_text and cn_term not in kw_candidates:
                kw_candidates.append(cn_term)
    if not kw_candidates:
        kw_candidates = ["农田", "水稻", "果园", "大棚", "农机", "丰收"]

    ext = ".mp4" if media_type == "video" else ".jpg"
    final_paths = []

    for idx in range(count):
        kw = kw_candidates[idx % len(kw_candidates)]
        target_path = target_folder / f"stock_{idx+1:02d}_{kw}{ext}"
        if target_path.exists() and target_path.stat().st_size > 10240:
            final_paths.append(str(target_path.resolve()))
            continue

        # 检索
        candidates = []
        if media_type == "video":
            candidates = search_stock_videos(kw, count=10, prefer_asian=True)
            if not candidates:
                candidates = search_stock_videos("Asian agriculture farming", count=8, prefer_asian=True)
        else:
            candidates = search_stock_images(kw, count=10, prefer_asian=True)
            if not candidates:
                candidates = search_stock_images("Asian agriculture farming", count=8, prefer_asian=True)

        downloaded = False
        for c in candidates:
            u = c.get("download_url") or c.get("url")
            if not u or u in GLOBAL_USED_STOCK_URLS:
                continue
            if download_stock_asset(u, str(target_path)):
                GLOBAL_USED_STOCK_URLS.add(u)
                final_paths.append(str(target_path.resolve()))
                logger.info(f"✅ 成功从三大素材库下载: {target_path.name} (来源: {c.get('provider')})")
                downloaded = True
                break

        if not downloaded:
            # 兜底检索
            fb_cands = search_stock_videos("farmland drone agriculture field", count=6, prefer_asian=True) if media_type == "video" else search_stock_images("farmland drone agriculture field", count=6, prefer_asian=True)
            for c in fb_cands:
                u = c.get("download_url") or c.get("url")
                if not u or u in GLOBAL_USED_STOCK_URLS:
                    continue
                if download_stock_asset(u, str(target_path)):
                    GLOBAL_USED_STOCK_URLS.add(u)
                    final_paths.append(str(target_path.resolve()))
                    logger.info(f"✅ 兜底从三大素材库下载: {target_path.name} (来源: {c.get('provider')})")
                    break

    # 最终经过互斥门禁校验
    pure_paths, _ = enforce_material_source_exclusivity(final_paths, preferred_mode=MODE_STOCK_LIBRARY)
    return pure_paths

