"""统一认证（one.ahu.edu.cn/cas）登录用的 strEnc，移植自 /cas/comm/js/des.js。

用法：rsa = str_enc(username + password + lt, "1", "2", "3")
只依赖标准库。对拍：与官方 des.js 逐字节一致（2026-12-10，固定向量加随机输入）。
"""

import struct

_S_BOXES = (
    ((14, 4, 13, 1, 2, 15, 11, 8, 3, 10, 6, 12, 5, 9, 0, 7),
     (0, 15, 7, 4, 14, 2, 13, 1, 10, 6, 12, 11, 9, 5, 3, 8),
     (4, 1, 14, 8, 13, 6, 2, 11, 15, 12, 9, 7, 3, 10, 5, 0),
     (15, 12, 8, 2, 4, 9, 1, 7, 5, 11, 3, 14, 10, 0, 6, 13)),
    ((15, 1, 8, 14, 6, 11, 3, 4, 9, 7, 2, 13, 12, 0, 5, 10),
     (3, 13, 4, 7, 15, 2, 8, 14, 12, 0, 1, 10, 6, 9, 11, 5),
     (0, 14, 7, 11, 10, 4, 13, 1, 5, 8, 12, 6, 9, 3, 2, 15),
     (13, 8, 10, 1, 3, 15, 4, 2, 11, 6, 7, 12, 0, 5, 14, 9)),
    ((10, 0, 9, 14, 6, 3, 15, 5, 1, 13, 12, 7, 11, 4, 2, 8),
     (13, 7, 0, 9, 3, 4, 6, 10, 2, 8, 5, 14, 12, 11, 15, 1),
     (13, 6, 4, 9, 8, 15, 3, 0, 11, 1, 2, 12, 5, 10, 14, 7),
     (1, 10, 13, 0, 6, 9, 8, 7, 4, 15, 14, 3, 11, 5, 2, 12)),
    ((7, 13, 14, 3, 0, 6, 9, 10, 1, 2, 8, 5, 11, 12, 4, 15),
     (13, 8, 11, 5, 6, 15, 0, 3, 4, 7, 2, 12, 1, 10, 14, 9),
     (10, 6, 9, 0, 12, 11, 7, 13, 15, 1, 3, 14, 5, 2, 8, 4),
     (3, 15, 0, 6, 10, 1, 13, 8, 9, 4, 5, 11, 12, 7, 2, 14)),
    ((2, 12, 4, 1, 7, 10, 11, 6, 8, 5, 3, 15, 13, 0, 14, 9),
     (14, 11, 2, 12, 4, 7, 13, 1, 5, 0, 15, 10, 3, 9, 8, 6),
     (4, 2, 1, 11, 10, 13, 7, 8, 15, 9, 12, 5, 6, 3, 0, 14),
     (11, 8, 12, 7, 1, 14, 2, 13, 6, 15, 0, 9, 10, 4, 5, 3)),
    ((12, 1, 10, 15, 9, 2, 6, 8, 0, 13, 3, 4, 14, 7, 5, 11),
     (10, 15, 4, 2, 7, 12, 9, 5, 6, 1, 13, 14, 0, 11, 3, 8),
     (9, 14, 15, 5, 2, 8, 12, 3, 7, 0, 4, 10, 1, 13, 11, 6),
     (4, 3, 2, 12, 9, 5, 15, 10, 11, 14, 1, 7, 6, 0, 8, 13)),
    ((4, 11, 2, 14, 15, 0, 8, 13, 3, 12, 9, 7, 5, 10, 6, 1),
     (13, 0, 11, 7, 4, 9, 1, 10, 14, 3, 5, 12, 2, 15, 8, 6),
     (1, 4, 11, 13, 12, 3, 7, 14, 10, 15, 6, 8, 0, 5, 9, 2),
     (6, 11, 13, 8, 1, 4, 10, 7, 9, 5, 0, 15, 14, 2, 3, 12)),
    ((13, 2, 8, 4, 6, 15, 11, 1, 10, 9, 3, 14, 5, 0, 12, 7),
     (1, 15, 13, 8, 10, 3, 7, 4, 12, 5, 6, 11, 0, 14, 9, 2),
     (7, 11, 4, 1, 9, 12, 14, 2, 0, 6, 10, 13, 15, 3, 5, 8),
     (2, 1, 14, 7, 4, 10, 8, 13, 15, 12, 9, 0, 3, 5, 6, 11)),
)

# initPermute / expandPermute / pPermute / finallyPermute / generateKeys 的下标表由原脚本的循环展开得到，
# 见文末 _build_tables()；运行期直接查表，避免逐位循环拖慢登录。
(_IP, _EP, _PP, _FP, _PC1, _KS_PICK, _SHIFT) = (None,) * 7


