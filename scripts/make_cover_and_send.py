#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成每日新闻封面（1072x1448，适配 Kindle 2026 入门款 6 英寸 300ppi）并发送到 Kindle。
环境变量：SMTP_HOST SMTP_PORT SMTP_USERNAME SMTP_PASSWORD KINDLE_EMAIL CONFIG_JSON
可选：COVER_TITLE（默认 每日晨报）、COVER_SOURCE（只从这个标题的源取图，如 中国新闻网）"""
import glob, io, json, os, re, smtplib, ssl, zipfile
from datetime import date
from email.message import EmailMessage
from pathlib import Path

import requests
from PIL import Image, ImageDraw, ImageFont, ImageOps

W, H = 1072, 1448
INK, GREY = (17, 17, 17), (110, 110, 110)
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"}


def log(*a):
    print(*a, flush=True)


def cjk_font(size, bold=False):
    paths = [p for p in [
        "/usr/share/fonts/opentype/noto/NotoSansCJK-%s.ttc" % ("Bold" if bold else "Regular"),
        "/usr/share/fonts/truetype/noto/NotoSansCJK-%s.ttc" % ("Bold" if bold else "Regular"),
    ] if os.path.exists(p)]
    for p in glob.glob("/usr/share/fonts/**/*.tt[cf]", recursive=True):
        if os.path.basename(p) not in [os.path.basename(x) for x in paths]:
            paths.append(p)
    for p in paths:
        if p.endswith(".ttc"):
            for idx in range(8):
                try:
                    f = ImageFont.truetype(p, size, index=idx)
                except Exception:
                    break
                try:
                    name = " ".join(map(str, f.getname()))
                except Exception:
                    name = ""
                if "SC" in name:
                    return f
            continue
        try:
            return ImageFont.truetype(p, size)
        except Exception:
            pass
    log("WARN: 未找到中文字体，中文会变方块")
    return ImageFont.load_default()


def center_text(dr, text, y, font, fill=INK):
    b = dr.textbbox((0, 0), text, font=font)
    dr.text(((W - (b[2] - b[0])) / 2 - b[0], y), text, font=font, fill=fill)


def load_config():
    raw = os.environ.get("CONFIG_JSON")
    if not raw:
        f = Path("config.json")
        raw = f.read_text(encoding="utf-8") if f.exists() else "{}"
    return json.loads(raw)


IMG_RE = re.compile(r'<img[^>]+src=["\']([^"\']+)["\']', re.I)


def img_from_html(html):
    for m in IMG_RE.finditer(html or ""):
        u = m.group(1)
        u = "https:" + u if u.startswith("//") else u
        if u.startswith("http"):
            return u
    return None


def img_from_entry(e):
    for k in ("media_content", "media_thumbnail"):
        for m in e.get(k, []) or []:
            if m.get("url"):
                return m["url"]
    for l in e.get("links", []) or []:
        if (l.get("type") or "").startswith("image/") and l.get("href"):
            return l["href"]
    for enc in e.get("enclosures", []) or []:
        if (enc.get("type") or "").startswith("image/") and enc.get("href"):
            return enc["href"]
    for c in e.get("content", []) or []:
        u = img_from_html(c.get("value", ""))
        if u:
            return u
    return img_from_html(e.get("summary", ""))


def img_from_page(url):
    try:
        r = requests.get(url, headers=UA, timeout=20)
        r.encoding = r.apparent_encoding or "utf-8"
        html = r.text
    except Exception as ex:
        log("  页面抓取失败", url, ex)
        return None
    for pat in (r'property=["\']og:image["\'][^>]+content=["\']([^"\']+)',
                r'content=["\']([^"\']+)["\'][^>]+property=["\']og:image',
                r'name=["\']twitter:image["\'][^>]+content=["\']([^"\']+)'):
        m = re.search(pat, html, re.I)
        if m:
            u = m.group(1).strip()
            return "https:" + u if u.startswith("//") else u
    return img_from_html(html)


def download(url):
    r = requests.get(url, headers=UA, timeout=25)
    r.raise_for_status()
    if len(r.content) < 8000:
        return None
    im = Image.open(io.BytesIO(r.content))
    im.load()
    if im.width < 400 or im.height < 250:
        return None
    return im.convert("RGB")


def pick_article(cfg):
    import feedparser
    only = os.environ.get("COVER_SOURCE", "").strip()
    for s in cfg.get("body", []):
        if s.get("type") != "rss":
            continue
        name, url = s.get("title") or "网络", s.get("src")
        if only and only not in name:
            log("跳过源(非 COVER_SOURCE):", name)
            continue
        try:
            feed = feedparser.parse(url)
        except Exception as ex:
            log("feed 失败", url, ex)
            continue
        for e in (feed.entries or [])[:8]:
            title = re.sub(r"\s+", " ", e.get("title", "")).strip()
            cand = img_from_entry(e) or (img_from_page(e.get("link", "")) if e.get("link") else None)
            if not cand:
                continue
            try:
                im = download(cand)
            except Exception as ex:
                log("  图下载失败", cand, ex)
                im = None
            if im is None:
                continue
            log("封面素材: [%s] %s  <- %s" % (name, title, cand))
            return {"title": title, "source": name, "image": im}
    return None


def compose(title, headline, source, d, im):
    cover = Image.new("RGB", (W, H), (255, 255, 255))
    dr = ImageDraw.Draw(cover)
    center_text(dr, title, 72, cjk_font(132, True))
    dr.line([(60, 322), (W - 60, 322)], fill=INK, width=3)
    bw, bh = 834, 673
    fitted = ImageOps.fit(im, (bw, bh), method=Image.LANCZOS, centering=(0.5, 0.35))
    cover.paste(fitted, ((W - bw) // 2, 377))
    size = 44
    f = cjk_font(size, True)
    while size > 28 and dr.textbbox((0, 0), headline, font=f)[2] > 940:
        size -= 2
        f = cjk_font(size, True)
    if dr.textbbox((0, 0), headline, font=f)[2] > 940:
        mid = len(headline) // 2
        center_text(dr, headline[:mid], 1108, f)
        center_text(dr, headline[mid:], 1108 + size + 14, f)
        y_src = 1108 + 2 * (size + 14) + 14
    else:
        center_text(dr, headline, 1108, f)
        y_src = 1196
    center_text(dr, "图片来源 " + source, y_src, cjk_font(30), GREY)
    dr.line([(60, 1304), (W - 60, 1304)], fill=INK, width=3)
    center_text(dr, "%d年%d月%d日" % (d.year, d.month, d.day), 1348, cjk_font(38, True))
    return cover


def patch_epub(epub_path, cover_img):
    with zipfile.ZipFile(epub_path) as z:
        files = {n: z.read(n) for n in z.namelist()}
    opf_name = next(n for n in files if n.endswith(".opf"))
    opf = files[opf_name].decode("utf-8", "ignore")
    base = os.path.dirname(opf_name)
    href = None
    m = re.search(r'<item\b[^>]*properties="[^"]*cover-image[^"]*"[^>]*>', opf)
    if m:
        href = (re.search(r'href="([^"]+)"', m.group(0)) or [None, None])[1]
    if not href:
        mm = re.search(r'<meta[^>]+name="cover"[^>]+content="([^"]+)"', opf)
        if mm:
            it = re.search(r'<item\b[^>]*id="%s"[^>]*>' % re.escape(mm.group(1)), opf)
            if it:
                href = (re.search(r'href="([^"]+)"', it.group(0)) or [None, None])[1]
    if not href:
        cands = [n for n in files if re.search(r"cover.*\.(jpe?g|png)$", n, re.I)]
        if cands:
            href = os.path.relpath(cands[0], base).replace("\\", "/")
    if not href:
        raise RuntimeError("找不到封面图")
    cover_path = os.path.normpath(os.path.join(base, href)).replace("\\", "/")
    buf = io.BytesIO()
    if cover_path.lower().endswith(".png"):
        cover_img.save(buf, "PNG", optimize=True)
    else:
        cover_img.save(buf, "JPEG", quality=90)
    files[cover_path] = buf.getvalue()
    log("封面已替换:", cover_path, len(buf.getvalue()) // 1024, "KB")

    fn = os.path.basename(cover_path)
    for n, data in list(files.items()):
        if not n.lower().endswith((".xhtml", ".html", ".htm")):
            continue
        txt = data.decode("utf-8", "ignore")
        if fn not in txt:
            continue
        mm = re.search(r'<img[^>]+src=["\']([^"\']*%s)["\']' % re.escape(fn), txt)
        src = mm.group(1) if mm else os.path.relpath(cover_path, os.path.dirname(n)).replace("\\", "/")
        tpl = ('<?xml version="1.0" encoding="utf-8"?>\n<!DOCTYPE html>\n'
               '<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops">'
               '<head><meta charset="utf-8"/><title>Cover</title><style type="text/css">'
               'html,body{margin:0;padding:0;height:100%;}img{display:block;width:100%;height:auto;'
               'margin:0;padding:0;}</style></head><body><div style="margin:0;padding:0;">'
               '<img src="@SRC@" alt="cover"/></div></body></html>')
        files[n] = tpl.replace("@SRC@", src).encode("utf-8")
        log("封面页已重写:", n)

    tmp = epub_path + ".tmp"
    with zipfile.ZipFile(tmp, "w") as z:
        if "mimetype" in files:
            z.writestr(zipfile.ZipInfo("mimetype"), files["mimetype"], compress_type=zipfile.ZIP_STORED)
        for n, data in files.items():
            if n == "mimetype":
                continue
            z.writestr(n, data, compress_type=zipfile.ZIP_DEFLATED)
    os.replace(tmp, epub_path)


def send_to_kindle(epub_path, today):
    host = os.environ["SMTP_HOST"]
    port = int(os.environ.get("SMTP_PORT", "587"))
    user, pw = os.environ["SMTP_USERNAME"], os.environ["SMTP_PASSWORD"]
    to = os.environ["KINDLE_EMAIL"]
    msg = EmailMessage()
    msg["Subject"] = "每日新闻 %s" % today.strftime("%Y-%m-%d")
    msg["From"], msg["To"] = user, to
    msg.set_content("今日简报见附件。")
    with open(epub_path, "rb") as f:
        msg.add_attachment(f.read(), maintype="application", subtype="epub+zip",
                           filename=os.path.basename(epub_path))
    if port == 465:
        with smtplib.SMTP_SSL(host, port, timeout=60, context=ssl.create_default_context()) as s:
            s.login(user, pw); s.send_message(msg)
    else:
        with smtplib.SMTP(host, port, timeout=60) as s:
            s.starttls(context=ssl.create_default_context()); s.login(user, pw); s.send_message(msg)
    log("Email sent successfully ->", to)


def main():
    today = date.today()
    epubs = sorted(glob.glob("output/*.epub"), key=os.path.getmtime)
    if not epubs:
        log("没有新生成的 EPUB（今天可能没有新文章），跳过本次发送")
        return
    epub = epubs[-1]
    log("目标 EPUB:", epub)
    try:
        art = pick_article(load_config())
        if art:
            cover = compose(os.environ.get("COVER_TITLE", "每日晨报"), art["title"],
                            art["source"], today, art["image"])
            cover.save("output/cover_preview.jpg", quality=88)
            patch_epub(epub, cover)
        else:
            log("WARN: 没找到可用配图，跳过封面替换")
    except Exception as ex:
        log("WARN: 封面生成失败，按原封面发送:", repr(ex))
    send_to_kindle(epub, today)


if __name__ == "__main__":
    main()
