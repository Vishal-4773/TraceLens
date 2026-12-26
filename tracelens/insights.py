"""Privacy-conscious local explanations. No model download, network request or remote inference."""

import os
import re
import time
from collections import Counter
from datetime import datetime

import psutil


def tcp_counts():
    """Retain only established TCP counts by PID, never peer addresses."""
    try:
        return Counter(
            c.pid
            for c in psutil.net_connections(kind="tcp")
            if c.pid and c.status == psutil.CONN_ESTABLISHED
        )
    except (psutil.Error, OSError, NotImplementedError, RuntimeError):
        return None


def startup_items():
    """Current Windows view of Run keys and startup folders, names only."""
    if os.name != "nt":
        return None
    import winreg

    items = set()
    for hive, scope in [(winreg.HKEY_CURRENT_USER, "User"), (winreg.HKEY_LOCAL_MACHINE, "Machine")]:
        try:
            with winreg.OpenKey(hive, r"Software\Microsoft\Windows\CurrentVersion\Run") as k:
                for i in range(min(300, winreg.QueryInfoKey(k)[1])):
                    name = winreg.EnumValue(k, i)[0]
                    if name:
                        items.add((scope + " / Run", name[:120]))
        except OSError:
            continue
    for root, scope in [("APPDATA", "User"), ("PROGRAMDATA", "Machine")]:
        if not os.environ.get(root):
            continue
        folder = os.path.join(
            os.environ[root], "Microsoft", "Windows", "Start Menu", "Programs", "Startup"
        )
        try:
            with os.scandir(folder) as files:
                for f in files:
                    if f.name.lower() != "desktop.ini" and f.is_file(follow_symlinks=False):
                        items.add((scope + " / Startup", f.name[:120]))
        except OSError:
            continue
    return sorted(items)


class Resources:
    """Runs in a worker, independent of ML collection. Match processes by PID and birth time."""

    def __init__(self):
        self.before = {}
        self.at = None
        self.startup = None
        self.due = 0
        self.cores = psutil.cpu_count() or 1

    def sample(self, now=None):
        now = time.monotonic() if now is None else now
        if now >= self.due:
            self.due = now + 60
            startup = startup_items()
            new = (
                []
                if self.startup is None or startup is None
                else sorted(set(startup) - set(self.startup))
            )
            self.startup = startup
        else:
            new = []
        dt = now - self.at if self.at is not None else 0
        counts = tcp_counts()
        previous = self.before
        current = {}
        groups = {}
        fields = ["name", "create_time", "cpu_times", "memory_info", "io_counters"]
        if "io_counters" not in psutil.Process.__dict__:
            fields.remove("io_counters")
        for pid in psutil.pids():
            try:
                if not pid:
                    continue
                p = psutil.Process(pid)
                d = p.as_dict(attrs=fields, ad_value=None)
                key = (p.pid, d.get("create_time"))
                title = "".join(c for c in (d.get("name") or "Unknown") if c.isprintable())[:100]
                if os.name == "nt" and title.lower() == "system idle process":
                    continue
                t = d.get("cpu_times")
                io = d.get("io_counters")
                mem = d.get("memory_info")
                used = t.user + t.system if t else None
                volume = io.read_bytes + io.write_bytes if io else None
                current[key] = (used, volume)
                old = previous.get(key, (None, None))
                row = groups.setdefault(
                    title, [0, None, None, None, 0 if counts is not None else None]
                )
                row[0] += 1
                if mem:
                    row[2] = (row[2] or 0) + mem.rss
                if counts is not None:
                    row[4] += counts.get(p.pid, 0)
                if key[1] is not None and 0.25 <= dt <= 12:
                    if used is not None and old[0] is not None and used >= old[0]:
                        row[1] = min(100, (row[1] or 0) + 100 * (used - old[0]) / dt / self.cores)
                    if volume is not None and old[1] is not None and volume >= old[1]:
                        row[3] = (row[3] or 0) + (volume - old[1]) / dt
            except (psutil.Error, OSError, AttributeError):
                continue
        self.before = current
        self.at = now
        return dict(
            rows=[(k, *v) for k, v in groups.items()],
            startup=self.startup,
            changes=new,
            stamp=datetime.now().strftime("%H:%M:%S"),
        )


def peak(rows, col):
    return max((r for r in rows if r[col] is not None), key=lambda r: r[col], default=None)


