#!/usr/bin/env python3
"""
YouTube/TikTok/Instagram Download Proxy Server
Para desplegar en Render.com (gratis) + UptimeRobot
Compatible con ScriptHub y cualquier cliente HTTP
Built with Claude Sonnet 4.5
"""

from flask import Flask, request, jsonify, send_file, Response
from flask_cors import CORS
import yt_dlp
import os
import time
import hashlib
import tempfile
from pathlib import Path
import threading
import json

app = Flask(__name__)
CORS(app)  # Permitir requests desde cualquier origen

# Cache para evitar descargar lo mismo múltiples veces
CACHE_DIR = Path("/tmp/youtube_cache")
CACHE_DIR.mkdir(exist_ok=True)
MAX_CACHE_SIZE = 500 * 1024 * 1024  # 500 MB max cache
CACHE_TTL = 3600  # 1 hora

# Límites
MAX_DURATION = 600  # 10 minutos máximo
RATE_LIMIT = {}  # {ip: [timestamps]}
RATE_LIMIT_MAX = 20  # 20 requests por minuto

COOKIES_FILE = Path("/tmp/yt_cookies.txt")

def get_cookie_file():
    """Escribe cookies de YouTube desde env var si existen"""
    if COOKIES_FILE.exists() and COOKIES_FILE.stat().st_size > 0:
        return str(COOKIES_FILE)
    raw = os.environ.get("YOUTUBE_COOKIES", "").strip()
    if not raw:
        b64 = os.environ.get("YOUTUBE_COOKIES_B64", "").strip()
        if b64:
            import base64
            raw = base64.b64decode(b64).decode("utf-8", errors="ignore")
    if raw:
        COOKIES_FILE.write_text(raw + "\n", encoding="utf-8")
        return str(COOKIES_FILE)
    return None

def make_ydl_opts(extra=None):
    """Construye opciones base de yt-dlp con cookies si están configuradas"""
    opts = {'quiet': True, 'no_warnings': True}
    cookie_file = get_cookie_file()
    if cookie_file:
        opts['cookiefile'] = cookie_file
    if extra:
        opts.update(extra)
    return opts

def clean_cache():
    """Limpia cache antiguo"""
    try:
        total_size = 0
        files = []
        for f in CACHE_DIR.glob("*"):
            if f.is_file():
                stat = f.stat()
                total_size += stat.st_size
                files.append((stat.st_mtime, stat.st_size, f))
        
        # Si excede el límite, borrar los más antiguos
        if total_size > MAX_CACHE_SIZE:
            files.sort()  # Ordenar por fecha
            removed = 0
            for mtime, size, f in files:
                if total_size - removed < MAX_CACHE_SIZE * 0.8:
                    break
                try:
                    f.unlink()
                    removed += size
                except:
                    pass
    except Exception as e:
        print(f"Error cleaning cache: {e}")

def check_rate_limit(ip):
    """Verifica rate limit por IP"""
    now = time.time()
    if ip not in RATE_LIMIT:
        RATE_LIMIT[ip] = []
    
    # Limpiar timestamps antiguos (> 1 minuto)
    RATE_LIMIT[ip] = [t for t in RATE_LIMIT[ip] if now - t < 60]
    
    if len(RATE_LIMIT[ip]) >= RATE_LIMIT_MAX:
        return False
    
    RATE_LIMIT[ip].append(now)
    return True

def get_video_id(url):
    """Extrae ID del video de la URL"""
    # YouTube
    if 'youtube.com' in url or 'youtu.be' in url:
        ydl_opts = make_ydl_opts()
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            try:
                info = ydl.extract_info(url, download=False)
                return info.get('id', hashlib.md5(url.encode()).hexdigest())
            except:
                pass
    
    # Fallback: hash de la URL
    return hashlib.md5(url.encode()).hexdigest()

