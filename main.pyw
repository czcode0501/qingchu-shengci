# -*- coding: utf-8 -*-
"""思培背单词 — 基于记忆曲线的生词本与测验软件"""
import colorsys
import datetime
import json
import os
import re
import random
import shutil
import subprocess
import sys
import threading
import traceback
import tkinter as tk
from tkinter import ttk, messagebox, filedialog

try:
    from tkinterdnd2 import TkinterDnD, DND_FILES
    BASE_TK = TkinterDnD.Tk
    HAS_DND = True
except ImportError:
    BASE_TK = tk.Tk
    DND_FILES = None
    HAS_DND = False

APP_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_FILE = os.path.join(APP_DIR, "words.json")
DEBUG_LOG = os.path.join(APP_DIR, "debug.log")


def app_log(msg):
    """诊断日志：记录关键操作和异常，便于排查"""
    try:
        with open(DEBUG_LOG, "a", encoding="utf-8") as fp:
            fp.write("%s %s\n" % (datetime.datetime.now().strftime("%m-%d %H:%M:%S"), msg))
    except OSError:
        pass

# 复习间隔（天）：第1次答对后1天，之后2、4、7、15、30、60天
INTERVALS = [1, 2, 4, 7, 15, 30, 60]
MASTER_LEVEL = 6  # 达到该等级视为已掌握

PALETTE_DEFAULT = {"BG": "#FAFAF7", "CARD": "#FFFFFF", "FG": "#2C2C2A", "MUTED": "#77766F",
                   "ACCENT": "#185FA5", "GREEN": "#3B6D11", "RED": "#A32D2D", "BORDER": "#D3D1C7"}
BG = PALETTE_DEFAULT["BG"]
CARD = PALETTE_DEFAULT["CARD"]
FG = PALETTE_DEFAULT["FG"]
MUTED = PALETTE_DEFAULT["MUTED"]
ACCENT = PALETTE_DEFAULT["ACCENT"]
GREEN = PALETTE_DEFAULT["GREEN"]
RED = PALETTE_DEFAULT["RED"]
BORDER = PALETTE_DEFAULT["BORDER"]


def _clamp(v):
    return max(0, min(255, int(v)))


def _parse_hex(c):
    return int(c[1:3], 16), int(c[3:5], 16), int(c[5:7], 16)


def blend(c1, c2, t):
    """把颜色 c1 向 c2 混合 t（0~1）"""
    r1, g1, b1 = _parse_hex(c1)
    r2, g2, b2 = _parse_hex(c2)
    return "#%02X%02X%02X" % (_clamp(r1 + (r2 - r1) * t),
                              _clamp(g1 + (g2 - g1) * t),
                              _clamp(b1 + (b2 - b1) * t))


def luminance(c):
    r, g, b = _parse_hex(c)
    return 0.299 * r + 0.587 * g + 0.114 * b


def apply_image_palette(r, g, b):
    """根据背景图的平均颜色生成整套配色：浅图配深色字，深图配浅色字"""
    global BG, CARD, FG, MUTED, ACCENT, GREEN, RED, BORDER
    base = "#%02X%02X%02X" % (_clamp(r), _clamp(g), _clamp(b))
    if luminance(base) >= 128:  # 浅色背景 → 文字用同色系深色版
        BG = blend(base, "#FFFFFF", 0.80)
        CARD = blend(base, "#FFFFFF", 0.92)
        FG = blend(base, "#000000", 0.78)
        MUTED = blend(base, "#000000", 0.50)
        BORDER = blend(base, "#000000", 0.30)
        ACCENT = blend(base, "#000000", 0.62)
        GREEN = "#3B6D11"
        RED = "#A32D2D"
    else:  # 深色背景 → 文字用同色系浅色版
        BG = blend(base, "#000000", 0.30)
        CARD = blend(base, "#FFFFFF", 0.10)
        FG = blend(base, "#FFFFFF", 0.88)
        MUTED = blend(base, "#FFFFFF", 0.58)
        BORDER = blend(base, "#FFFFFF", 0.38)
        ACCENT = blend(base, "#FFFFFF", 0.72)
        GREEN = "#A5D178"
        RED = "#F1A0A0"


def _hsv_hex(h, s, v):
    r, g, b = colorsys.hsv_to_rgb(h % 1.0, max(0.0, min(1.0, s)), max(0.0, min(1.0, v)))
    return "#%02X%02X%02X" % (int(r * 255), int(g * 255), int(b * 255))


def _vivid_rgb(rgb, s_mul=1.0, v=0.9):
    """把基准色调成鲜艳的霓虹色"""
    h, s, _ = colorsys.rgb_to_hsv(*[x / 255.0 for x in rgb])
    s = min(1.0, max(0.55, s * 2.0) * s_mul)
    r, g, b = colorsys.hsv_to_rgb(h, s, max(0.0, min(1.0, v)))
    return (int(r * 255), int(g * 255), int(b * 255))


def _dark_rgb(rgb):
    """同色系的深色玻璃底色"""
    h, s, _ = colorsys.rgb_to_hsv(*[x / 255.0 for x in rgb])
    r, g, b = colorsys.hsv_to_rgb(h, min(0.9, max(0.35, s * 1.5)), 0.17)
    return (int(r * 255), int(g * 255), int(b * 255))


def glass_pill(w, h, rim, tint, bg=None, bg_color="#FAFAF7"):
    """霓虹玻璃胶囊按钮：四角是真实背景照片，胶囊内是磨砂深色玻璃，
    边缘是发光描边 —— 整张图作为按钮贴图，视觉上按钮被抠出来浮在照片上"""
    from PIL import Image, ImageDraw, ImageFilter
    w, h = max(w, 8), max(h, 8)
    if bg is not None:
        base = bg.convert("RGB").resize((w, h))
    else:
        base = Image.new("RGB", (w, h), _parse_hex(bg_color))
    img = base.convert("RGBA")
    inset = 3
    radius = (h - 2 * inset) // 2
    box = [inset, inset, w - 1 - inset, h - 1 - inset]
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).rounded_rectangle(box, radius=radius, fill=255)
    inner = base.filter(ImageFilter.GaussianBlur(5))
    inner = Image.blend(inner, Image.new("RGB", (w, h), tint), 0.70)
    img.paste(inner, (0, 0), mask)
    ov = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    d.rounded_rectangle([inset - 2, inset - 2, w + 1 - inset, h + 1 - inset],
                        radius=radius + 2, outline=rim + (70,), width=3)
    d.rounded_rectangle(box, radius=radius, outline=rim + (235,), width=2)
    d.rounded_rectangle([inset + 2, inset + 2, w - 3 - inset, h - 3 - inset],
                        radius=max(1, radius - 2), outline=(255, 255, 255, 34), width=1)
    return Image.alpha_composite(img, ov)


def reset_palette():
    global BG, CARD, FG, MUTED, ACCENT, GREEN, RED, BORDER
    BG = PALETTE_DEFAULT["BG"]
    CARD = PALETTE_DEFAULT["CARD"]
    FG = PALETTE_DEFAULT["FG"]
    MUTED = PALETTE_DEFAULT["MUTED"]
    ACCENT = PALETTE_DEFAULT["ACCENT"]
    GREEN = PALETTE_DEFAULT["GREEN"]
    RED = PALETTE_DEFAULT["RED"]
    BORDER = PALETTE_DEFAULT["BORDER"]


def f(size=11, bold=False):
    return ("Microsoft YaHei UI", size, "bold" if bold else "normal")


def today():
    return datetime.date.today().isoformat()


# ---------------- 核心逻辑（与界面无关） ----------------

def norm_text(s):
    """去掉空格和标点，转小写，用于答案比对"""
    return re.sub(r"[\s，。；、,.;:！!？?（）()【】\[\]\"'“”·…\-—/]", "", s or "").lower()


def is_correct(answer, word):
    """答案命中任一关键词，或答案本身出现在释义里，判为正确"""
    a = norm_text(answer)
    if not a:
        return False
    for kw in word.get("keywords", []):
        k = norm_text(kw)
        if k and k in a:
            return True
    m = norm_text(word.get("meaning", ""))
    if len(a) >= 2 and a in m:
        return True
    return False


def apply_correct(word, wrong_this_session=False):
    """答对：等级+1并按间隔安排下次复习；本轮曾答错的词只安排明天复习"""
    if wrong_this_session:
        word["level"] = 0
        days = 1
    else:
        word["level"] = min(word.get("level", 0) + 1, len(INTERVALS))
        days = INTERVALS[word["level"] - 1]
    word["due"] = (datetime.date.today() + datetime.timedelta(days=days)).isoformat()
    word["right_count"] = word.get("right_count", 0) + 1


def apply_wrong(word):
    """答错：等级清零，今天继续考"""
    word["level"] = 0
    word["due"] = today()
    word["wrong_count"] = word.get("wrong_count", 0) + 1


def is_due(word):
    return word.get("due", today()) <= today()


def norm_example(e):
    """例句统一成 {en, zh}；字符串可用 | 或 —— 分隔英文和中文翻译"""
    if isinstance(e, dict):
        return {"en": str(e.get("en", "")).strip(), "zh": str(e.get("zh", "")).strip()}
    s = str(e).strip()
    for sep in ("｜", "|", "——"):
        if sep in s:
            a, b = s.split(sep, 1)
            return {"en": a.strip(), "zh": b.strip()}
    return {"en": s, "zh": ""}


