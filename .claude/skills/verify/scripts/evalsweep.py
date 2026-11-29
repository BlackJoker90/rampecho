#!/usr/bin/env python3
# Compare pgprobe.py output of grey RGB_S sweeps with the expected scanout code.
#   evalsweep.py OUTPUT.txt BITS [ycc] [limited|full]   (BITS = link bpc, 8 or 10)
# Expected in RGB Limited passthrough / RGB Full: R=G=B=code at 10 bpc; at
# 8 bpc the daemon rounds to the nearest code, (code+2)>>2, top code 255
# (daemon.pm calman_scale_value). With "ycc" (YCbCr 4:4:4: R=Cb G=Cr B=Y)
# only B=Y is compared.
# "limited" / "full" (the range Calman's levels are computed for) adds the
# daemon's percent-grey rule (daemon.pm calman_codes_out): at 8 bpc a grey
# off the 8-bit grid that is Calman's 10-bit code of a whole percent goes
# out as that percent's 8-bit code (0082 = 2 % Limited: 20, not 21).
import re, sys

bits = int(sys.argv[2]) if len(sys.argv) > 2 else 8
opts = sys.argv[3:]
ycc = "ycc" in opts
levels = "limited" if "limited" in opts else ("full" if "full" in opts else "")


def level_code(percent, limited, ten_bit):
    # daemon.pm calman_level_code: Calman's level formula, half up.
    if limited:
        scale, offset = (8.76, 64) if ten_bit else (2.19, 16)
    else:
        scale, offset = (10.23, 0) if ten_bit else (2.55, 0)
    x = scale * percent + offset
    code = int(x)
    if x - code >= 0.5:
        code += 1
    return code


def percent_grey_8bit(code, limited):
    for percent in range(0, 110 if limited else 101):
        if level_code(percent, limited, True) == code:
            return level_code(percent, limited, False)
    return None


def expected(code):
    if bits >= 10:
        return code
    shift = 10 - bits
    if code >= 1023:
        return (1 << bits) - 1
    if levels and bits == 8 and code % 4:
        grey = percent_grey_8bit(code, levels == "limited")
        if grey is not None:
            return grey
    return min((code + (1 << (shift - 1))) >> shift, (1 << bits) - 1)


ok, bad = 0, []
for line in open(sys.argv[1]):
    m = re.search(r"\[(\d{4}),\d{4},\d{4},\d+\].*?R=(\d+) G=(\d+) B=(\d+)", line)
    if not m:
        continue
    code = int(m.group(1))
    exp = expected(code)
    got = tuple(int(x) for x in m.groups()[1:])
    if (got[2] == exp) if ycc else (got == (exp,) * 3):
        ok += 1
    else:
        bad.append((code, exp, got))
print("exact %d, off %d" % (ok, len(bad)))
for b in bad[:20]:
    print("  code %04d expected %d got %s" % b)
sys.exit(1 if bad else 0)
