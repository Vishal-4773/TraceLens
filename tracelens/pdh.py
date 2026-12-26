"""Optional Windows Performance Data Helper (PDH) query.

The collector owns one query. English counter paths work on localized systems.
A wildcard is intentionally left intact for PdhGetFormattedCounterArrayW.
"""

import ctypes as ct
import math

DWORD = ct.c_uint32
HANDLE = ct.c_void_p
MORE_DATA = 0x800007D2
DOUBLE = 0x00000200
NOCAP100 = 0x00008000

COUNTERS = {
    "time": r"\Processor Information(_Total)\% Processor Time",
    "utility": r"\Processor Information(_Total)\% Processor Utility",
    "idle": r"\PhysicalDisk(*)\% Idle Time",
    "read": r"\PhysicalDisk(*)\Disk Read Bytes/sec",
    "write": r"\PhysicalDisk(*)\Disk Write Bytes/sec",
    "receive": r"\Network Interface(*)\Bytes Received/sec",
    "send": r"\Network Interface(*)\Bytes Sent/sec",
}


class Value(ct.Structure):
    # PDH_FMT_COUNTERVALUE has a DWORD followed by a union, read here as double.
    _fields_ = [("status", DWORD), ("number", ct.c_double)]


class Item(ct.Structure):
    _fields_ = [("name", ct.c_wchar_p), ("value", Value)]


def bind():
    lib = ct.WinDLL("pdh.dll", winmode=0x800)  # LOAD_LIBRARY_SEARCH_SYSTEM32
    pointer = ct.POINTER
    signatures = {
        "PdhOpenQueryW": [ct.c_wchar_p, ct.c_size_t, pointer(HANDLE)],
        "PdhAddEnglishCounterW": [HANDLE, ct.c_wchar_p, ct.c_size_t, pointer(HANDLE)],
        "PdhCollectQueryData": [HANDLE],
        "PdhGetFormattedCounterValue": [HANDLE, DWORD, pointer(DWORD), pointer(Value)],
        "PdhGetFormattedCounterArrayW": [
            HANDLE,
            DWORD,
            pointer(DWORD),
            pointer(DWORD),
            pointer(Item),
        ],
        "PdhCloseQuery": [HANDLE],
    }
    for name, args in signatures.items():
        fn = getattr(lib, name)
        fn.argtypes = args
        fn.restype = DWORD
    return lib


def reading(value):
    # 0 and 1 are PDH_CSTATUS_VALID_DATA and PDH_CSTATUS_NEW_DATA.
    if value.status in (0, 1) and math.isfinite(value.number) and value.number >= 0:
        return value.number
    return None


def array(lib, handle, network=False):
    fetch = lib.PdhGetFormattedCounterArrayW
    flags = DOUBLE | NOCAP100
    for _ in range(2):
        size, count = DWORD(), DWORD()
        if fetch(handle, flags, ct.byref(size), ct.byref(count), None) != MORE_DATA:
            break
        if not 0 < size.value <= 8 * 1024 * 1024:
            break
        buf = ct.create_string_buffer(size.value)
        rows = ct.cast(buf, ct.POINTER(Item))
        status = fetch(handle, flags, ct.byref(size), ct.byref(count), rows)
        if status == MORE_DATA:
            continue  # A drive was attached. Ask for the new size from scratch.
        if status or count.value * ct.sizeof(Item) > len(buf):
            break
        result = {}
        for i in range(count.value):
            name = rows[i].name
            if name and name.strip() and (network or name.split()[0].isdigit()):
                result[name] = reading(rows[i].value)
        return result
    return {}


class Query:
    def __init__(self, lib=None):
        self.lib = lib if lib is not None else bind()
        self.query = HANDLE()
        self.handles = {}
        status = self.lib.PdhOpenQueryW(None, 0, ct.byref(self.query))
        if status:
            raise OSError(f"PDH query unavailable (0x{status:08x})")
        try:
            for key, path in COUNTERS.items():
                h = HANDLE()
                if not self.lib.PdhAddEnglishCounterW(self.query, path, 0, ct.byref(h)):
                    self.handles[key] = h
            self.ready = self.lib.PdhCollectQueryData(self.query) == 0
        except Exception:
            self.close()
            raise

    def sample(self):
        if self.lib.PdhCollectQueryData(self.query):
            self.ready = False
            return {}
        if not self.ready:
            self.ready = True
            return {}
        values = {}
        for key, handle in self.handles.items():
            if key in ("time", "utility"):
                data = Value()
                if not self.lib.PdhGetFormattedCounterValue(handle, DOUBLE, None, ct.byref(data)):
                    values[key] = reading(data)
            else:
                values[key] = array(self.lib, handle, network=key in ("receive", "send"))
        return values

    def close(self):
        if self.query:
            self.lib.PdhCloseQuery(self.query)
            self.query = None
