import os
from urllib.parse import urljoin, quote, unquote
import requests
from flask import Flask, render_template, request, jsonify, Response, stream_with_context
import providers.tioanime as tioanime
import providers.jkanime as jkanime
from library import (
    all_anime, get, update, sync_anime_status, remove,
    get_global_tags, create_global_tag, delete_global_tag, set_anime_tags
)
from player import play
from providers.resolvers import resolve

from main import (
    buscar_en_jkanime_robusto,
    son_titulos_similares,
    extraer_numero_temporada_texto,
    obtener_episodios_unificados,
    obtener_servidores_combinados,
    verificar_nuevos_capitulos,
)

app = Flask(__name__)

DEFAULT_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/library")
def api_library():
    filtro = request.args.get("filter", "watching")
    tag = request.args.get("tag", "").strip()

    animes = all_anime()
    if filtro == "completed":
        animes = [
            a for a in animes
            if a.get("is_completed", True)
            and a.get("total_episodes", 0) > 0
            and a.get("episode", 0) >= a.get("total_episodes", 0)
        ]
    elif filtro == "tag" and tag:
        animes = [a for a in animes if tag in a.get("tags", [])]
    else:
        animes = [
            a for a in animes
            if not (
                a.get("is_completed", True)
                and a.get("total_episodes", 0) > 0
                and a.get("episode", 0) >= a.get("total_episodes", 0)
            )
        ]

    return jsonify({"animes": animes, "tags": get_global_tags()})


@app.route("/api/sync", methods=["POST"])
def api_sync():
    verificar_nuevos_capitulos()
    return jsonify({"ok": True})


@app.route("/api/search")
def api_search():
    query = request.args.get("q", "").strip()
    if not query:
        return jsonify({"results": []})

    resultados_agrupados = []

    try:
        for a in (tioanime.search(query) or []):
            resultados_agrupados.append({
                "title": a.title,
                "providers": ["TioAnime"],
                "slug_tio": a.slug,
                "slug_jk": None,
            })
    except Exception:
        pass

    try:
        for a in buscar_en_jkanime_robusto(query):
            agregado = False
            for item in resultados_agrupados:
                t_item = extraer_numero_temporada_texto(item["title"])
                t_jk = extraer_numero_temporada_texto(a.title)
                if son_titulos_similares(a.title, item["title"]) and t_item == t_jk:
                    if "JKAnime" not in item["providers"]:
                        item["providers"].append("JKAnime")
                        item["slug_jk"] = a.slug
                    agregado = True
                    break
            if not agregado:
                resultados_agrupados.append({
                    "title": a.title,
                    "providers": ["JKAnime"],
                    "slug_tio": None,
                    "slug_jk": a.slug,
                })
    except Exception:
        pass

    return jsonify({"results": resultados_agrupados})


@app.route("/api/anime/details", methods=["POST"])
def api_anime_details():
    data = request.json or {}
    slug_tio = data.get("slug_tio")
    slug_jk = data.get("slug_jk")
    slug_guardado = data.get("slug")

    if slug_guardado and not slug_tio and not slug_jk:
        info_tio = tioanime.get_anime(slug_guardado)
        if info_tio and info_tio.episodes:
            slug_tio = slug_guardado
            title = info_tio.title
            episodios = sorted(info_tio.episodes)
            is_completed = getattr(info_tio, "is_completed", True)
        else:
            info_jk = jkanime.get_anime(slug_guardado)
            if not info_jk:
                return jsonify({"error": "No se encontró información del anime"}), 404
            slug_jk = slug_guardado
            title = info_jk.title
            episodios = sorted(info_jk.episodes)
            is_completed = getattr(info_jk, "is_completed", True)

        if episodios:
            sync_anime_status(slug_guardado, max(episodios), is_completed)
    else:
        seleccion = {
            "slug_tio": slug_tio,
            "slug_jk": slug_jk,
            "title": data.get("title", ""),
        }
        episodios, is_completed = obtener_episodios_unificados(seleccion)
        title = data.get("title", "")

    slug_principal = slug_tio or slug_jk
    progreso = get(slug_principal) or {}

    return jsonify({
        "slug_principal": slug_principal,
        "slug_tio": slug_tio,
        "slug_jk": slug_jk,
        "title": title,
        "episodes": episodios,
        "is_completed": is_completed,
        "watched_episode": progreso.get("episode"),
        "tags": progreso.get("tags", []),
        "global_tags": get_global_tags(),
    })


@app.route("/api/servers", methods=["POST"])
def api_servers():
    data = request.json or {}
    slug_tio = data.get("slug_tio")
    slug_jk = data.get("slug_jk")
    title = data.get("title", "")
    episodio = int(data.get("episode", 1))
    total_eps = int(data.get("total_episodes", 0))
    is_completed = bool(data.get("is_completed", True))

    slug_principal = slug_tio or slug_jk
    update(slug_principal, title, episodio, total_episodes=total_eps, is_completed=is_completed)

    servidores_raw = obtener_servidores_combinados(slug_tio, slug_jk, title, episodio)
    soportados = ("voe", "yourupload", "desu", "magi", "sw", "stape", "nika", "playmudos")
    filtrados, urls_vistas = [], set()

    for s in servidores_raw:
        nom, url = s.name.lower(), s.url.lower()
        if "mega" in nom or "mega" in url or "mega.nz" in url:
            continue
        if any(p in nom for p in soportados) and s.url not in urls_vistas:
            urls_vistas.add(s.url)
            filtrados.append({"name": s.name, "url": s.url})

    return jsonify({"servers": filtrados})


