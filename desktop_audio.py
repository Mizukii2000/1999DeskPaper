"""Windows Core Audio session meters. Only peak levels are read."""
import ctypes as C
from ctypes import wintypes as W
from pathlib import PureWindowsPath
from uuid import UUID
import os

ole = C.WinDLL("ole32")
kernel = C.WinDLL("kernel32")

HRESULT = C.c_long
PTR = C.c_void_p
OUT = C.POINTER(PTR)


class GUID(C.Structure):
    _fields_ = [("a", W.DWORD), ("b", W.WORD), ("c", W.WORD), ("d", C.c_ubyte * 8)]


def guid(value):
    return GUID.from_buffer_copy(UUID(value).bytes_le)


class PropertyKey(C.Structure):
    _fields_ = [("format", GUID), ("id", W.DWORD)]


class PropVariant(C.Structure):
    _fields_ = [("type", W.WORD), ("reserved", W.WORD * 3), ("value", PTR), ("extra", PTR)]


class ProcessEntry(C.Structure):
    _fields_ = [
        ("size", W.DWORD), ("usage", W.DWORD), ("pid", W.DWORD), ("heap", C.c_size_t),
        ("module", W.DWORD), ("threads", W.DWORD), ("parent", W.DWORD),
        ("priority", W.LONG), ("flags", W.DWORD), ("exe", W.WCHAR * 260),
    ]


CLSID_ENUMERATOR = guid("bcde0395-e52f-467c-8e3d-c4579291692e")
IID_ENUMERATOR = guid("a95664d2-9614-4f35-a746-de8db63617e6")
IID_SESSION_MANAGER = guid("77aa99a0-1bd6-484f-8bc7-2c654c9a9b6f")
IID_SESSION_CONTROL2 = guid("bfb7ff88-7239-4fc9-8fa2-07c950be9c6d")
IID_METER = guid("c02216f6-8c67-4b5b-9d00-d008e73e0064")
FRIENDLY_NAME = PropertyKey(guid("a45c254e-df1c-4efd-8020-67d146a850e0"), 14)

ole.CoInitializeEx.argtypes = (PTR, W.DWORD)
ole.CoInitializeEx.restype = HRESULT
ole.CoCreateInstance.argtypes = (C.POINTER(GUID), PTR, W.DWORD, C.POINTER(GUID), OUT)
ole.CoCreateInstance.restype = HRESULT
ole.CoTaskMemFree.argtypes = (PTR,)
ole.PropVariantClear.argtypes = (C.POINTER(PropVariant),)
kernel.CreateToolhelp32Snapshot.argtypes = (W.DWORD, W.DWORD)
kernel.CreateToolhelp32Snapshot.restype = W.HANDLE
kernel.Process32FirstW.argtypes = kernel.Process32NextW.argtypes = (W.HANDLE, C.POINTER(ProcessEntry))
kernel.OpenProcess.argtypes = (W.DWORD, W.BOOL, W.DWORD)
kernel.OpenProcess.restype = W.HANDLE
kernel.QueryFullProcessImageNameW.argtypes = (W.HANDLE, W.DWORD, W.LPWSTR, C.POINTER(W.DWORD))
kernel.CloseHandle.argtypes = (W.HANDLE,)


def check(result):
    if result < 0:
        raise OSError(f"Windows 音频暂不可用（0x{result & 0xffffffff:08X}）")
    return result


class Interface:
    def __init__(self, pointer):
        self.pointer = pointer

    def call(self, index, types=(), *args, result=HRESULT):
        table = C.cast(self.pointer, C.POINTER(C.POINTER(PTR))).contents
        function = C.WINFUNCTYPE(result, PTR, *types)(table[index])
        return function(self.pointer, *args)

    def pointer_at(self, index, types=(), *args):
        output = PTR()
        check(self.call(index, (*types, OUT), *args, C.byref(output)))
        if not output:
            raise OSError("Windows 没有返回音频接口")
        return Interface(output)

    def query(self, iid):
        return self.pointer_at(0, (C.POINTER(GUID),), C.byref(iid))

    def scalar(self, index, kind):
        value = kind()
        check(self.call(index, (C.POINTER(kind),), C.byref(value)))
        return value.value

    def close(self):
        if self.pointer:
            self.call(2, result=W.ULONG)
            self.pointer = None

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()


