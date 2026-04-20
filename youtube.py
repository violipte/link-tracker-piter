import os
import httpx
from datetime import datetime, timedelta

YOUTUBE_API_KEY = os.environ.get("YOUTUBE_API_KEY", "")
API_BASE = "https://www.googleapis.com/youtube/v3"


async def buscar_canal(channel_id):
    """Busca informações de um canal pelo ID."""
    if not YOUTUBE_API_KEY:
        return None
    async with httpx.AsyncClient(timeout=10) as client:
        resp = await client.get(f"{API_BASE}/channels", params={
            "part": "snippet,statistics",
            "id": channel_id,
            "key": YOUTUBE_API_KEY
        })
        data = resp.json()
        items = data.get("items", [])
        if not items:
            return None
        ch = items[0]
        return {
            "id": ch["id"],
            "nome": ch["snippet"]["title"],
            "thumb": ch["snippet"]["thumbnails"]["default"]["url"],
            "inscritos": int(ch["statistics"].get("subscriberCount", 0)),
            "total_videos": int(ch["statistics"].get("videoCount", 0)),
            "total_views": int(ch["statistics"].get("viewCount", 0)),
        }


async def buscar_videos_canal(channel_id, max_results=50, published_after=None):
    """Busca os vídeos mais recentes de um canal."""
    if not YOUTUBE_API_KEY:
        return []

    params = {
        "part": "snippet",
        "channelId": channel_id,
        "maxResults": min(max_results, 50),
        "order": "date",
        "type": "video",
        "key": YOUTUBE_API_KEY
    }
    if published_after:
        params["publishedAfter"] = published_after

    async with httpx.AsyncClient(timeout=15) as client:
        resp = await client.get(f"{API_BASE}/search", params=params)
        data = resp.json()
        items = data.get("items", [])

        if not items:
            return []

        # Pegar IDs dos vídeos para buscar statistics
        video_ids = [item["id"]["videoId"] for item in items if item["id"].get("videoId")]
        if not video_ids:
            return []

        # Buscar statistics de todos os vídeos de uma vez
        stats_resp = await client.get(f"{API_BASE}/videos", params={
            "part": "statistics,snippet",
            "id": ",".join(video_ids),
            "key": YOUTUBE_API_KEY
        })
        stats_data = stats_resp.json()
        stats_items = {v["id"]: v for v in stats_data.get("items", [])}

        videos = []
        for vid_id in video_ids:
            v = stats_items.get(vid_id)
            if not v:
                continue
            # Converter UTC para São Paulo (UTC-3)
            pub_utc = v["snippet"]["publishedAt"]
            try:
                from datetime import timezone
                dt = datetime.fromisoformat(pub_utc.replace("Z", "+00:00"))
                dt_sp = dt.astimezone(timezone(timedelta(hours=-3)))
                published = dt_sp.strftime("%Y-%m-%d")
            except:
                published = pub_utc[:10]
            videos.append({
                "video_id": vid_id,
                "titulo": v["snippet"]["title"],
                "canal": v["snippet"]["channelTitle"],
                "channel_id": channel_id,
                "publicado_em": published,
                "thumb": v["snippet"]["thumbnails"]["default"]["url"],
                "views": int(v["statistics"].get("viewCount", 0)),
                "likes": int(v["statistics"].get("likeCount", 0)),
                "comentarios": int(v["statistics"].get("commentCount", 0)),
            })

        return videos


async def buscar_video_por_id(video_id):
    """Busca um vídeo específico pelo ID."""
    if not YOUTUBE_API_KEY:
        return None
    async with httpx.AsyncClient(timeout=10) as client:
        resp = await client.get(f"{API_BASE}/videos", params={
            "part": "statistics,snippet",
            "id": video_id,
            "key": YOUTUBE_API_KEY
        })
        data = resp.json()
        items = data.get("items", [])
        if not items:
            return None
        v = items[0]
        return {
            "video_id": v["id"],
            "titulo": v["snippet"]["title"],
            "canal": v["snippet"]["channelTitle"],
            "publicado_em": v["snippet"]["publishedAt"][:10],
            "views": int(v["statistics"].get("viewCount", 0)),
            "likes": int(v["statistics"].get("likeCount", 0)),
            "comentarios": int(v["statistics"].get("commentCount", 0)),
        }