def _build_tables():
    global _IP, _EP, _PP, _FP, _PC1, _KS_PICK, _SHIFT
    ip = [0] * 64
    for i in range(4):
        m, n = 1 + 2 * i, 2 * i
        for j in range(7, -1, -1):
            k = 7 - j
            ip[i * 8 + k] = j * 8 + m
            ip[i * 8 + k + 32] = j * 8 + n

    ep = [0] * 48
    for i in range(8):
        ep[i * 6 + 0] = 31 if i == 0 else i * 4 - 1
        ep[i * 6 + 1], ep[i * 6 + 2] = i * 4 + 0, i * 4 + 1
        ep[i * 6 + 3], ep[i * 6 + 4] = i * 4 + 2, i * 4 + 3
        ep[i * 6 + 5] = 0 if i == 7 else i * 4 + 4

    pp = [15, 6, 19, 20, 28, 11, 27, 16, 0, 14, 22, 25, 4, 17, 30, 9,
          1, 7, 23, 13, 31, 26, 2, 8, 18, 12, 29, 5, 21, 10, 3, 24]
    fp = [39, 7, 47, 15, 55, 23, 63, 31, 38, 6, 46, 14, 54, 22, 62, 30,
          37, 5, 45, 13, 53, 21, 61, 29, 36, 4, 44, 12, 52, 20, 60, 28,
          35, 3, 43, 11, 51, 19, 59, 27, 34, 2, 42, 10, 50, 18, 58, 26,
          33, 1, 41, 9, 49, 17, 57, 25, 32, 0, 40, 8, 48, 16, 56, 24]

    pc1 = [0] * 56
    for i in range(7):
        for j in range(8):
            pc1[i * 8 + j] = 8 * (7 - j) + i

    ks = [13, 16, 10, 23, 0, 4, 2, 27, 14, 5, 20, 9, 22, 18, 11, 3, 25, 7, 15, 6, 26, 19, 12, 1,
          40, 51, 30, 36, 46, 54, 29, 39, 50, 44, 32, 47, 43, 48, 38, 55, 33, 52, 45, 41, 49, 35, 28, 31]

    _IP, _EP, _PP, _FP, _PC1, _KS_PICK = ip, ep, pp, fp, pc1, ks
    _SHIFT = [1, 1, 2, 2, 2, 2, 2, 2, 1, 2, 2, 2, 2, 2, 2, 1]


_build_tables()


def _to_units(text):
    """按 JS 的口径取 UTF-16 码元：字符串长度、切块、charAt 都以码元计。"""
    # surrogatepass：JS 字符串允许孤立代理项，这里按码元原样处理，不替它纠正。
    raw = text.encode("utf-16-le", "surrogatepass")
    return struct.unpack("<%dH" % (len(raw) // 2), raw)


def _units_to_bt(units):
    """最多 4 个码元 → 64 位；不足补 0。"""
    bits = [0] * 64
    for i in range(min(len(units), 4)):
        code = units[i]
        for j in range(16):
            bits[16 * i + j] = (code >> (15 - j)) & 1
    return bits


def _key_bytes(key):
    units = _to_units(key)
    return [_units_to_bt(units[i:i + 4]) for i in range(0, len(units), 4)]


def _generate_keys(key_byte):
    key = [key_byte[_PC1[i]] for i in range(56)]
    keys = []
    for shift in _SHIFT:
        key = key[shift:28] + key[:shift] + key[28 + shift:] + key[28:28 + shift]
        keys.append([key[i] for i in _KS_PICK])
    return keys


def _bits_to_nibble(bits):
    value = 0
    for bit in bits:
        value = value * 2 + bit
    return "%X" % value


def _enc(data_byte, key_byte):
    keys = _generate_keys(key_byte)
    ip = [data_byte[_IP[i]] for i in range(64)]
    left, right = ip[:32], ip[32:]
    for key in keys:
        # 一轮：新左 = 旧右；新右 = P(S(E(旧右) xor key)) xor 旧左
        e = [right[_EP[i]] ^ key[i] for i in range(48)]
        s_out = [0] * 32
        for m in range(8):
            row = e[m * 6] * 2 + e[m * 6 + 5]
            col = e[m * 6 + 1] * 8 + e[m * 6 + 2] * 4 + e[m * 6 + 3] * 2 + e[m * 6 + 4]
            value = _S_BOXES[m][row][col]
            s_out[m * 4 + 0], s_out[m * 4 + 1] = (value >> 3) & 1, (value >> 2) & 1
            s_out[m * 4 + 2], s_out[m * 4 + 3] = (value >> 1) & 1, value & 1
        new_right = [s_out[_PP[i]] ^ left[i] for i in range(32)]
        left, right = right, new_right
    final = right + left
    return [final[_FP[i]] for i in range(64)]


def _encrypt_block(units, keys):
    bits = _units_to_bt(units)
    for key in keys:
        bits = _enc(bits, key)
    return "".join(_bits_to_nibble(bits[i * 4:i * 4 + 4]) for i in range(16))


def str_enc(data, first_key="1", second_key="2", third_key="3"):
    """与 des.js 的 strEnc(data, firstKey, secondKey, thirdKey) 等价，返回大写十六进制。"""
    keys = []
    for key in (first_key, second_key, third_key):
        if key:
            keys.extend(_key_bytes(key))
    units = _to_units(data)
    if not units:
        return ""
    return "".join(_encrypt_block(units[start:start + 4], keys) for start in range(0, len(units), 4))


if __name__ == "__main__":
    import json
    import sys

    for line in sys.stdin:
        case = json.loads(line)
        assert str_enc(case["data"], "1", "2", "3") == case["hex"], case["data"]
    print("all vectors match")