def process_tree():
    processes = {}
    snapshot = kernel.CreateToolhelp32Snapshot(2, 0)
    if snapshot in (None, PTR(-1).value):
        return processes
    try:
        entry = ProcessEntry()
        entry.size = C.sizeof(entry)
        found = kernel.Process32FirstW(snapshot, C.byref(entry))
        while found:
            processes[entry.pid] = (entry.parent, entry.exe)
            found = kernel.Process32NextW(snapshot, C.byref(entry))
    finally:
        kernel.CloseHandle(snapshot)
    return processes


def own_process(pid, tree):
    seen = set()
    while pid and pid not in seen:
        if pid == os.getpid():
            return True
        seen.add(pid)
        pid = tree.get(pid, (0, ""))[0]
    return False


def executable_path(pid):
    handle = kernel.OpenProcess(0x1000, False, pid)
    if not handle:
        return ""
    try:
        buffer = C.create_unicode_buffer(32768)
        size = W.DWORD(len(buffer))
        if kernel.QueryFullProcessImageNameW(handle, 0, buffer, C.byref(size)):
            return buffer.value
    finally:
        kernel.CloseHandle(handle)
    return ""


class CoreAudio:
    def __init__(self):
        mode = ole.CoInitializeEx(None, 2)
        if mode != -2147417850:  # Qt can already have initialized COM in another apartment.
            check(mode)
        self.initialized = mode >= 0
        self.enumerator = None
        self.meters = []
        pointer = PTR()
        try:
            check(ole.CoCreateInstance(C.byref(CLSID_ENUMERATOR), None, 1,
                                       C.byref(IID_ENUMERATOR), C.byref(pointer)))
            self.enumerator = Interface(pointer)
        except OSError:
            self.close()
            raise

    def device(self, device_id):
        if device_id:
            return self.enumerator.pointer_at(5, (W.LPCWSTR,), device_id)
        return self.enumerator.pointer_at(4, (C.c_int, C.c_int), 0, 1)

    def devices(self):
        result = []
        with self.enumerator.pointer_at(3, (C.c_int, W.DWORD), 0, 1) as collection:
            for index in range(collection.scalar(3, W.UINT)):
                try:
                    with collection.pointer_at(4, (W.UINT,), index) as device:
                        pointer = device.scalar(5, PTR)
                        try:
                            device_id = C.wstring_at(pointer)
                        finally:
                            ole.CoTaskMemFree(pointer)
                        with device.pointer_at(4, (W.DWORD,), 0) as store:
                            name = PropVariant()
                            try:
                                check(store.call(5, (C.POINTER(PropertyKey), C.POINTER(PropVariant)),
                                                 C.byref(FRIENDLY_NAME), C.byref(name)))
                                title = C.wstring_at(name.value) if name.type == 31 and name.value else ""
                            finally:
                                ole.PropVariantClear(C.byref(name))
                        result.append((device_id, title or "Windows 输出设备"))
                except OSError:
                    continue
        return result

    def clear(self):
        for _, meter in self.meters:
            meter.close()
        self.meters.clear()

    def programs(self, device_id):
        self.clear()
        result = {}
        tree = process_tree()
        with self.device(device_id) as device, device.pointer_at(
            3, (C.POINTER(GUID), W.DWORD, PTR), C.byref(IID_SESSION_MANAGER), 23, None
        ) as manager, manager.pointer_at(5) as sessions:
            for index in range(sessions.scalar(3, C.c_int)):
                try:
                    with sessions.pointer_at(4, (C.c_int,), index) as session:
                        if session.scalar(3, C.c_int) == 2:
                            continue
                        with session.query(IID_SESSION_CONTROL2) as control:
                            pid = control.scalar(14, W.DWORD)
                        if not pid or own_process(pid, tree):
                            continue
                        path = executable_path(pid)
                        name = PureWindowsPath(path).stem if path else PureWindowsPath(
                            tree.get(pid, (0, f"进程 {pid}"))[1]
                        ).stem
                        key = path.casefold() if path else f"pid:{pid}"
                        if "\\lafr\\" in key and name.casefold() == "electron":
                            name = "LAFR 有声书"
                        meter = session.query(IID_METER)
                        self.meters.append((key, meter))
                        result[key] = (name, path)
                except OSError:
                    continue
        return result

    def peak(self, program):
        levels = []
        for key, meter in self.meters:
            if key == program:
                try:
                    levels.append(meter.scalar(3, C.c_float))
                except OSError:
                    continue
        return max(levels, default=0.0)

    def close(self):
        self.clear()
        if self.enumerator:
            self.enumerator.close()
            self.enumerator = None
        if self.initialized:
            ole.CoUninitialize()
            self.initialized = False
