"""Store pictures for the phone app: python tools/store_shots.py RAW_DIR ANDROID_WIDGET_PNG
RAW_DIR has today/week/calendar/habits/notes.png (402x874 at 3x, demo data). Writes ../store/phone/."""
import asyncio, base64, sys
from pathlib import Path
from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parents[1]
RAW, WIDGET, OUT = Path(sys.argv[1]), Path(sys.argv[2]), ROOT.parent / "store" / "phone"
uri = lambda p, m="image/png": f"data:{m};base64," + base64.b64encode(Path(p).read_bytes()).decode()
fonts = ROOT / "node_modules" / "@expo-google-fonts"
face = lambda n, p, st="normal": f"@font-face{{font-family:{n};font-style:{st};src:url({uri(next(fonts.glob(p)), 'font/ttf')})}}"
CSS = face("Cg", "cormorant-garamond/500Medium/*.ttf") + face("Cg", "cormorant-garamond/500Medium_Italic/*.ttf", "italic") + face("Itr", "inter/500Medium/*.ttf") + """
*{box-sizing:border-box;margin:0}body{width:100vw;height:100vh;overflow:hidden;background:#00050F;color:#EAF6FF;position:relative}
.bg{position:absolute;inset:0;background:radial-gradient(90% 45% at 78% 0,#0A4A78 0,#04244a 45%,transparent 100%),radial-gradient(80% 40% at 10% 100%,#06324f,transparent)}
.t{position:absolute;top:6.2vh;left:0;right:0;text-align:center;padding:0 5vw}
.k{font:500 2.7vw Itr;letter-spacing:.75vw;color:#E0B870;text-transform:uppercase}
h1{font:500 10.4vw/1.02 Cg;margin-top:1.4vh}h1 i{color:#22DDF2}
.p{position:absolute;left:50%;transform:translateX(-50%);top:24vh;width:78vw;border-radius:9vw;padding:1.1vw;background:linear-gradient(150deg,#F3D9A2,#8b6a35 30%,#3b2f1c 55%,#E0B870);box-shadow:0 0 14vw #0af3,0 4vw 9vw #000b}
.p img{display:block;width:100%;border-radius:8vw}
.w{position:absolute;left:3vw;right:3vw;top:36vh}.w img{width:100%;filter:drop-shadow(0 3vw 6vw #000c)}
"""
SLIDES = [("01-today", "today", "Today", "Your day,<br><i>in your pocket.</i>"), ("02-week", "week", "Week", "See the week<br><i>coming.</i>"),
          ("03-calendar", "calendar", "Calendar", "The whole month,<br><i>at a glance.</i>"), ("04-habits", "habits", "Habits", "Small things,<br><i>every day.</i>"),
          ("05-notes", "notes", "Notes", "Your notes,<br><i>wherever you are.</i>")]


def slide(img, k, h):
    return f"<style>{CSS}</style><div class=bg></div><div class=t><div class=k>{k}</div><h1>{h}</h1></div><div class=p><img src='{uri(RAW / (img + '.png'))}'></div>"


async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch()

        async def snap(html, w, h, out):
            pg = await b.new_page(viewport={"width": w, "height": h})
            await pg.set_content(html)
            await pg.wait_for_timeout(500)
            await pg.screenshot(path=str(out))
            await pg.close()
        for name, img, k, h in SLIDES:
            await snap(slide(img, k, h), 1206, 2622, OUT / "iphone" / f"{name}.png")
            await snap(slide(img, k, h), 1320, 2868, OUT / "iphone-6.9" / f"{name}.png")
            await snap(slide(img, k, h), 1080, 1920, OUT / "android" / f"{name}.png")
        await snap(f"<style>{CSS}</style><div class=bg></div><div class=t><div class=k>Home screen widget</div><h1>A little luxury<br><i>on your home screen.</i></h1></div><div class=w><img src='{uri(WIDGET)}'></div>",
                   1080, 1920, OUT / "android" / "06-widget.png")
        await snap(f"<style>{CSS} h1{{font-size:78px;margin:0}} .f{{position:absolute;left:56px;top:150px}} .f .k{{font-size:15px;letter-spacing:5px;margin-bottom:14px}} .g{{position:absolute;right:-24px;top:86px;width:500px;filter:drop-shadow(0 14px 34px #000c)}}</style><div class=bg></div><div class=f><div class=k>ToDo It</div><h1>Your day,<br><i>in your pocket.</i></h1></div><img class=g src='{uri(WIDGET)}'>",
                   1024, 500, OUT / "android" / "feature-graphic.png")
        await b.close()

asyncio.run(main())
from PIL import Image  # noqa: E402
Image.open(ROOT / "assets" / "icon.png").convert("RGBA").resize((512, 512), Image.LANCZOS).save(OUT / "android" / "icon-512.png")
for f in OUT.rglob("*.png"):  # stores want no transparency (except the icon)
    if f.name != "icon-512.png":
        Image.open(f).convert("RGB").save(f, optimize=True)