@app.route('/')
def home():
    """Página de inicio con documentación"""
    html = """
    <!DOCTYPE html>
    <html>
    <head>
        <title>YouTube Proxy Server</title>
        <style>
            body { font-family: system-ui; max-width: 800px; margin: 2rem auto; padding: 0 1rem; background: #0d1117; color: #c9d1d9; }
            h1 { color: #58a6ff; }
            code { background: #161b22; padding: 0.2rem 0.4rem; border-radius: 3px; color: #79c0ff; }
            pre { background: #161b22; padding: 1rem; border-radius: 6px; overflow-x: auto; }
            .endpoint { background: #21262d; padding: 1rem; border-radius: 6px; margin: 1rem 0; border-left: 3px solid #58a6ff; }
            .method { color: #3fb950; font-weight: bold; }
            .status { display: inline-block; padding: 0.2rem 0.6rem; border-radius: 3px; background: #238636; color: white; font-size: 0.85rem; }
        </style>
    </head>
    <body>
        <h1>🎵 YouTube/TikTok Download Proxy</h1>
        <p><span class="status">● ONLINE</span> Built with yt-dlp + Flask</p>
        
        <h2>📡 Endpoints</h2>
        
        <div class="endpoint">
            <p><span class="method">GET</span> <code>/search?q=query&limit=10</code></p>
            <p>Busca videos en YouTube</p>
            <pre>{
  "results": [
    {
      "id": "VIDEO_ID",
      "titulo": "Video Title",
      "artista": "Channel Name",
      "duracion": 180,
      "url": "URL_de_descarga",
      "imagen": "thumbnail_url"
    }
  ]
}</pre>
        </div>
        
        <div class="endpoint">
            <p><span class="method">GET</span> <code>/download?url=VIDEO_URL&format=mp3</code></p>
            <p>Descarga audio (mp3) o video (mp4)</p>
            <ul>
                <li><code>url</code>: URL de YouTube/TikTok/Instagram</li>
                <li><code>format</code>: "mp3" (audio) o "mp4" (video)</li>
                <li><code>quality</code>: "best", "720p", "480p", etc</li>
            </ul>
        </div>
        
        <div class="endpoint">
            <p><span class="method">GET</span> <code>/info?url=VIDEO_URL</code></p>
            <p>Obtiene info del video sin descargar</p>
        </div>
        
        <div class="endpoint">
            <p><span class="method">GET</span> <code>/health</code></p>
            <p>Health check para UptimeRobot</p>
        </div>
        
        <h2>🚀 Uso con curl</h2>
        <pre># Buscar
curl "https://tu-app.onrender.com/search?q=imagine+dragons"

# Descargar MP3
curl "https://tu-app.onrender.com/download?url=https://youtube.com/watch?v=abc&format=mp3" -O

# Info
curl "https://tu-app.onrender.com/info?url=https://youtube.com/watch?v=abc"</pre>
        
        <h2>⚙️ Plataformas Soportadas</h2>
        <ul>
            <li>✅ YouTube</li>
            <li>✅ TikTok</li>
            <li>✅ Instagram</li>
            <li>✅ Facebook</li>
            <li>✅ Twitter/X</li>
            <li>✅ SoundCloud</li>
            <li>✅ Y 1000+ más (via yt-dlp)</li>
        </ul>
        
        <h2>🔒 Límites</h2>
        <ul>
            <li>Rate limit: 20 requests/minuto por IP</li>
            <li>Duración máxima: 10 minutos</li>
            <li>Cache: 500 MB (limpieza automática)</li>
        </ul>
        
        <p style="margin-top: 2rem; color: #8b949e;">Desplegado en Render.com • Mantenido despierto con UptimeRobot</p>
    </body>
    </html>
    """
    return html

@app.route('/health')
def health():
    """Health check para UptimeRobot"""
    return jsonify({"status": "ok", "timestamp": time.time()})

