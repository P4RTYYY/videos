"""Publish a finished video to https://p4rtyyy.github.io/videos/

python D:/math/video-site/publish.py VIDEO --slug my-film --title "My Film" --text "One line." [--poster-at 5] [--credits credits.html] [--no-push]

Makes a phone-sized copy and a poster, puts the video at the top of the page, commits and pushes.
Using an existing slug replaces that video in place. --credits is an HTML fragment for the footer.
"""
import argparse, hashlib, html, json, re, subprocess, sys
from pathlib import Path

SITE = Path(__file__).resolve().parent
LIMIT = 95 * 1024 * 1024  # GitHub rejects files over 100 MB


def run(*cmd):
    return subprocess.run([str(c) for c in cmd], check=True, stdout=subprocess.PIPE, text=True, encoding="utf-8").stdout


def git(*args):
    return run("git", "-C", SITE, *args)


def put(page, name, block, marker):
    """Replace the named block, or insert it right after the marker."""
    block = f"<!-- {name} -->\n{block}\n<!-- /{name} -->"
    old = re.compile(rf"<!-- {re.escape(name)} -->.*?<!-- /{re.escape(name)} -->", re.S)
    if old.search(page):
        return old.sub(lambda _: block, page)
    if page.count(marker) != 1:
        sys.exit(f"index.html must contain {marker} exactly once")
    return page.replace(marker, f"{marker}\n{block}")


p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
p.add_argument("video", type=Path)
p.add_argument("--slug", required=True)
p.add_argument("--title", required=True)
p.add_argument("--text", required=True)
p.add_argument("--poster-at", type=float, help="seconds; default is 40%% of the way in")
p.add_argument("--credits", type=Path)
p.add_argument("--no-push", action="store_true", help="commit only")
a = p.parse_args()

if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", a.slug):
    sys.exit("slug must be lowercase words joined by hyphens")
if not a.video.is_file():
    sys.exit(f"no such video: {a.video}")
credits = a.credits.read_text(encoding="utf-8").strip() if a.credits else None
if git("status", "--porcelain").strip():
    sys.exit("the site folder has uncommitted changes; commit or undo them first")
if not a.no_push:
    git("pull", "--rebase", "--quiet")

info = json.loads(run("ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                      "stream=width,height:format=duration", "-of", "json", a.video))
secs = float(info["format"]["duration"])

out = SITE / "videos" / f"{a.slug}.mp4"
tmp = out.with_suffix(".tmp.mp4")
try:
    # Fit inside 1920 px, keep the shape, and put the index first so phones can start at once.
    run("ffmpeg", "-v", "error", "-nostdin", "-y", "-i", a.video, "-map", "0:v:0", "-map", "0:a:0?",
        "-vf", "scale='min(1920,iw)':'min(1920,ih)':force_original_aspect_ratio=decrease:force_divisible_by=2",
        "-c:v", "libx264", "-preset", "medium", "-crf", "23", "-maxrate", "5M", "-bufsize", "10M",
        "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", tmp)
    size = tmp.stat().st_size
    if size > LIMIT:
        sys.exit(f"the phone copy is {size / 1e6:.0f} MB; GitHub allows 100 MB per file")
    tmp.replace(out)
finally:
    tmp.unlink(missing_ok=True)

w, h = map(int, run("ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                    "stream=width,height", "-of", "csv=p=0", out).strip().strip(",").split(","))
at = a.poster_at if a.poster_at is not None else secs * 0.4
run("ffmpeg", "-v", "error", "-nostdin", "-y", "-ss", at, "-i", out, "-frames:v", "1",
    "-vf", f"scale={1280 if w > h else 720}:-2", "-q:v", "4", SITE / "posters" / f"{a.slug}.jpg")

length = f"{round(secs)} seconds" if secs < 90 else f"{int(secs // 60)} min {int(secs % 60)} s"
title, text = html.escape(a.title), html.escape(a.text)
v = hashlib.sha256(out.read_bytes()).hexdigest()[:8]  # new address when replaced, so phones skip the old copy
article = f"""<article>
<video style="aspect-ratio:{w}/{h}" controls playsinline preload="none" poster="posters/{a.slug}.jpg?v={v}" src="videos/{a.slug}.mp4?v={v}" aria-label="{title}"></video>
<h2>{title}</h2>
<p>{length}. {text}</p>
<a class="save" href="videos/{a.slug}.mp4?v={v}" download="{a.slug}.mp4">Download ({max(1, round(size / 1e6))} MB)</a>
</article>"""

index = SITE / "index.html"
page = put(index.read_text(encoding="utf-8"), f"video:{a.slug}", article, "<!-- videos -->")
if credits:
    page = put(page, f"credits:{a.slug}", f"<details><summary>Credits for {title}</summary>\n{credits}\n</details>", "<!-- credits -->")
index.write_text(page, encoding="utf-8", newline="\n")

git("add", "index.html", f"videos/{a.slug}.mp4", f"posters/{a.slug}.jpg")
git("commit", "-qm", f"Publish {a.title}")
if not a.no_push:
    git("push", "--quiet")
total = sum(f.stat().st_size for f in (SITE / "videos").iterdir())
print(f"{'Committed' if a.no_push else 'Pushed'} {a.slug}: {size / 1e6:.1f} MB, {w}x{h}, {length}. All videos: {total / 1e6:.0f} MB (GitHub Pages allows about 1000).")
