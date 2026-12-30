"""Read IPv4 interface metadata using Windows IP Helper; never mutates routes.

The x64 layout is the prefix of the public IP_ADAPTER_ADDRESSES_LH ABI through
FirstGatewayAddress (Windows Vista+). Only addresses, alias, description,
index and default gateways are copied; the buffer and all pointers stay local.
See https://learn.microsoft.com/windows/win32/api/iphlpapi/nf-iphlpapi-getadaptersaddresses
and https://learn.microsoft.com/windows/win32/api/iptypes/ns-iptypes-ip_adapter_addresses_lh.
"""
import ctypes as C
import socket

_AF_INET = 2
_FLAGS = 0x0002 | 0x0004 | 0x0008 | 0x0080 | 0x0100
_BUFFER_OVERFLOW = 111
_NO_DATA = (232, 1228)  # ERROR_NO_DATA, ERROR_ADDRESS_NOT_ASSOCIATED (DHCP)
_START_SIZE = 15 * 1024
_MAX_SIZE = 4 * 1024 * 1024


class _SocketAddress(C.Structure):
    _fields_ = [("ptr", C.c_void_p), ("length", C.c_int32)]


class _AddressNode(C.Structure):
    # The unicast and gateway LH structures share this prefix.
    _fields_ = [("length", C.c_uint32), ("flags", C.c_uint32),
                ("next", C.c_void_p), ("address", _SocketAddress)]


class _Adapter(C.Structure):
    _fields_ = [
        ("length", C.c_uint32), ("index", C.c_uint32),
        ("next", C.c_void_p), ("adapter_name", C.c_void_p),
        ("unicast", C.c_void_p), ("anycast", C.c_void_p),
        ("multicast", C.c_void_p), ("dns", C.c_void_p),
        ("dns_suffix", C.c_void_p), ("description", C.c_void_p),
        ("friendly_name", C.c_void_p), ("physical_address", C.c_uint8 * 8),
        ("physical_length", C.c_uint32), ("flags", C.c_uint32),
        ("mtu", C.c_uint32), ("if_type", C.c_uint32),
        ("oper_status", C.c_uint32), ("ipv6_index", C.c_uint32),
        ("zone_indices", C.c_uint32 * 16), ("first_prefix", C.c_void_p),
        ("tx_speed", C.c_uint64), ("rx_speed", C.c_uint64),
        ("first_wins", C.c_void_p), ("gateway", C.c_void_p),
    ]


def _parse_buffer(buffer):
    start = C.addressof(buffer)
    end = start + C.sizeof(buffer)

    def require(ptr, length):
        if not ptr or length < 0 or ptr < start or length > end - ptr:
            raise ValueError("IP Helper pointer outside buffer")

    def nodes(ptr, struct):
        seen = set()
        while ptr:
            if ptr in seen:
                raise ValueError("IP Helper linked list cycle")
            seen.add(ptr)
            require(ptr, 4)
            length = C.c_uint32.from_address(ptr).value
            if length < C.sizeof(struct):
                raise ValueError("IP Helper node ABI length")
            require(ptr, length)
            row = struct.from_address(ptr)
            yield row
            ptr = row.next

    def wide(ptr):
        if not ptr:
            return ""
        require(ptr, 2)
        raw = C.string_at(ptr, min(2048, end - ptr))
        for i in range(0, len(raw)-1, 2):
            if raw[i:i+2] == bytes(2):
                return raw[:i].decode("utf-16-le", errors="replace")
        raise ValueError("IP Helper string not terminated")

    def addresses(ptr):
        result = []
        for node in nodes(ptr, _AddressNode):
            addr = node.address
            if not addr.ptr or addr.length < 2:
                continue
            require(addr.ptr, addr.length)
            raw = C.string_at(addr.ptr, min(addr.length, 16))
            if int.from_bytes(raw[:2], "little") == _AF_INET and len(raw) >= 16:
                ip = socket.inet_ntoa(raw[4:8])
                if ip not in result:
                    result.append(ip)
        return result

    rows = []
    for a in nodes(start, _Adapter):
        ips = addresses(a.unicast)
        if not ips:
            continue
        rows.append({"name": wide(a.friendly_name), "desc": wide(a.description),
                     "index": int(a.index), "ips": ips, "gateway": addresses(a.gateway)})
    return rows


def read_adapter_rows(query=None):
    """Return native rows or raise on real API/ABI failure. Empty is success."""
    # The shipped Windows helper and agent are x64. Validate offsets rather
    # than attempting to interpret a different ABI in a 32-bit interpreter.
    if C.sizeof(C.c_void_p) != 8 or C.sizeof(_Adapter) != 216 or _Adapter.gateway.offset != 208:
        raise ValueError("unsupported IP Helper ABI")
    if query is None:
        # Windows 10/11 IP Helper is part of System32, no installed dependency.
        lib = C.WinDLL("iphlpapi.dll", use_last_error=True, winmode=0x800)
        query = lib.GetAdaptersAddresses
        query.argtypes = [C.c_uint32, C.c_uint32, C.c_void_p, C.c_void_p,
                          C.POINTER(C.c_uint32)]
        query.restype = C.c_uint32

    size = _START_SIZE
    # Adapter changes can resize the required buffer between calls. Bound all
    # attempts and allocation; retry a later discovery tick after an error.
    for _ in range(3):
        buffer = C.create_string_buffer(size)
        needed = C.c_uint32(size)
        status = query(_AF_INET, _FLAGS, None, C.addressof(buffer), C.byref(needed))
        if status == 0:
            return _parse_buffer(buffer)
        if status in _NO_DATA:
            return []
        if status != _BUFFER_OVERFLOW:
            raise OSError(status, "GetAdaptersAddresses")
        size = max(size * 2, needed.value)
        if size > _MAX_SIZE:
            break
    raise OSError(_BUFFER_OVERFLOW, "GetAdaptersAddresses buffer limit")