def make_word(d):
    w = {
        "word": str(d.get("word", "")).strip(),
        "meaning": str(d.get("meaning", "")).strip(),
        "keywords": [str(k).strip() for k in (d.get("keywords") or []) if str(k).strip()],
        "tip": str(d.get("tip", "")).strip(),
        "examples": [x for x in (norm_example(e) for e in (d.get("examples") or [])) if x["en"]],
        "level": 0,
        "due": today(),
        "added": today(),
        "wrong_count": 0,
        "right_count": 0,
    }
    if not w["word"]:
        raise ValueError("有一条数据缺少 word 字段")
    if not w["meaning"]:
        raise ValueError("单词 %s 缺少 meaning（中文释义）" % w["word"])
    if not w["keywords"]:
        # 没给关键词时，用释义里的分号/逗号切分出关键词
        parts = re.split(r"[；;，,、]", w["meaning"])
        w["keywords"] = [re.sub(r"[（(].*?[)）]", "", p).strip() for p in parts if p.strip()]
    return w


def parse_import(text):
    text = text.strip()
    if not text:
        raise ValueError("内容为空，请先粘贴单词数据")
    # 允许粘贴时前后带说明文字，截取第一个 [ 到最后一个 ]
    if not text.startswith("["):
        s, e = text.find("["), text.rfind("]")
        if s == -1 or e == -1 or e <= s:
            raise ValueError("没有找到 JSON 数组，数据应以 [ 开头、] 结尾")
        text = text[s:e + 1]
    try:
        data = json.loads(text)
    except json.JSONDecodeError as ex:
        raise ValueError("JSON 格式有误：%s" % ex)
    if not isinstance(data, list):
        raise ValueError("数据应是一个 JSON 数组（[ ... ]）")
    return [make_word(d) for d in data]


# ---------------- 发音（Windows 自带语音引擎，离线） ----------------