@app.route('/search')
def search():
    """Buscar videos en YouTube"""
    ip = request.remote_addr
    if not check_rate_limit(ip):
        return jsonify({"error": "Rate limit exceeded"}), 429
    
    query = request.args.get('q', '').strip()
    limit = min(int(request.args.get('limit', 10)), 50)
    
    if not query:
        return jsonify({"error": "Missing query parameter 'q'"}), 400
    
    try:
        ydl_opts = make_ydl_opts({
            'extract_flat': True,
            'force_generic_extractor': False,
        })
        
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            search_url = f"ytsearch{limit}:{query}"
            info = ydl.extract_info(search_url, download=False)
            
            results = []
            for entry in info.get('entries', [])[:limit]:
                if not entry:
                    continue
                
                video_id = entry.get('id')
                results.append({
                    'id': video_id,
                    'titulo': entry.get('title', 'Sin título'),
                    'artista': entry.get('uploader', 'YouTube'),
                    'duracion': entry.get('duration', 0),
                    'url': f"{request.host_url}download?url=https://youtube.com/watch?v={video_id}&format=mp3",
                    'imagen': entry.get('thumbnail', '')
                })
            
            return jsonify({"results": results})
    
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route('/info')
def info():
    """Obtiene información del video sin descargar"""
    ip = request.remote_addr
    if not check_rate_limit(ip):
        return jsonify({"error": "Rate limit exceeded"}), 429
    
    url = request.args.get('url', '').strip()
    if not url:
        return jsonify({"error": "Missing 'url' parameter"}), 400
    
    try:
        ydl_opts = make_ydl_opts()
        
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=False)
            
            return jsonify({
                'id': info.get('id'),
                'title': info.get('title'),
                'uploader': info.get('uploader'),
                'duration': info.get('duration'),
                'thumbnail': info.get('thumbnail'),
                'view_count': info.get('view_count'),
                'like_count': info.get('like_count'),
                'description': info.get('description', '')[:500],
                'formats_available': len(info.get('formats', [])),
            })
    
    except Exception as e:
        return jsonify({"error": str(e)}), 500

def send_tracked_file(cache_file, cache_key, title, format_type):
    """Envía el archivo y expone X-File-Id para que el cliente confirme recepción con /verifyupload"""
    resp = send_file(
        cache_file,
        as_attachment=True,
        download_name=f"{title}.{format_type}"
    )
    resp.headers['X-File-Id'] = cache_key
    resp.headers['Access-Control-Expose-Headers'] = 'X-File-Id, Content-Disposition'
    return resp

def sha256_file(path):
    """Calcula SHA-256 de un archivo en disco"""
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(65536), b''):
            h.update(chunk)
    return h.hexdigest()