@app.route("/api/resolve", methods=["POST"])
def api_resolve():
    """Resuelve el enlace directo (.m3u8 o .mp4) y devuelve la URL lista para el reproductor web."""
    data = request.json or {}
    name = data.get("name", "")
    url_embed = data.get("url", "")

    class ServerObj:
        def __init__(self, n, u):
            self.name = n
            self.url = u

    try:
        stream = resolve(ServerObj(name, url_embed))
        if not stream:
            return jsonify({"ok": False, "error": "No se pudo extraer el enlace de video."})

        stream_url = stream["url"] if isinstance(stream, dict) else stream
        ref = (stream.get("referer") if isinstance(stream, dict) else None) or "https://jkanime.net/"
        is_hls = ".m3u8" in stream_url.lower()
        proxied_url = f"/api/proxy?url={quote(stream_url, safe='')}&ref={quote(ref, safe='')}"

        return jsonify({
            "ok": True,
            "stream_url": stream_url,
            "referer": ref,
            "proxied_url": proxied_url,
            "is_hls": is_hls,
        })
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)})


@app.route("/api/proxy")
def api_proxy():
    """Proxy transparente con Referer, Range y reescritura de manifiestos HLS (.m3u8)."""
    target_url = unquote(request.args.get("url", ""))
    referer = unquote(request.args.get("ref", "https://jkanime.net/"))

    if not target_url:
        return "Missing URL", 400

    headers = {
        "User-Agent": DEFAULT_UA,
        "Referer": referer,
    }
    if "Range" in request.headers:
        headers["Range"] = request.headers["Range"]

    try:
        upstream = requests.get(target_url, headers=headers, stream=True, timeout=15)
    except Exception as e:
        return f"Upstream error: {e}", 502

    content_type = upstream.headers.get("Content-Type", "application/octet-stream")
    is_m3u8 = (
        ".m3u8" in target_url.lower()
        or "mpegurl" in content_type.lower()
    )

    # Si es un manifiesto HLS (.m3u8), reescribir sus líneas para que cada segmento .ts pase por el proxy
    if is_m3u8:
        text = upstream.text
        rewritten_lines = []
        for line in text.splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                # Reescribir URI="..." dentro de etiquetas como #EXT-X-KEY o #EXT-X-MAP
                if 'URI="' in stripped:
                    parts = stripped.split('URI="')
                    new_line = parts[0]
                    for part in parts[1:]:
                        uri_val, rest = part.split('"', 1)
                        abs_uri = urljoin(target_url, uri_val)
                        proxied_uri = f"/api/proxy?url={quote(abs_uri, safe='')}&ref={quote(referer, safe='')}"
                        new_line += f'URI="{proxied_uri}"{rest}'
                    rewritten_lines.append(new_line)
                else:
                    rewritten_lines.append(line)
            else:
                abs_url = urljoin(target_url, stripped)
                proxied_seg = f"/api/proxy?url={quote(abs_url, safe='')}&ref={quote(referer, safe='')}"
                rewritten_lines.append(proxied_seg)

        body = "\n".join(rewritten_lines)
        return Response(
            body,
            status=upstream.status_code,
            content_type="application/vnd.apple.mpegurl",
            headers={"Access-Control-Allow-Origin": "*"},
        )

    # Para archivos MP4 o segmentos .ts, hacer streaming directo soportando adelantado (Range)
    resp_headers = {
        "Access-Control-Allow-Origin": "*",
        "Accept-Ranges": upstream.headers.get("Accept-Ranges", "bytes"),
    }
    for h in ("Content-Length", "Content-Range"):
        if h in upstream.headers:
            resp_headers[h] = upstream.headers[h]

    return Response(
        stream_with_context(upstream.iter_content(chunk_size=65536)),
        status=upstream.status_code,
        content_type=content_type,
        headers=resp_headers,
    )


@app.route("/api/play_mpv", methods=["POST"])
def api_play_mpv():
    """Respaldo opcional para abrir el enlace en MPV externo."""
    data = request.json or {}
    stream_url = data.get("stream_url")
    ref = data.get("referer") or "https://jkanime.net/"
    if not stream_url:
        return jsonify({"ok": False, "error": "No hay stream activo."})
    ok = play(stream_url, ref)
    return jsonify({"ok": bool(ok)})


@app.route("/api/anime/tags", methods=["POST"])
def api_anime_tags():
    data = request.json or {}
    slug = data.get("slug")
    tags = data.get("tags", [])
    set_anime_tags(slug, tags)
    return jsonify({"ok": True, "tags": tags})


@app.route("/api/tags", methods=["POST", "DELETE"])
def api_tags():
    data = request.json or {}
    name = data.get("name", "").strip()
    if not name:
        return jsonify({"ok": False})

    if request.method == "POST":
        create_global_tag(name)
    elif request.method == "DELETE":
        delete_global_tag(name)

    return jsonify({"ok": True, "tags": get_global_tags()})


@app.route("/api/anime/delete", methods=["POST"])
def api_anime_delete():
    data = request.json or {}
    slug = data.get("slug")
    if slug:
        remove(slug)
    return jsonify({"ok": True})


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=True, threaded=True)