def topic(question):
    q = question.strip().casefold()
    for k, words in [
        ("alert", ("alert", "anomal", "warning", "flag", "ચેતવણી", "એલર્ટ", "अलर्ट", "चेतावनी")),
        ("files", ("file", "change", "રેનસમ", "ફાઇલ", "ફાઈલ", "फ़ाइल", "फाइल")),
        ("startup", ("startup", "login", "sign in", "શરૂઆત", "ચાલુ", "स्टार्ट")),
        (
            "net",
            (
                "wifi",
                "wi-fi",
                "network",
                "tcp",
                "internet",
                "connected",
                "જોડાયેલી",
                "जुड़े",
                "નેટ",
                "વાઇ",
                "नेट",
                "वाई",
            ),
        ),
        ("disk", ("disk", "drive", "ડિસ્ક", "डिस्क")),
        ("ram", ("memory", "ram", "મેમરી", "રેમ", "मेमोरी", "रैम")),
        ("cpu", ("cpu", "processor", "પ્રોસેસર", "प्रोसेसर")),
        (
            "slow",
            ("slow", "lag", "performance", "hang", "freeze", "ધીમ", "dhim", "dheem", "धीम", "सुस्त"),
        ),
    ]:
        if any((re.search(r"\bram\b", q) if w == "ram" else w in q) for w in words):
            return k
    return "help"


QUESTIONS = {
    "slow": ("Why is my PC slow?", "મારું PC ધીમું કેમ છે?", "मेरा PC धीमा क्यों है?"),
    "ram": ("Who uses memory?", "મેમરી કોણ વાપરે છે?", "मेमोरी कौन ले रहा है?"),
    "net": ("Which apps are connected?", "કઈ એપ જોડાયેલી છે?", "कौन से ऐप जुड़े हैं?"),
    "alert": ("Explain the latest alert", "છેલ્લું એલર્ટ સમજાવો", "पिछला अलर्ट समझाएँ"),
    "cpu": ("CPU usage", "CPU વપરાશ", "CPU का उपयोग"),
    "disk": ("Disk activity", "ડિસ્ક પ્રવૃત્તિ", "डिस्क गतिविधि"),
    "files": ("File changes", "ફાઇલમાં ફેરફાર", "फ़ाइल में बदलाव"),
    "startup": ("Startup apps", "શરૂઆતની એપ", "स्टार्टअप ऐप"),
}