@app.route('/download')
def download():
    """Descarga audio (MP3) o video (MP4)"""
    ip = request.remote_addr
    if not check_rate_limit(ip):
        return jsonify({"error": "Rate limit exceeded"}), 429
    
    url = request.args.get('url', '').strip()
    format_type = request.args.get('format', 'mp3').lower()  # mp3 o mp4
    quality = request.args.get('quality', 'best').lower()
    
    if not url:
        return jsonify({"error": "Missing 'url' parameter"}), 400
    
    if format_type not in ['mp3', 'mp4']:
        return jsonify({"error": "format must be 'mp3' or 'mp4'"}), 400
    
    try:
        # Verificar duración antes de descargar
        with yt_dlp.YoutubeDL(make_ydl_opts()) as ydl:
            info = ydl.extract_info(url, download=False)
            duration = info.get('duration', 0)
            
            if duration > MAX_DURATION:
                return jsonify({"error": f"Video too long (max {MAX_DURATION//60} minutes)"}), 400
        
        # Cache key
        video_id = get_video_id(url)
        cache_key = f"{video_id}_{format_type}_{quality}"
        cache_file = CACHE_DIR / f"{cache_key}.{'mp3' if format_type == 'mp3' else 'mp4'}"
        
        # Si está en cache y es reciente, retornar
        if cache_file.exists() and (time.time() - cache_file.stat().st_mtime) < CACHE_TTL:
            return send_tracked_file(
                cache_file, cache_key, info.get('title', 'download'), format_type
            )
        
        # Descargar
        if format_type == 'mp3':
            ydl_opts = make_ydl_opts({
                'format': 'bestaudio/best',
                'postprocessors': [{
                    'key': 'FFmpegExtractAudio',
                    'preferredcodec': 'mp3',
                    'preferredquality': '192',
                }],
                'outtmpl': str(cache_file.with_suffix('')),
            })
        else:  # mp4
            if quality == 'best':
                format_str = 'bestvideo[ext=mp4]+bestaudio[ext=m4a]/best[ext=mp4]/best'
            elif quality == '720p':
                format_str = 'bestvideo[height<=720][ext=mp4]+bestaudio[ext=m4a]/best[height<=720]'
            elif quality == '480p':
                format_str = 'bestvideo[height<=480][ext=mp4]+bestaudio[ext=m4a]/best[height<=480]'
            else:
                format_str = 'best[ext=mp4]/best'
            
            ydl_opts = make_ydl_opts({
                'format': format_str,
                'outtmpl': str(cache_file.with_suffix('')),
            })
        
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            ydl.download([url])
        
        # Verificar que el archivo existe
        if not cache_file.exists():
            # Buscar el archivo generado (yt-dlp a veces agrega .mp3 o .mp4)
            for f in CACHE_DIR.glob(f"{cache_key}.*"):
                cache_file = f
                break
        
        if not cache_file.exists():
            return jsonify({"error": "Download failed"}), 500
        
        # Limpiar cache si es necesario
        threading.Thread(target=clean_cache, daemon=True).start()
        
        return send_tracked_file(
            cache_file, cache_key, info.get('title', 'download'), format_type
        )
    
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route('/verifyupload', methods=['POST', 'GET'])
def verify_upload():
    """Verifica que el cliente recibió el archivo completo (size + sha256) y lo borra del servidor"""
    data = request.get_json(silent=True) or {}
    file_id = (data.get('file_id') or request.args.get('file_id') or '').strip()
    size_raw = data.get('size') if 'size' in data else request.args.get('size')
    client_sha256 = (data.get('sha256') or request.args.get('sha256') or '').strip().lower()

    if not file_id:
        url = (data.get('url') or request.args.get('url') or '').strip()
        format_type = (data.get('format') or request.args.get('format') or 'mp3').lower()
        quality = (data.get('quality') or request.args.get('quality') or 'best').lower()
        if url:
            file_id = f"{get_video_id(url)}_{format_type}_{quality}"

    if not file_id or size_raw is None or not client_sha256:
        return jsonify({
            "verified": False,
            "deleted": False,
            "error": "Missing required fields: file_id (or url), size, sha256"
        }), 400

    # Evitar path traversal en file_id
    safe_id = "".join(c for c in file_id if c.isalnum() or c in "_-")
    if not safe_id or safe_id != file_id:
        return jsonify({"verified": False, "deleted": False, "error": "Invalid file_id"}), 400

    try:
        expected_size = int(size_raw)
    except (TypeError, ValueError):
        return jsonify({"verified": False, "deleted": False, "error": "Invalid size"}), 400

    matches = [f for f in CACHE_DIR.glob(f"{safe_id}.*") if f.is_file()]
    if not matches:
        return jsonify({"verified": False, "deleted": False, "error": "File not found"}), 404

    target = matches[0]
    actual_size = target.stat().st_size
    actual_sha256 = sha256_file(target)

    if expected_size != actual_size or client_sha256 != actual_sha256:
        return jsonify({
            "verified": False,
            "deleted": False,
            "error": "Verification failed: size or sha256 mismatch"
        }), 400

    try:
        target.unlink()
    except Exception as e:
        return jsonify({"verified": True, "deleted": False, "error": str(e)}), 500

    return jsonify({
        "verified": True,
        "deleted": True,
        "file_id": safe_id,
        "size": actual_size
    })

if __name__ == '__main__':
    # Render usa la variable PORT
    port = int(os.environ.get('PORT', 10000))
    app.run(host='0.0.0.0', port=port)
