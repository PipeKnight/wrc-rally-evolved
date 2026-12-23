"""Leave Windows enough commit for ADB, stock restoration and other active builds."""
import sys
import time


def available():
    if sys.platform!="win32": return None
    import ctypes
    from ctypes import c_uint32,c_uint64
    class Memory(ctypes.Structure):
        _fields_=[("length",c_uint32),("load",c_uint32)]+[
            (name,c_uint64) for name in ("physical","free","limit","commit_free","virtual","address_free","extended")]
    status=Memory()
    status.length=ctypes.sizeof(status)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
        raise ctypes.WinError()
    # ullAvailPageFile is the smaller of the system and process commit allowances.
    return dict(physical_mib=status.free>>20,commit_mib=status.commit_free>>20)


def guard():
    state=available()
    if state is not None and (state["physical_mib"]<2048 or state["commit_mib"]<8192):
        raise RuntimeError(f"insufficient host memory for a new phone trial: {state}")
    return state


def before_conditioning():
    """Wait out brief host build peaks before collecting fresh phone readings."""
    for attempt in range(60):
        try:
            return guard()
        except RuntimeError as error:
            if not attempt: print("Before conditioning:",error,flush=True)
            time.sleep(5)
    return guard()