def speak_word(text):
    """用系统英文语音朗读单词，在后台线程执行不卡界面"""
    app_log("speak: %s" % text)

    def run():
        t = text.replace("'", "''")
        cmd = ("$v = New-Object -ComObject SAPI.SpVoice; "
               "$en = $v.GetVoices('Language=409'); "
               "if ($en.Count -gt 0) { $v.Voice = $en.Item(0) }; "
               "$v.Rate = -1; [void]$v.Speak('%s')" % t)
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            r = subprocess.run(["powershell", "-NoProfile", "-Command", cmd],
                               creationflags=flags, timeout=15,
                               stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
            if r.returncode != 0:
                app_log("speak failed rc=%s err=%s" % (r.returncode,
                        (r.stderr or b"").decode("utf-8", "replace")[-200:]))
        except Exception as ex:
            app_log("speak error: %s" % ex)

    threading.Thread(target=run, daemon=True).start()


# ---------------- 自动生成（调用 Claude 命令行） ----------------

GEN_PROMPT = """你是思培(CELPIP)词汇学习助手。为下列英文单词生成学习数据。
只输出一个 JSON 数组，不要输出任何其他文字、解释或代码块标记。

单词：%s

数组每个元素的格式（严格遵守字段名）：
{"word": "原词", "meaning": "中文释义；多个意思用分号隔开", "keywords": ["2到5个中文判定关键词，是考生输入中文答案时可能用的词"], "tip": "词根：词根或谐音拆解\\n画面：一个生动的场景联想\\n对比：与最容易混淆的词对比（没有明显易混词就省略此行）\\n一句话：一句好记的总结", "examples": [{"en": "英文例句1", "zh": "中文翻译1"}, {"en": "英文例句2", "zh": "中文翻译2"}]}

要求：例句贴合思培考试场景（租房、投诉信、社区活动、职场、日常服务等）；例句难度适中；keywords 必须是纯中文短词。"""


DOC_PROMPT = """你是思培(CELPIP)词汇学习助手。下面是从用户文档里提取的学习材料文本。
任务：找出其中所有值得背的英文单词和词组（忽略 a、the、is 之类的基础词，去掉重复）。材料里已给出中文释义的直接采用，没有的自己生成。
只输出一个 JSON 数组，不要输出任何其他文字、解释或代码块标记。最多输出 60 个词。

数组每个元素的格式（严格遵守字段名）：
{"word": "原词", "meaning": "中文释义；多个意思用分号隔开", "keywords": ["2到5个中文判定关键词"], "tip": "词根：词根或谐音拆解\\n画面：一个生动的场景联想\\n对比：与易混词对比（没有则省略此行）\\n一句话：一句好记的总结", "examples": [{"en": "英文例句1", "zh": "中文翻译1"}, {"en": "英文例句2", "zh": "中文翻译2"}]}

材料文本开始：
%s
材料文本结束。"""


def extract_file_text(path):
    """从 txt / docx / pdf 文件提取纯文本"""
    ext = os.path.splitext(path)[1].lower()
    if ext in (".txt", ".md", ".csv"):
        for enc in ("utf-8", "gbk", "utf-16"):
            try:
                with open(path, "r", encoding=enc) as fp:
                    return fp.read()
            except (UnicodeError, UnicodeDecodeError):
                continue
        with open(path, "r", encoding="utf-8", errors="replace") as fp:
            return fp.read()
    if ext == ".docx":
        import html
        import zipfile
        try:
            with zipfile.ZipFile(path) as z:
                xml = z.read("word/document.xml").decode("utf-8", "replace")
        except (zipfile.BadZipFile, KeyError):
            raise ValueError("这个 Word 文件无法读取（可能是老版 .doc 格式，请另存为 .docx）")
        xml = xml.replace("</w:p>", "\n")
        return html.unescape(re.sub(r"<[^>]+>", "", xml))
    if ext == ".pdf":
        try:
            from pypdf import PdfReader
        except ImportError:
            raise ValueError("读取 PDF 需要先安装 pypdf（在命令行运行：pip install pypdf）")
        reader = PdfReader(path)
        text = "\n".join((p.extract_text() or "") for p in reader.pages[:40])
        if len(text.strip()) < 10:
            raise ValueError("这个 PDF 里没有可提取的文字（可能是扫描图片版）")
        return text
    raise ValueError("暂不支持 %s 文件，请用 txt、docx 或 pdf" % (ext or "该类型"))


def find_claude_cli():
    return shutil.which("claude") or shutil.which("claude.cmd")


def run_claude(prompt):
    """调用 claude 命令行。返回 (ok, 数据列表或错误代码/信息)"""
    exe = find_claude_cli()
    if not exe:
        return False, "NO_CLI"
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        r = subprocess.run([exe, "-p", prompt, "--output-format", "text"],
                           capture_output=True, text=True, encoding="utf-8", errors="replace",
                           stdin=subprocess.DEVNULL, timeout=420, creationflags=flags)
    except subprocess.TimeoutExpired:
        return False, "生成超时（7分钟），请重试，或减少一次处理的内容量"
    except OSError as ex:
        return False, "无法启动 claude 命令行：%s" % ex
    out = "%s\n%s" % (r.stdout or "", r.stderr or "")
    if "Not logged in" in out or "/login" in out:
        return False, "NOT_LOGGED_IN"
    if r.returncode != 0:
        return False, "生成失败：%s" % out.strip()[-400:]
    try:
        return True, parse_import(r.stdout)
    except ValueError as ex:
        return False, "返回内容无法解析：%s" % ex


def run_claude_generate(words):
    return run_claude(GEN_PROMPT % "、".join(words))


def split_word_input(text):
    """把用户输入拆成单词列表：按换行/逗号/分号分隔（词组可含空格）"""
    parts = re.split(r"[\n,，;；、]+", text)
    seen, words = set(), []
    for p in parts:
        p = re.sub(r"\s+", " ", p).strip()
        if p and p.lower() not in seen:
            seen.add(p.lower())
            words.append(p)
    return words


SETTINGS_FILE = os.path.join(APP_DIR, "settings.json")
NEW_LIMIT_CHOICES = ["5", "10", "15", "20", "30", "50", "不限"]


def load_settings():
    try:
        with open(SETTINGS_FILE, "r", encoding="utf-8") as fp:
            return json.load(fp)
    except (OSError, json.JSONDecodeError):
        return {}


def save_settings(s):
    with open(SETTINGS_FILE, "w", encoding="utf-8") as fp:
        json.dump(s, fp, ensure_ascii=False, indent=1)


def is_new(w):
    """从未考过的词（新词受每日数量限制；复习的词不受限）"""
    return w.get("right_count", 0) == 0 and w.get("wrong_count", 0) == 0


def load_words():
    if not os.path.exists(DATA_FILE):
        return []
    with open(DATA_FILE, "r", encoding="utf-8") as fp:
        return json.load(fp)


def save_words(words):
    tmp = DATA_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fp:
        json.dump(words, fp, ensure_ascii=False, indent=1)
    os.replace(tmp, DATA_FILE)


def level_text(word):
    lv = word.get("level", 0)
    if lv >= MASTER_LEVEL:
        return "已掌握"
    if lv == 0:
        return "新词"
    return "复习中 %d/%d" % (lv, MASTER_LEVEL)


# ---------------- 界面 ----------------

class App(BASE_TK):
    def __init__(self):
        super().__init__()
        self.title("清除生词")
        self.geometry("880x660")
        self.minsize(760, 560)
        self.configure(bg=BG)
        style = ttk.Style(self)
        try:
            style.theme_use("vista")
        except tk.TclError:
            pass
        style.configure("Treeview", rowheight=30, font=f(10))
        style.configure("Treeview.Heading", font=f(10, True))
        self.words = load_words()
        self.settings = load_settings()
        self.bg_src = None
        self._bg_avg = None
        self._bg_photo = None
        self._bg_label = None
        self._bg_im = None
        self._bg_size = (0, 0)
        self._resize_job = None
        self._glass = []
        self._glass_photos = []
        self._pill_cache = {}
        self.load_bg_image()
        self.configure(bg=BG)
        self.page = tk.Frame(self, bg=BG)
        self.page.pack(fill="both", expand=True)
        self.quiz = None
        self.gen_token = None
        self.bind("<Configure>", self._on_resize)
        app_log("app started")
        self.show_home()

    def report_callback_exception(self, exc, val, tb):
        """界面回调里的任何异常都写入日志，不再无声失败"""
        app_log("UI EXCEPTION:\n" + "".join(traceback.format_exception(exc, val, tb)))

    # ---- 背景图片与主题 ----
    def load_bg_image(self):
        path = self.settings.get("bg_image")
        self.bg_src = None
        if not path or not os.path.isfile(path):
            reset_palette()
            return
        try:
            from PIL import Image
            img = Image.open(path).convert("RGB")
        except Exception:
            reset_palette()
            return
        if max(img.size) > 2000:  # 预缩放，避免大图拖动窗口时卡顿
            img.thumbnail((2000, 2000))
        self.bg_src = img
        small = img.copy()
        small.thumbnail((50, 50))
        px = list(small.getdata())
        n = len(px)
        r = sum(p[0] for p in px) / n
        g = sum(p[1] for p in px) / n
        b = sum(p[2] for p in px) / n
        self._bg_avg = (int(r), int(g), int(b))
        apply_image_palette(r, g, b)

    def _draw_bg(self, refresh_only=False):
        if self.bg_src is None:
            return
        try:
            from PIL import Image, ImageTk
        except ImportError:
            return
        w = max(self.winfo_width(), 400)
        h = max(self.winfo_height(), 300)
        scale = max(w / self.bg_src.width, h / self.bg_src.height)
        im = self.bg_src.resize((int(self.bg_src.width * scale) + 1,
                                 int(self.bg_src.height * scale) + 1),
                                Image.BILINEAR)
        left = (im.width - w) // 2
        top = (im.height - h) // 2
        im = im.crop((left, top, left + w, top + h))
        self._bg_im = im
        self._bg_photo = ImageTk.PhotoImage(im)
        self._bg_size = (w, h)
        if refresh_only and self._bg_label is not None and self._bg_label.winfo_exists():
            self._bg_label.configure(image=self._bg_photo)
            self._bg_label.lower()  # 防护：确保背景层永远在最底层
            return
        self._bg_label = tk.Label(self.page, image=self._bg_photo, bd=0, padx=0, pady=0)
        self._bg_label.place(x=0, y=0)
        self._bg_label.lower()  # 始终垫底，即使晚于页面内容创建

    def _on_resize(self, event):
        """拖拽窗口时防抖：停顿 0.15 秒后再重绘背景，避免卡顿"""
        if event.widget is not self or self.bg_src is None:
            return
        if (self.winfo_width(), self.winfo_height()) == self._bg_size:
            return
        if self._resize_job:
            self.after_cancel(self._resize_job)
        self._resize_job = self.after(150, self._resize_apply)

    def _resize_apply(self):
        self._resize_job = None
        if self.bg_src is None:
            return
        self._draw_bg(refresh_only=True)
        self._glassify(rescan=True)

    def _glassify(self, rescan=True, _repeat=2):
        """镂空效果：把控件正后方的照片区域原样裁剪进控件当底图，
        文字画在照片上，视觉上等同于透明镂空。
        贴图会引起轻微布局回流，所以安排 _repeat 次后续校准重新对齐。"""
        if self.bg_src is None or getattr(self, "_bg_im", None) is None:
            return
        try:
            from PIL import ImageTk
        except ImportError:
            return
        img = self._bg_im
        self.update_idletasks()
        px, py = self.page.winfo_rootx(), self.page.winfo_rooty()

        def region(c):
            x = c.winfo_rootx() - px
            y = c.winfo_rooty() - py
            w = max(c.winfo_width(), 1)
            h = max(c.winfo_height(), 1)
            x0 = max(0, min(img.width - 1, x))
            y0 = max(0, min(img.height - 1, y))
            x1 = max(x0 + 1, min(img.width, x + w))
            y1 = max(y0 + 1, min(img.height, y + h))
            return img.crop((x0, y0, x1, y1))

        if rescan:
            found = []

            def walk(wd):
                for c in wd.winfo_children():
                    if c is self._bg_label or isinstance(c, (tk.Entry, tk.Text)):
                        continue
                    if getattr(c, "_glass_overlay", False):
                        continue
                    prev = getattr(c, "_glass_mode", None)
                    if prev:  # 已处理过的控件：沿用模式，本轮重新裁剪对齐
                        found.append((c, getattr(c, "_glass_card", False), prev))
                        walk(c)
                        continue
                    try:
                        bgc = str(c.cget("bg"))
                    except tk.TclError:
                        bgc = None
                    if bgc in (BG, CARD):
                        if isinstance(c, tk.Frame):
                            mode = "frame"
                        elif isinstance(c, tk.Button):
                            if getattr(c, "_icon_btn", False):
                                mode = "img"      # 图标按钮（喇叭/壁纸）镂空
                            elif getattr(c, "_pill", False):
                                mode = "btnbg"    # 胶囊按钮：圆角外的边角融入照片
                            else:
                                mode = "solid"
                        elif isinstance(c, tk.Label) and str(c.cget("anchor")) == "center" \
                                and not c.cget("image"):
                            mode = "img"
                        else:
                            mode = "avg"
                        if mode != "solid":
                            c._glass_mode = mode
                            c._glass_card = bgc == CARD
                            found.append((c, bgc == CARD, mode))
                    walk(c)

            walk(self.page)
            self._glass = found
        for c, is_card, mode in getattr(self, "_glass", []):
            if not c.winfo_exists():
                continue
            try:
                crop = region(c)
                r, g, b = crop.resize((1, 1)).getpixel((0, 0))[:3]
                lum = 0.299 * r + 0.587 * g + 0.114 * b
                avg = "#%02X%02X%02X" % (r, g, b)
                if mode == "img":
                    # 贴上正后方照片原图 → 真镂空；边距处用局部平均色补齐
                    # 图片引用挂在控件自身上，控件在引用就在，绝不会被提前销毁
                    ph = ImageTk.PhotoImage(crop)
                    if isinstance(c, tk.Button):
                        c.configure(activebackground=avg)
                    c.configure(image=ph, compound="center", bd=0, padx=0, pady=0,
                                highlightthickness=0, bg=avg)
                    c._glass_ph = ph
                elif mode == "btnbg":
                    # 用按钮正后方的照片重绘玻璃胶囊：四角显示真实照片 → 真镂空
                    spec = getattr(c, "_pill_spec", None)
                    if spec:
                        wpx = max(c.winfo_width(), 8)
                        hpx = max(c.winfo_height(), 8)
                        ph = ImageTk.PhotoImage(glass_pill(wpx, hpx, spec[0], spec[1], bg=crop))
                        c.configure(image=ph, bg=avg, activebackground=avg)
                        c._glass_ph = ph
                    else:
                        c.configure(bg=avg, activebackground=avg)
                elif mode == "frame":
                    ph = ImageTk.PhotoImage(crop)
                    c.configure(bg=avg)  # 底图没盖到的边角用局部平均色补齐
                    ov = getattr(c, "_glass_ov", None)
                    if ov is None or not ov.winfo_exists():
                        ov = tk.Label(c, image=ph, bd=0, padx=0, pady=0)
                        ov._glass_overlay = True
                        c._glass_ov = ov
                        ov.place(x=0, y=0)
                        ov.lower()
                    else:
                        ov.configure(image=ph)
                    ov._glass_ph = ph
                else:
                    # 左对齐长文字块：局部平均色垫底，保证对齐可读
                    newbg = blend(avg, CARD, 0.30) if is_card else avg
                    c.configure(bg=newbg)
                # 文字颜色按局部明暗自适应：亮处变深、暗处变浅，保持原有色相
                if mode in ("img", "avg"):
                    orig = getattr(c, "_orig_fg", None)
                    if orig is None:
                        try:
                            orig = str(c.cget("fg"))
                            c._orig_fg = orig
                        except tk.TclError:
                            orig = ""
                            c._orig_fg = ""
                    if orig:
                        # 亮处压深、暗处提亮，无论原色多接近中灰都强制拉开对比
                        if lum >= 140:
                            newfg = blend(orig, "#000000", 0.82)
                        else:
                            newfg = blend(orig, "#FFFFFF", 0.82)
                        c.configure(fg=newfg)
                        if isinstance(c, tk.Button):
                            c.configure(activeforeground=newfg)
            except Exception as ex:
                # 单个控件出错绝不中断其余控件的处理（否则会留下失效的贴图引用）
                app_log("glassify item err %s: %s" % (type(c).__name__, ex))
        if self._bg_label is not None and self._bg_label.winfo_exists():
            self._bg_label.lower()  # 防护：贴图后再次确保背景层垫底，按钮永远可点
        if _repeat > 0:
            self.after(90, lambda: (self.bg_src is not None and self.page.winfo_exists()
                                    and self._glassify(rescan=True, _repeat=_repeat - 1)))

    def _apply_bg(self, path):
        app_log("apply_bg: %s" % path)
        try:
            from PIL import Image
            Image.open(path).close()
        except Exception as ex:
            app_log("apply_bg invalid image: %s" % ex)
            messagebox.showwarning("无法使用", "这个文件不是可识别的图片格式", parent=self)
            return
        self.settings["bg_image"] = path
        save_settings(self.settings)
        self.load_bg_image()
        self.configure(bg=BG)
        self.show_home()
        app_log("apply_bg done")

    def choose_bg(self):
        app_log("choose_bg clicked")
        try:
            self._open_bg_picker()
        except Exception:
            app_log("picker failed:\n" + traceback.format_exc())
            self._native_bg_dialog()

    def _native_bg_dialog(self):
        app_log("native dialog opening")
        self.lift()
        self.focus_force()
        self.update_idletasks()
        p = filedialog.askopenfilename(
            parent=self,
            title="选择背景图片",
            filetypes=[("图片", "*.jpg *.jpeg *.png *.bmp *.gif *.webp"), ("所有文件", "*.*")])
        app_log("native dialog result: %r" % (p,))
        if p:
            self._apply_bg(p)

    def _open_bg_picker(self):
        """软件内置的图片选择器：列出常用文件夹里的图片缩略图，点一张即换壁纸。
        不依赖系统文件对话框，不会被别的窗口挡住。"""
        from PIL import Image, ImageTk
        home = os.path.expanduser("~")
        folders = [os.path.join(home, "Desktop"),
                   os.path.join(home, "Desktop", "文件"),
                   os.path.join(home, "Pictures"),
                   os.path.join(home, "Downloads")]
        exts = (".jpg", ".jpeg", ".png", ".bmp", ".webp")
        found = []
        for d in folders:
            if not os.path.isdir(d):
                continue
            try:
                for name in os.listdir(d):
                    if name.lower().endswith(exts):
                        p = os.path.join(d, name)
                        try:
                            found.append((os.path.getmtime(p), p))
                        except OSError:
                            pass
            except OSError:
                pass
        found.sort(reverse=True)
        files = [p for _, p in found[:24]]
        app_log("picker opened, %d images" % len(files))

        win = tk.Toplevel(self)
        win.title("选择背景图片")
        win.configure(bg="#FFFFFF")
        win.transient(self)
        win.geometry("840x600+%d+%d" % (max(0, self.winfo_rootx() + 20),
                                        max(0, self.winfo_rooty() + 20)))
        win.lift()
        win.focus_force()
        win.grab_set()
        win.attributes("-topmost", True)
        win.after(400, lambda: win.attributes("-topmost", False))

        top = tk.Frame(win, bg="#FFFFFF")
        top.pack(fill="x", padx=14, pady=10)
        tk.Label(top, text="点击一张图片作为软件背景", font=f(12, True),
                 bg="#FFFFFF", fg="#2C2C2A").pack(side="left")
        tk.Button(top, text="取消", command=win.destroy, font=f(10), bg="#FFFFFF",
                  fg="#2C2C2A", relief="solid", bd=1, cursor="hand2",
                  padx=10).pack(side="right", padx=4)

        def other():
            win.destroy()
            self._native_bg_dialog()

        tk.Button(top, text="从其他文件夹选择…", command=other, font=f(10), bg="#FFFFFF",
                  fg="#2C2C2A", relief="solid", bd=1, cursor="hand2",
                  padx=10).pack(side="right", padx=4)

        canvas = tk.Canvas(win, bg="#FFFFFF", highlightthickness=0)
        sb = ttk.Scrollbar(win, orient="vertical", command=canvas.yview)
        inner = tk.Frame(canvas, bg="#FFFFFF")
        inner.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.create_window((0, 0), window=inner, anchor="nw")
        canvas.configure(yscrollcommand=sb.set)
        canvas.pack(side="left", fill="both", expand=True, padx=(14, 0), pady=(0, 12))
        sb.pack(side="right", fill="y")
        win.bind("<MouseWheel>", lambda e: canvas.yview_scroll(-e.delta // 120, "units"))

        win._thumbs = []
        col = row = 0
        for p in files:
            try:
                im = Image.open(p)
                im.draft("RGB", (200, 130))
                im.thumbnail((180, 115))
                ph = ImageTk.PhotoImage(im)
            except Exception:
                continue
            win._thumbs.append(ph)
            cell = tk.Frame(inner, bg="#FFFFFF")
            cell.grid(row=row, column=col, padx=9, pady=9)
            tk.Button(cell, image=ph, bd=1, relief="solid", cursor="hand2",
                      command=lambda pp=p, w=win: (w.destroy(), self._apply_bg(pp))).pack()
            tk.Label(cell, text=os.path.basename(p)[:24], font=f(8),
                     bg="#FFFFFF", fg="#77766F").pack()
            col += 1
            if col >= 4:
                col = 0
                row += 1
        if not win._thumbs:
            tk.Label(inner, text="常用文件夹里没找到图片，点右上「从其他文件夹选择…」",
                     font=f(11), bg="#FFFFFF", fg="#77766F").pack(padx=30, pady=40)

    def clear_bg(self):
        app_log("clear_bg clicked")
        self.settings.pop("bg_image", None)
        save_settings(self.settings)
        self.bg_src = None
        reset_palette()
        self.configure(bg=BG)
        self.show_home()
        app_log("clear_bg done")

    # ---- 工具 ----
    def clear(self):
        for w in self.page.winfo_children():
            w.destroy()
        self._bg_label = None
        self._glass = []
        self.page.configure(bg=BG)
        if self.winfo_width() > 50:  # 窗口尚未真正显示时不画，避免用错误尺寸截图
            self._draw_bg()
        if self.bg_src is not None:
            self.after_idle(self._glassify)
        self.unbind("<Return>")

    def save(self):
        try:
            save_words(self.words)
        except OSError as ex:
            messagebox.showerror(
                "保存失败",
                "无法保存数据到：\n%s\n\n%s\n\n如果你移动或重命名了软件文件夹，"
                "请关闭软件后从新位置重新打开。" % (DATA_FILE, ex))
            raise

    def button(self, parent, text, cmd, primary=False, color=None, size=11):
        try:
            from PIL import ImageTk
            import tkinter.font as tkfont
        except ImportError:
            bg = color or (ACCENT if primary else CARD)
            fg = "#FFFFFF" if luminance(bg) < 150 else "#1E1E1E"
            return tk.Button(parent, text=text, command=cmd, font=f(size, True),
                             bg=bg, fg=fg, relief="flat", cursor="hand2",
                             padx=18, pady=8, highlightthickness=1,
                             highlightbackground=BORDER)
        # 霓虹玻璃胶囊按钮：颜色由壁纸主色调派生
        src = _parse_hex(color) if color else (
            self._bg_avg if self._bg_avg else _parse_hex(PALETTE_DEFAULT["ACCENT"]))
        if primary or color:
            rim = _vivid_rgb(src, v=0.95)
        else:
            rim = _vivid_rgb(src, s_mul=0.72, v=0.72)
        tint = _dark_rgb(src)
        fnt = tkfont.Font(font=f(size, True))
        w = fnt.measure(text) + 60
        h = fnt.metrics("linespace") + 18
        key = (w, h, rim, tint, BG)
        ph = self._pill_cache.get(key)
        if ph is None:
            ph = ImageTk.PhotoImage(glass_pill(w, h, rim, tint, bg_color=BG))
            self._pill_cache[key] = ph
        b = tk.Button(parent, text=text, command=cmd, font=f(size, True),
                      image=ph, compound="center", fg="#FFFFFF",
                      activeforeground="#FFFFFF", bg=BG, activebackground=BG,
                      relief="flat", bd=0, highlightthickness=0, cursor="hand2",
                      padx=0, pady=0)
        b._pill = True
        b._pill_spec = (rim, tint)
        return b

    def speak_button(self, parent, text, bg=None, size=15):
        bg = bg or BG  # 运行时取当前主题色（默认参数会在导入时固化，不能直接用）
        b = tk.Button(parent, text="🔊", command=lambda: speak_word(text),
                      font=("Segoe UI Emoji", size), bg=bg, fg=FG,
                      activebackground=bg, activeforeground=FG, relief="flat",
                      cursor="hand2", bd=0, highlightthickness=0)
        b._icon_btn = True  # 镂空图标按钮：只显示图形本身
        return b

    def header(self, title, back=True):
        top = tk.Frame(self.page, bg=BG)
        top.pack(fill="x", padx=24, pady=(18, 6))
        if back:
            self.button(top, "← 返回", self.show_home).pack(side="left")
        tk.Label(top, text=title, font=f(16, True), bg=BG, fg=FG).pack(side="left", padx=14)
        return top

    # ---- 每日批次 ----
    def daily_new_limit(self):
        return self.settings.get("daily_new", 10)  # 0 表示不限

    def today_batch(self):
        """本轮要考的词：数量 = 「每日单词数量」设置（一轮考这么多）。
        今天答错还没过关的词必考、不占名额；其余到期词按逾期最久、
        最生疏优先补足；剩下的考完这一轮再继续，数字始终和设置一致。"""
        t = today()
        due_words = [w for w in self.words if is_due(w)]
        # 今天考过但还没答对的（答错的）：必须继续考
        must = [w for w in due_words if w.get("last_seen") == t]
        rest = [w for w in due_words if w.get("last_seen") != t]
        rest.sort(key=lambda w: (w.get("due", t), w.get("level", 0),
                                 -w.get("wrong_count", 0)))
        limit = self.daily_new_limit()
        if limit > 0:
            rest = rest[:max(0, limit - len(must))] if len(must) < limit else []
        batch = must + rest
        reviews = [w for w in batch if not is_new(w)]
        fresh = [w for w in batch if is_new(w)]
        return reviews, fresh

    # ---- 主页 ----
    def show_home(self):
        self.clear()
        total = len(self.words)
        reviews, fresh = self.today_batch()
        due = len(reviews) + len(fresh)
        mastered = sum(1 for w in self.words if w.get("level", 0) >= MASTER_LEVEL)

        tk.Label(self.page, text="清除生词", font=f(26, True), bg=BG, fg=FG).pack(pady=(48, 4))
        tk.Label(self.page, text="按记忆曲线安排复习 · 答错的词反复考到会为止",
                 font=f(11), bg=BG, fg=MUTED).pack(pady=(0, 24))

        stats = tk.Frame(self.page, bg=BG)
        stats.pack(pady=(0, 30))
        for label, val, color in (("总词数", total, FG), ("今日待复习", due, ACCENT), ("已掌握", mastered, GREEN)):
            card = tk.Frame(stats, bg=BG, highlightthickness=0)
            card.pack(side="left", padx=10, ipadx=26, ipady=10)
            tk.Label(card, text=str(val), font=f(22, True), bg=BG, fg=color).pack()
            tk.Label(card, text=label, font=f(11, True), bg=BG, fg=MUTED).pack()

        btns = tk.Frame(self.page, bg=BG)
        btns.pack()
        if due:
            self.button(btns, "开始测验（复习 %d + 新词 %d）" % (len(reviews), len(fresh)),
                        self.start_quiz, primary=True, size=13).pack(pady=6)
        else:
            self.button(btns, "今日任务已完成 · 自由练习一组",
                        lambda: self.start_quiz(extra=True), color=GREEN,
                        size=13).pack(pady=6)
            tk.Label(btns, text="自由练习从最不熟的词里抽 20 个加练，不打乱复习计划",
                     font=f(9), bg=BG, fg=MUTED).pack()

        limit_row = tk.Frame(self.page, bg=BG)
        limit_row.pack(pady=(4, 0))
        tk.Label(limit_row, text="每日单词数量：", font=f(10), bg=BG, fg=MUTED).pack(side="left")
        limit = self.daily_new_limit()
        limit_var = tk.StringVar(value="不限" if limit == 0 else str(limit))
        combo = ttk.Combobox(limit_row, textvariable=limit_var, values=NEW_LIMIT_CHOICES,
                             width=6, font=f(10))
        combo.pack(side="left")
        tk.Label(limit_row, text="（可直接输入数字，回车确认）", font=f(9),
                 bg=BG, fg=MUTED).pack(side="left")

        def on_limit_change(_event=None):
            v = limit_var.get().strip()
            if v in ("不限", "0", ""):
                new = 0
            else:
                try:
                    new = int(v)
                except ValueError:
                    limit_var.set("不限" if limit == 0 else str(limit))
                    return
                if new < 0:
                    limit_var.set("不限" if limit == 0 else str(limit))
                    return
            if new == self.daily_new_limit():
                return
            self.settings["daily_new"] = new
            save_settings(self.settings)
            self.show_home()

        combo.bind("<<ComboboxSelected>>", on_limit_change)
        combo.bind("<Return>", on_limit_change)
        combo.bind("<FocusOut>", on_limit_change)
        waiting = sum(1 for w in self.words if is_due(w)) - due
        if waiting > 0:
            tk.Label(limit_row, text="　另有 %d 个到期单词，考完这轮继续" % waiting,
                     font=f(9), bg=BG, fg=MUTED).pack(side="left")
        self.button(btns, "添加单词 / 导入文档", self.show_add_quick).pack(pady=6)
        self.button(btns, "单词本", self.show_list).pack(pady=6)

        wall_row = tk.Frame(self.page, bg=BG)
        wall_row.pack(pady=(14, 0))
        pic = tk.Button(wall_row, text="🖼 更换壁纸", command=self.choose_bg,
                        font=f(10), bg=BG, fg=MUTED,
                        activebackground=BG, activeforeground=FG,
                        relief="flat", cursor="hand2", bd=0, highlightthickness=0)
        pic._icon_btn = True
        pic._wall_btn = True
        pic.pack(side="left", padx=10)
        if self.settings.get("bg_image"):
            rb = tk.Button(wall_row, text="还原默认背景", command=self.clear_bg, font=f(10),
                           bg=BG, fg=MUTED, activebackground=BG, activeforeground=FG,
                           relief="flat", cursor="hand2", bd=0, highlightthickness=0)
            rb._icon_btn = True
            rb.pack(side="left", padx=10)
        # 启动后自检：记录壁纸按钮位置与遮挡状态，便于诊断
        def _diag_wall():
            try:
                if not pic.winfo_exists():
                    return
                cx = pic.winfo_rootx() + pic.winfo_width() // 2
                cy = pic.winfo_rooty() + pic.winfo_height() // 2
                top = self.winfo_containing(cx, cy)
                app_log("WALLBTN %d %d ontop=%s" % (cx, cy, "yes" if top is pic else str(top)))
            except Exception as ex:
                app_log("WALLBTN diag err %s" % ex)
        self.after(3500, _diag_wall)

        if total == 0:
            tk.Label(self.page, text="单词本还是空的：点「添加单词 / 导入文档」开始",
                     font=f(10), bg=BG, fg=MUTED).pack(pady=18)

    # ---- 测验 ----
    def start_quiz(self, extra=False):
        if extra:
            pool = sorted(self.words, key=lambda w: (w.get("level", 0),
                                                     -w.get("wrong_count", 0),
                                                     w.get("due", "")))
            queue = pool[:20]
        else:
            reviews, fresh = self.today_batch()
            queue = reviews + fresh
        if not queue:
            return
        random.shuffle(queue)
        self.quiz = {
            "extra": extra,
            "queue": queue,
            "current": None,
            "done": 0,
            "first_right": 0,
            "wrong": 0,
            "wrong_words": set(),   # 本轮答错过的词（word 字符串）
            "state": "asking",
        }
        self.next_question()

    def next_question(self):
        q = self.quiz
        if not q["queue"]:
            self.finish_quiz()
            return
        q["current"] = q["queue"].pop(0)
        q["state"] = "asking"
        self.render_question()

    def render_question(self):
        self.clear()
        q = self.quiz
        w = q["current"]

        top = tk.Frame(self.page, bg=BG)
        top.pack(fill="x", padx=24, pady=(18, 0))
        mode = "自由练习 · " if q.get("extra") else ""
        tk.Label(top, text="%s已完成 %d · 剩余 %d" % (mode, q["done"], len(q["queue"]) + 1),
                 font=f(10), bg=BG, fg=MUTED).pack(side="left")
        self.button(top, "结束测验", self.finish_quiz).pack(side="right")

        tk.Label(self.page, text=w["word"], font=("Segoe UI", 34, "bold"),
                 bg=BG, fg=FG).pack(pady=(12, 0))
        self.speak_button(self.page, w["word"], size=15).pack(pady=(0, 1))
        if w.get("wrong_count"):
            tk.Label(self.page, text="曾答错 %d 次" % w["wrong_count"],
                     font=f(9), bg=BG, fg=MUTED).pack()

        tk.Label(self.page, text="这个词的中文意思是？", font=f(11), bg=BG, fg=MUTED).pack(pady=(6, 6))
        box = tk.Frame(self.page, bg=BG)
        box.pack()
        self.answer_var = tk.StringVar()
        entry = tk.Entry(box, textvariable=self.answer_var, font=f(14), width=26,
                         relief="solid", bd=1, justify="center", bg=CARD, fg=FG,
                         insertbackground=FG)
        entry.pack(side="left", ipady=7, padx=(0, 10))
        entry.focus_set()
        self.button(box, "提交", self.submit_answer, primary=True).pack(side="left")

        skip = tk.Frame(self.page, bg=BG)
        skip.pack(pady=6)
        self.button(skip, "暂时跳过", self.skip_word).pack()

        self.feedback = tk.Frame(self.page, bg=BG)
        self.feedback.pack(fill="both", expand=True, padx=60, pady=(2, 8))
        self.bind("<Return>", self.on_enter)

    def on_enter(self, _event=None):
        state = self.quiz["state"]
        if state == "asking":
            self.submit_answer()
        elif state == "shown":
            self.after_word()

    def submit_answer(self):
        q = self.quiz
        if q["state"] != "asking":
            return
        w = q["current"]
        ans = self.answer_var.get().strip()
        if is_correct(ans, w):
            q["state"] = "shown"
            self.judge(True, auto=True)
        else:
            q["state"] = "judging"
            self.show_answer_panel(ans)

    def find_confusion(self, ans, exclude):
        """检查用户答的中文是不是词库里另一个词的意思（答混了）"""
        if not norm_text(ans):
            return None
        for w in self.words:
            if w is not exclude and is_correct(ans, w):
                return w
        return None

    def word_card(self, parent, w):
        """讲解卡：画成一张便利贴（纸面、胶带、阴影），颜色跟随壁纸色调"""
        canvas = tk.Canvas(parent, highlightthickness=0, bd=0, bg=BG, height=10)
        canvas.pack(fill="x")
        self.after_idle(lambda: self._draw_note(canvas, w))
        return canvas

    def _draw_note(self, canvas, w):
        import math
        if not canvas.winfo_exists():
            return
        try:
            from PIL import ImageTk
        except ImportError:
            ImageTk = None
        self.update_idletasks()
        cw = canvas.winfo_width()
        if cw < 120:
            cw = 720
        base = "#%02X%02X%02X" % self._bg_avg if self._bg_avg else "#C9BFA5"
        paper = blend(base, "#FFFFFF", 0.74)
        edge = blend(base, "#000000", 0.25)
        rule = blend(paper, "#000000", 0.08)
        ink = blend(base, "#000000", 0.78)
        ink_soft = blend(base, "#000000", 0.52)
        tape = blend(base, "#FFFFFF", 0.42)
        tape_edge = blend(base, "#000000", 0.12)
        shadow = blend(base, "#000000", 0.55)

        note_w = min(720, cw - 36)
        nx = (cw - note_w) // 2
        ny = 16
        pad = 26
        tw = note_w - 2 * pad

        y = ny + 22
        title = canvas.create_text(nx + pad, y, text="%s = %s" % (w["word"], w["meaning"]),
                                   font=f(13, True), fill=ink, anchor="nw",
                                   width=tw - 44, tags="txt")
        tb = canvas.bbox(title)
        spk = self.speak_button(canvas, w["word"], bg=paper, size=11)
        canvas.create_window(tb[2] + 10, (tb[1] + tb[3]) // 2, window=spk, anchor="w")
        y = tb[3] + 10
        if w.get("tip"):
            t = canvas.create_text(nx + pad, y, text=w["tip"], font=f(10), fill=ink,
                                   anchor="nw", width=tw, tags="txt")
            y = canvas.bbox(t)[3] + 10
        for ex in [norm_example(e) for e in w.get("examples", [])][:3]:
            t = canvas.create_text(nx + pad, y, text="· %s" % ex["en"], font=f(10),
                                   fill=ink, anchor="nw", width=tw, tags="txt")
            y = canvas.bbox(t)[3] + 2
            if ex["zh"]:
                t = canvas.create_text(nx + pad + 14, y, text=ex["zh"], font=f(9),
                                       fill=ink_soft, anchor="nw", width=tw - 14, tags="txt")
                y = canvas.bbox(t)[3] + 8
        note_h = y - ny + 14
        total_h = ny + note_h + 18

        # 便利贴四周透出背景照片
        if self.bg_src is not None and self._bg_im is not None and ImageTk is not None \
                and canvas.winfo_toplevel() is self:
            img = self._bg_im
            x0 = max(0, min(img.width - 1, canvas.winfo_rootx() - self.page.winfo_rootx()))
            y0 = max(0, min(img.height - 1, canvas.winfo_rooty() - self.page.winfo_rooty()))
            x1 = max(x0 + 1, min(img.width, x0 + cw))
            y1 = max(y0 + 1, min(img.height, y0 + total_h))
            ph = ImageTk.PhotoImage(img.crop((x0, y0, x1, y1)))
            canvas._bg_ph = ph
            canvas.create_image(0, 0, image=ph, anchor="nw")
        # 阴影 → 纸面 → 横线 → 胶带，最后把文字提到最上层
        canvas.create_rectangle(nx + 7, ny + 9, nx + note_w + 7, ny + note_h + 9,
                                fill=shadow, outline="", stipple="gray50")
        canvas.create_rectangle(nx, ny, nx + note_w, ny + note_h, fill=paper, outline=edge)
        ly = ny + 46
        while ly < ny + note_h - 14:
            canvas.create_line(nx + pad - 8, ly, nx + note_w - pad + 8, ly, fill=rule)
            ly += 25
        for cx, ang in ((nx + 34, -0.55), (nx + note_w - 34, 0.55)):
            cosa, sina = math.cos(ang), math.sin(ang)
            pts = []
            for px_, py_ in ((-27, -9), (27, -9), (27, 9), (-27, 9)):
                pts += [cx + px_ * cosa - py_ * sina, ny + px_ * sina + py_ * cosa]
            canvas.create_polygon(pts, fill=tape, outline=tape_edge)
        canvas.tag_raise("txt")
        canvas.configure(height=total_h, bg=BG)

    def show_answer_panel(self, ans):
        w = self.quiz["current"]
        fb = self.feedback
        for c in fb.winfo_children():
            c.destroy()
        other = self.find_confusion(ans, w)
        if other:
            tk.Label(fb, text="你答的「%s」是 %s 的意思——这两个词你弄混了。" % (ans, other["word"]),
                     font=f(11, True), bg=BG, fg=RED, anchor="w", wraplength=660,
                     justify="left").pack(fill="x", pady=(0, 4))
        else:
            shown = "你的答案：%s　" % ans if ans else ""
            tk.Label(fb, text="%s没有匹配到关键词，看完讲解自己判定：" % shown, font=f(10),
                     bg=BG, fg=MUTED, anchor="w").pack(fill="x", pady=(0, 4))
        row = tk.Frame(fb, bg=BG)
        row.pack(pady=(2, 8))
        self.button(row, "其实我答对了", lambda: self.judge(True), color=GREEN).pack(side="left", padx=8)
        self.button(row, "确实答错了", lambda: self.judge(False), color=RED).pack(side="left", padx=8)
        self.word_card(fb, w)
        if self.bg_src is not None:
            self.after_idle(self._glassify)

    def judge(self, correct, auto=False):
        q = self.quiz
        w = q["current"]
        q["done"] += 1
        if not w.get("started"):
            w["started"] = today()  # 记录首次学习日
        w["last_seen"] = today()    # 记录今天考过，用于每日数量限额
        wrong_before = w["word"] in q["wrong_words"]
        if correct:
            if q.get("extra") and not wrong_before:
                # 自由练习答对：只记次数，不改变复习计划
                w["right_count"] = w.get("right_count", 0) + 1
            else:
                apply_correct(w, wrong_this_session=wrong_before)
            if not wrong_before:
                q["first_right"] += 1
        else:
            apply_wrong(w)
            q["wrong"] += 1
            q["wrong_words"].add(w["word"])
            # 答错的词插回队列，稍后混着再考
            pos = random.randint(min(2, len(q["queue"])), min(5, len(q["queue"])))
            q["queue"].insert(pos, w)
        self.save()
        q["state"] = "shown"
        self.show_result_panel(correct, auto)

    def show_result_panel(self, correct, auto):
        w = self.quiz["current"]
        fb = self.feedback
        for c in fb.winfo_children():
            c.destroy()
        if correct:
            head, color = ("✓ 正确" + ("（自动判定）" if auto else "")), GREEN
            note = "自由练习 · 不影响复习计划" if self.quiz.get("extra") else "下次复习：%s" % w["due"]
        else:
            head, color = "✗ 记入错词，本轮稍后还会再考", RED
            note = "答对之前它会一直出现"
        tk.Label(fb, text="%s　·　%s" % (head, note), font=f(12, True), bg=BG,
                 fg=color, anchor="w").pack(fill="x", pady=(0, 4))
        self.button(fb, "下一个（回车）", self.after_word, primary=True).pack(pady=(2, 8))
        self.word_card(fb, w)
        if self.bg_src is not None:
            self.after_idle(self._glassify)

    def after_word(self):
        if self.quiz["state"] == "shown":
            self.next_question()

    def skip_word(self):
        q = self.quiz
        if q["state"] != "asking":
            return
        q["queue"].append(q["current"])
        # 只剩这一个词时避免死循环，直接结束
        if len(q["queue"]) == 1 and q["queue"][0] is q["current"]:
            self.finish_quiz()
            return
        self.next_question()

    def finish_quiz(self):
        q = self.quiz
        self.quiz = None
        self.save()
        if q and q["done"]:
            messagebox.showinfo(
                "本轮测验结束",
                "共作答 %d 题\n一次答对 %d 个\n答错 %d 次\n\n答错的词等级已清零，会在之后的测验里反复出现。"
                % (q["done"], q["first_right"], q["wrong"]))
        self.show_home()

    # ---- 快速添加（自动生成） ----
    def show_add_quick(self):
        self.clear()
        self.header("添加单词")
        body = tk.Frame(self.page, bg=BG)
        body.pack(fill="both", expand=True, padx=48, pady=8)
        tk.Label(body, text="只需输入英文单词（一行一个，或用逗号分隔）。中文释义、记忆技巧、"
                            "例句会由 Claude 自动生成并直接入库。",
                 font=f(10), bg=BG, fg=MUTED, anchor="w", wraplength=700,
                 justify="left").pack(fill="x", pady=(6, 6))
        txt = tk.Text(body, font=f(13), height=6, relief="solid", bd=1, wrap="word",
                      bg=CARD, fg=FG, insertbackground=FG)
        txt.pack(fill="x")
        txt.focus_set()

        row = tk.Frame(body, bg=BG)
        row.pack(pady=12)
        status = tk.Label(body, text="", font=f(10), bg=BG, fg=MUTED, anchor="w",
                          wraplength=700, justify="left")
        status.pack(fill="x")
        extra = tk.Frame(body, bg=BG)
        extra.pack(fill="x", pady=6)

        def set_status(msg, color=MUTED):
            status.configure(text=msg, fg=color)

        def clear_extra():
            for c in extra.winfo_children():
                c.destroy()

        def show_login_help():
            clear_extra()

            def open_login():
                exe = find_claude_cli()
                if exe:
                    subprocess.Popen(["cmd", "/k", exe],
                                     creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0))

            self.button(extra, "打开登录窗口", open_login).pack(anchor="w")
            tk.Label(extra, text="登录窗口打开后：输入 /login 回车 → 选择 Claude 账号登录 → "
                                 "浏览器里点授权 → 关掉窗口回来重试。只需做一次。",
                     font=f(9), bg=BG, fg=MUTED, anchor="w", wraplength=700,
                     justify="left").pack(fill="x", pady=4)

        def show_fallback():
            clear_extra()

            def copy_prompt():
                ws = split_word_input(txt.get("1.0", "end"))
                if not ws:
                    set_status("输入框里没有单词", RED)
                    return
                self.clipboard_clear()
                self.clipboard_append("请把这些单词做成我的背单词软件的导入数据：" + "、".join(ws))
                set_status("指令已复制。到 Claude 聊天窗口粘贴发送，把返回的数据粘到「导入单词」页即可。", GREEN)

            self.button(extra, "复制聊天指令（改用 Claude 聊天窗口生成）", copy_prompt).pack(anchor="w")

        def merge_items(payload):
            added = 0
            for it in payload:
                dup = next((x for x in self.words
                            if x["word"].lower() == it["word"].lower()), None)
                if dup:
                    for k in ("meaning", "keywords", "tip", "examples"):
                        dup[k] = it[k]
                else:
                    self.words.append(it)
                    added += 1
            self.save()
            return added

        def run_generation(prompt, note=""):
            """后台调用 Claude 生成并自动入库，状态回显到本页"""
            clear_extra()
            gen_btn.configure(state="disabled")
            token = self.gen_token = object()

            def worker():
                ok, payload = run_claude(prompt)

                def done():
                    if self.gen_token is not token or not status.winfo_exists():
                        return
                    gen_btn.configure(state="normal")
                    if ok:
                        added = merge_items(payload)
                        txt.delete("1.0", "end")
                        got = "，".join("%s＝%s" % (it["word"], it["meaning"].split("；")[0])
                                        for it in payload[:20])
                        more = "…" if len(payload) > 20 else ""
                        set_status("%s已入库 %d 个新词（更新 %d 个）：%s%s。今天就会安排测验。"
                                   % (note, added, len(payload) - added, got, more), GREEN)
                    elif payload == "NO_CLI":
                        set_status("没有找到 claude 命令行工具。可以点下方按钮改用聊天窗口生成。", RED)
                        show_fallback()
                    elif payload == "NOT_LOGGED_IN":
                        set_status("Claude 命令行还没登录（一次性设置）。", RED)
                        show_login_help()
                    else:
                        set_status(payload, RED)
                        show_fallback()

                self.after(0, done)

            threading.Thread(target=worker, daemon=True).start()

        def start_gen():
            words = split_word_input(txt.get("1.0", "end"))
            if not words:
                set_status("请先输入至少一个英文单词", RED)
                return
            todo, already = [], []
            for w in words:
                if any(x["word"].lower() == w.lower() for x in self.words):
                    already.append(w)
                else:
                    todo.append(w)
            note = "已在词库（跳过）：%s。" % "、".join(already) if already else ""
            if not todo:
                set_status(note + "没有需要生成的新词。", RED)
                return
            set_status(note + "正在生成 %d 个词（约需 20～90 秒），完成后自动入库…" % len(todo), ACCENT)
            run_generation(GEN_PROMPT % "、".join(todo), note)

        def handle_file(path):
            path = path.strip().strip("{}")
            if not os.path.isfile(path):
                set_status("找不到文件：%s" % path, RED)
                return
            try:
                text = extract_file_text(path)
            except (ValueError, OSError) as ex:
                set_status(str(ex), RED)
                return
            text = text.strip()
            if len(text) < 10:
                set_status("这个文件里没读到文字内容", RED)
                return
            if len(text) > 12000:
                text = text[:12000]
                cut = "（文档较长，本次只扫描前一部分，可以把剩余部分另存再拖入）"
            else:
                cut = ""
            set_status("已读取「%s」（%d 字）%s，正在扫描单词并生成讲解（可能需要 1～3 分钟）…"
                       % (os.path.basename(path), len(text), cut), ACCENT)
            run_generation(DOC_PROMPT % text)

        def pick_file():
            self.lift()
            self.focus_force()
            self.update_idletasks()
            p = filedialog.askopenfilename(
                parent=self,
                title="选择要扫描的文档",
                filetypes=[("文档", "*.txt *.md *.csv *.docx *.pdf"), ("所有文件", "*.*")])
            if p:
                handle_file(p)

        gen_btn = self.button(row, "自动生成并加入词库", start_gen, primary=True)
        gen_btn.pack(side="left", padx=6)
        self.button(row, "手动填写", self.show_word_form).pack(side="left", padx=6)
        self.button(row, "粘贴数据导入", self.show_import).pack(side="left", padx=6)

        zone = tk.Frame(body, bg=CARD, highlightthickness=2, highlightbackground=BORDER,
                        height=88, cursor="hand2")
        zone.pack(fill="x", pady=(2, 4), before=row)
        zone.pack_propagate(False)
        hint = "把单词文档拖到这里，或点击选择文件（txt / Word / PDF）\n自动扫描里面的单词和释义，生成讲解后入库"
        if not HAS_DND:
            hint = "点击选择要扫描的文档（txt / Word / PDF）"
        zl = tk.Label(zone, text=hint, font=f(10), bg=CARD, fg=MUTED, justify="center")
        zl.pack(expand=True)
        zone.bind("<Button-1>", lambda e: pick_file())
        zl.bind("<Button-1>", lambda e: pick_file())
        if HAS_DND:
            def on_drop(event):
                files = self.tk.splitlist(event.data)
                if files:
                    handle_file(files[0])
            zone.drop_target_register(DND_FILES)
            zone.dnd_bind("<<Drop>>", on_drop)

    # ---- 手动添加 / 编辑 ----
    def show_word_form(self, word=None):
        self.clear()
        editing = word is not None
        self.header("编辑单词" if editing else "手动添加单词")

        body = tk.Frame(self.page, bg=BG)
        body.pack(fill="both", expand=True, padx=48, pady=8)

        def field(label, hint=""):
            tk.Label(body, text=label, font=f(11, True), bg=BG, fg=FG, anchor="w").pack(fill="x", pady=(10, 0))
            if hint:
                tk.Label(body, text=hint, font=f(9), bg=BG, fg=MUTED, anchor="w").pack(fill="x")

        kw = dict(relief="solid", bd=1, bg=CARD, fg=FG, insertbackground=FG)
        field("英文单词")
        e_word = tk.Entry(body, font=f(12), **kw)
        e_word.pack(fill="x", ipady=5)

        field("中文释义")
        e_meaning = tk.Entry(body, font=f(12), **kw)
        e_meaning.pack(fill="x", ipady=5)

        field("判定关键词", "用逗号分隔；测验时答案包含任意一个即判对。留空则自动从释义提取")
        e_kw = tk.Entry(body, font=f(11), **kw)
        e_kw.pack(fill="x", ipady=5)

        field("记忆技巧（可选）")
        t_tip = tk.Text(body, font=f(10), height=3, wrap="word", **kw)
        t_tip.pack(fill="x")

        field("例句（可选）", "一行一句；英文和中文翻译之间用 | 隔开，如 I need a refund. | 我需要退款。")
        t_ex = tk.Text(body, font=f(10), height=4, wrap="word", **kw)
        t_ex.pack(fill="x")

        if editing:
            e_word.insert(0, word["word"])
            e_meaning.insert(0, word["meaning"])
            e_kw.insert(0, "，".join(word.get("keywords", [])))
            t_tip.insert("1.0", word.get("tip", ""))
            t_ex.insert("1.0", "\n".join(word.get("examples", [])))

        def save_it():
            try:
                d = {
                    "word": e_word.get(),
                    "meaning": e_meaning.get(),
                    "keywords": [k for k in re.split(r"[，,、;；]", e_kw.get()) if k.strip()],
                    "tip": t_tip.get("1.0", "end").strip(),
                    "examples": [l for l in t_ex.get("1.0", "end").splitlines() if l.strip()],
                }
                new = make_word(d)
            except ValueError as ex:
                messagebox.showwarning("无法保存", str(ex))
                return
            if editing:
                for k in ("word", "meaning", "keywords", "tip", "examples"):
                    word[k] = new[k]
                self.save()
                self.show_list()
                return
            dup = next((x for x in self.words if x["word"].lower() == new["word"].lower()), None)
            if dup:
                messagebox.showwarning("已存在", "「%s」已在单词本里，可到单词本中编辑它。" % new["word"])
                return
            self.words.append(new)
            self.save()
            e_word.delete(0, "end"); e_meaning.delete(0, "end"); e_kw.delete(0, "end")
            t_tip.delete("1.0", "end"); t_ex.delete("1.0", "end")
            msg.configure(text="已添加「%s」，今天就会安排测验。可继续添加下一个。" % new["word"])
            e_word.focus_set()

        row = tk.Frame(body, bg=BG)
        row.pack(pady=16)
        self.button(row, "保存", save_it, primary=True).pack(side="left", padx=6)
        msg = tk.Label(body, text="", font=f(10), bg=BG, fg=GREEN)
        msg.pack()
        e_word.focus_set()

    # ---- 导入 ----
    def show_import(self):
        self.clear()
        self.header("导入单词")
        body = tk.Frame(self.page, bg=BG)
        body.pack(fill="both", expand=True, padx=48, pady=8)
        tk.Label(body, text="把 Claude 生成的 JSON 数据粘贴到下面（格式见文件夹里的「使用说明.txt」）",
                 font=f(10), bg=BG, fg=MUTED, anchor="w").pack(fill="x", pady=(4, 6))
        txt = tk.Text(body, font=("Consolas", 10), height=16, relief="solid", bd=1,
                      wrap="word", bg=CARD, fg=FG, insertbackground=FG)
        txt.pack(fill="both", expand=True)

        result = tk.Label(body, text="", font=f(10), bg=BG, fg=GREEN, anchor="w", justify="left")

        def do_import():
            try:
                items = parse_import(txt.get("1.0", "end"))
            except ValueError as ex:
                messagebox.showwarning("导入失败", str(ex))
                return
            added, updated = 0, 0
            for it in items:
                dup = next((x for x in self.words if x["word"].lower() == it["word"].lower()), None)
                if dup:
                    for k in ("meaning", "keywords", "tip", "examples"):
                        dup[k] = it[k]
                    updated += 1
                else:
                    self.words.append(it)
                    added += 1
            self.save()
            txt.delete("1.0", "end")
            result.configure(text="导入完成：新增 %d 个，更新 %d 个。新词今天就会安排测验。" % (added, updated))

        row = tk.Frame(body, bg=BG)
        row.pack(pady=10)
        self.button(row, "导入", do_import, primary=True).pack()
        result.pack(fill="x")

    # ---- 单词本 ----
    def show_list(self):
        self.clear()
        top = self.header("单词本")
        search_var = tk.StringVar()
        se = tk.Entry(top, textvariable=search_var, font=f(10), width=22, relief="solid",
                      bd=1, bg=CARD, fg=FG, insertbackground=FG)
        se.pack(side="right", ipady=3)
        tk.Label(top, text="搜索：", font=f(10), bg=BG, fg=MUTED).pack(side="right")

        body = tk.Frame(self.page, bg=BG)
        body.pack(fill="both", expand=True, padx=24, pady=8)

        style = ttk.Style(self)
        style.configure("Treeview", rowheight=30, font=f(10), background=CARD,
                        fieldbackground=CARD, foreground=FG)
        style.configure("Treeview.Heading", font=f(10, True))

        cols = ("word", "meaning", "status", "due", "wrong")
        tree = ttk.Treeview(body, columns=cols, show="headings")
        heads = (("word", "单词", 140), ("meaning", "中文释义", 300),
                 ("status", "状态", 100), ("due", "下次复习", 100), ("wrong", "答错", 60))
        for cid, text, width in heads:
            tree.heading(cid, text=text)
            tree.column(cid, width=width, anchor="w")
        sb = ttk.Scrollbar(body, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=sb.set)
        tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="left", fill="y")

        def refresh(*_):
            tree.delete(*tree.get_children())
            key = search_var.get().strip().lower()
            for i, w in enumerate(sorted(self.words, key=lambda x: x.get("due", ""))):
                if key and key not in w["word"].lower() and key not in w["meaning"].lower():
                    continue
                tree.insert("", "end", iid=str(self.words.index(w)), values=(
                    w["word"], w["meaning"], level_text(w), w.get("due", ""), w.get("wrong_count", 0)))

        search_var.trace_add("write", refresh)
        refresh()

        def selected_word():
            sel = tree.selection()
            if not sel:
                messagebox.showinfo("提示", "请先在列表里选中一个单词")
                return None
            return self.words[int(sel[0])]

        def view_detail(_event=None):
            w = selected_word()
            if not w:
                return
            win = tk.Toplevel(self)
            win.title(w["word"])
            win.configure(bg=CARD)
            win.geometry("620x480")
            tk.Label(win, text=w["word"], font=("Segoe UI", 22, "bold"), bg=CARD, fg=FG).pack(pady=(16, 0))
            self.speak_button(win, w["word"], bg=CARD, size=14).pack()
            tk.Label(win, text=w["meaning"], font=f(13), bg=CARD, fg=FG, wraplength=500).pack()
            tk.Label(win, text="关键词：%s" % "、".join(w.get("keywords", [])), font=f(9),
                     bg=CARD, fg=MUTED, wraplength=500).pack(pady=4)
            if w.get("tip"):
                tk.Label(win, text=w["tip"], font=f(10), bg=CARD, fg=FG,
                         wraplength=520, justify="left").pack(pady=6, padx=20, anchor="w")
            for ex in [norm_example(e) for e in w.get("examples", [])]:
                tk.Label(win, text="· %s" % ex["en"], font=f(10), bg=CARD, fg=FG,
                         wraplength=520, justify="left").pack(padx=20, anchor="w")
                if ex["zh"]:
                    tk.Label(win, text="   %s" % ex["zh"], font=f(9), bg=CARD, fg=MUTED,
                             wraplength=520, justify="left").pack(padx=26, anchor="w")
            tk.Label(win, text="状态：%s　下次复习：%s　答对 %d 次　答错 %d 次" % (
                level_text(w), w.get("due", ""), w.get("right_count", 0), w.get("wrong_count", 0)),
                font=f(9), bg=CARD, fg=MUTED).pack(pady=12)

        tree.bind("<Double-1>", view_detail)

        def edit_word():
            w = selected_word()
            if w:
                self.show_word_form(w)

        def delete_word():
            w = selected_word()
            if not w:
                return
            if messagebox.askyesno("删除", "确定删除「%s」吗？学习记录也会一起删除。" % w["word"]):
                self.words.remove(w)
                self.save()
                refresh()

        row = tk.Frame(self.page, bg=BG)
        row.pack(pady=(0, 16))
        self.button(row, "查看详情", view_detail).pack(side="left", padx=6)
        self.button(row, "编辑", edit_word).pack(side="left", padx=6)
        self.button(row, "删除", delete_word, color=RED).pack(side="left", padx=6)


# ---------------- 自检 ----------------

def run_selftest():
    w = make_word({"word": "abundant", "meaning": "丰富的；大量的",
                   "keywords": ["丰富", "大量"], "tip": "t", "examples": ["e1"]})
    assert is_correct("丰富", w)
    assert is_correct("很丰富的", w)
    assert is_correct("大量的", w)
    assert not is_correct("贫穷", w)
    assert not is_correct("", w)
    w2 = make_word({"word": "refund", "meaning": "退款；退钱"})  # 无 keywords，自动提取
    assert "退款" in w2["keywords"]
    assert is_correct("退款", w2)
    lvl_word = make_word({"word": "x", "meaning": "y", "keywords": ["y"]})
    apply_correct(lvl_word)
    assert lvl_word["level"] == 1
    assert lvl_word["due"] == (datetime.date.today() + datetime.timedelta(days=1)).isoformat()
    apply_correct(lvl_word)
    assert lvl_word["level"] == 2
    apply_wrong(lvl_word)
    assert lvl_word["level"] == 0 and lvl_word["due"] == today() and lvl_word["wrong_count"] == 1
    apply_correct(lvl_word, wrong_this_session=True)
    assert lvl_word["level"] == 0
    items = parse_import('说明文字 [{"word":"a","meaning":"甲"},{"word":"b","meaning":"乙"}] 尾巴')
    assert len(items) == 2 and items[0]["word"] == "a"
    assert norm_example("Hello. | 你好。") == {"en": "Hello.", "zh": "你好。"}
    assert norm_example({"en": "Hi", "zh": "嗨"}) == {"en": "Hi", "zh": "嗨"}
    assert norm_example("Plain sentence.") == {"en": "Plain sentence.", "zh": ""}
    w3 = make_word({"word": "c", "meaning": "丙", "examples": ["A. | 甲。", {"en": "B.", "zh": "乙。"}]})
    assert w3["examples"][0]["zh"] == "甲。" and w3["examples"][1]["en"] == "B."
    assert split_word_input("give up, refund\nlandlord，refund") == ["give up", "refund", "landlord"]
    assert split_word_input("  \n") == []
    import tempfile
    import zipfile
    tmpd = tempfile.mkdtemp()
    tp = os.path.join(tmpd, "t.txt")
    with open(tp, "w", encoding="utf-8") as fp:
        fp.write("hello 你好 refund 退款")
    assert "refund 退款" in extract_file_text(tp)
    dp = os.path.join(tmpd, "t.docx")
    with zipfile.ZipFile(dp, "w") as z:
        z.writestr("word/document.xml",
                   "<w:document><w:p><w:r><w:t>hello 你好</w:t></w:r></w:p></w:document>")
    assert "hello 你好" in extract_file_text(dp)
    try:
        extract_file_text(os.path.join(tmpd, "t.xyz"))
        raise AssertionError("应当报错")
    except ValueError:
        pass
    assert blend("#000000", "#FFFFFF", 0.5) == "#7F7F7F"
    assert luminance("#FFFFFF") == 255 and luminance("#000000") == 0
    apply_image_palette(20, 20, 30)   # 深色图
    assert luminance(FG) > luminance(BG), "深色背景应配浅色字"
    apply_image_palette(230, 230, 220)  # 浅色图
    assert luminance(FG) < luminance(BG), "浅色背景应配深色字"
    reset_palette()
    assert BG == PALETTE_DEFAULT["BG"] and FG == PALETTE_DEFAULT["FG"]
    try:
        parse_import("[{}]")
        raise AssertionError("应当报错")
    except ValueError:
        pass
    print("selftest OK")


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        run_selftest()
    else:
        App().mainloop()