def answer(kind, lang, rows, values, case, changes, starts):
    def say(en, gu, hi):
        return (en, gu, hi)[lang]

    waiting = say(
        "Waiting for a reading. Keep monitoring on for a few seconds.",
        "રીડિંગની રાહ છે. થોડી સેકન્ડ મોનિટર ચાલુ રાખો.",
        "रीडिंग का इंतज़ार है। कुछ सेकंड मॉनिटर चालू रखें।",
    )
    if kind == "alert":
        if not case:
            return say(
                "No ML alerts in this session. Check Windows Security for detected threats.",
                "આ સત્રમાં ML એલર્ટ નથી. જોખમ માટે Windows Security તપાસો.",
                "इस सत्र में ML अलर्ट नहीं हैं। खतरों के लिए Windows Security देखें।",
            )
        detail = case.context.split(" | ")[0]
        return say(
            f"At {case.stamp}, Isolation Forest flagged an unusual interval. {detail}. Check for an update or backup at that time. This score cannot confirm malware.",
            f"{case.stamp} પર મોડેલને અસામાન્ય પ્રવૃત્તિ દેખાઈ. {detail}. બેકઅપ કે અપડેટ ચાલતું હતું કે નહીં તપાસો. આ માલવેરનો પુરાવો નથી.",
            f"{case.stamp} पर मॉडल को असामान्य गतिविधि दिखी। {detail}। देखें कि बैकअप या अपडेट चल रहा था या नहीं। यह मैलवेयर का प्रमाण नहीं है।",
        )
    if kind == "files":
        return say(
            f"{changes} direct file changes observed since monitoring began for this folder. Check recent saves, sync or backups.",
            f"આ ફોલ્ડરમાં {changes} ફેરફાર નોંધાયા. સેવ, સિંક કે બેકઅપ તપાસો.",
            f"इस फ़ोल्डर में {changes} बदलाव दिखे। सेव, सिंक या बैकअप की जाँच करें।",
        )
    if kind == "startup":
        if starts is None:
            return say(
                "Windows startup list unavailable.",
                "Windows સ્ટાર્ટઅપ યાદી ઉપલબ્ધ નથી.",
                "Windows स्टार्टअप सूची उपलब्ध नहीं है।",
            )
        n = len(starts)
        return say(
            f"{n} visible startup entries. Review unfamiliar apps in Windows Settings → Apps → Startup.",
            f"{n} સ્ટાર્ટઅપ એન્ટ્રી દેખાય છે. અજાણી એપ Windows Settings માં તપાસો.",
            f"{n} स्टार्टअप एंट्री दिखीं। अनजान ऐप Windows Settings में जाँचें।",
        )
    if kind == "slow":
        available = [(k, values[k]) for k in ("cpu", "ram", "disk") if values.get(k) is not None]
        if not available:
            return waiting
        prefix = "   ·   ".join(f"{k.upper()} {x:.0f}%" for k, x in available)
        busy = [(v, k) for k, v in available if v >= dict(cpu=85, ram=85, disk=90)[k]]
        if not busy:
            return (
                prefix
                + "\n"
                + say(
                    "No high reading in this snapshot. Try again during a slowdown and check the app list below.",
                    "હાલમાં ઊંચો વપરાશ દેખાતો નથી. PC ધીમું થાય ત્યારે ફરી તપાસો.",
                    "अभी ज़्यादा उपयोग नहीं दिखा। PC धीमा होने पर दोबारा जाँचें।",
                )
            )
        return prefix + "\n" + answer(max(busy)[1], lang, rows, values, case, changes, starts)
    if kind not in ("cpu", "ram", "net", "disk"):
        return say(
            "Try a question about CPU, memory, disk, network, startup, files or alerts.",
            "CPU, મેમરી, ડિસ્ક, નેટ, સ્ટાર્ટઅપ, ફાઇલ કે એલર્ટ વિશે પૂછો.",
            "CPU, मेमोरी, डिस्क, नेटवर्क, स्टार्टअप, फ़ाइल या अलर्ट के बारे में पूछें।",
        )
    col = {"cpu": 2, "ram": 3, "disk": 4, "net": 5}[kind]
    winner = peak(rows, col)
    if not winner:
        return (
            waiting
            if kind != "net" or not rows
            else say("TCP counts unavailable.", "TCP ગણતરી ઉપલબ્ધ નથી.", "TCP गिनती उपलब्ध नहीं है।")
        )
    name = winner[0]
    value = winner[col]
    if value == 0:
        return say(
            "No measurable activity for this reading.",
            "હાલ માપી શકાય તેવી પ્રવૃત્તિ નથી.",
            "अभी कोई गतिविधि नहीं दिखी।",
        )
    fact = {
        "ram": f"{value / 2**20:,.0f} MiB RAM",
        "cpu": f"{value:.1f}% CPU",
        "disk": f"{value / 2**20:.2f} MiB/s I/O",
        "net": f"{value:.0f} TCP",
    }[kind]
    tip = {
        "ram": say(
            "Highest visible memory use. Save work before closing unused tabs or apps.",
            "સૌથી વધારે મેમરી વપરાય છે. બિનજરૂરી ટૅબ બંધ કરતાં પહેલાં કામ સેવ કરો.",
            "सबसे अधिक मेमोरी उपयोग। बेकार टैब बंद करने से पहले काम सेव करें।",
        ),
        "cpu": say(
            "Highest measured CPU share. Check whether this app is doing an update or export.",
            "CPU નો સૌથી વધારે વપરાશ. અપડેટ કે એક્સપોર્ટ ચાલે છે કે નહીં જુઓ.",
            "CPU का सबसे अधिक उपयोग। अपडेट या एक्सपोर्ट जाँचें।",
        ),
        "net": say(
            "Most established TCP connections. Connection count cannot tell how much data was transferred.",
            "સૌથી વધુ TCP કનેક્શન. આ સંખ્યા ડેટાનો વપરાશ બતાવતી નથી.",
            "सबसे अधिक TCP कनेक्शन। इनसे डेटा की मात्रा पता नहीं चलती।",
        ),
        "disk": say(
            "Most measured process I/O. It can include cached operations. Check file sync and backups.",
            "સૌથી વધુ I/O. તેમાં કૅશ પણ હોઈ શકે. સિંક અને બેકઅપ તપાસો.",
            "सबसे अधिक I/O। इसमें कैश भी शामिल हो सकता है। सिंक और बैकअप जाँचें।",
        ),
    }
    return f"{name}   ·   {fact}\n" + tip[kind]
