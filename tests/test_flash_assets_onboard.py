"""Real-board check that every trimmed TTF lives and renders from internal Flash VFS.

Run with tests/board_runner.py after tools/deploy_flash_assets.py.  The expected
masks were generated independently by the host C library from build outputs;
the same outputs are SHA-256 checked by the deployer on the board.
"""
import gc, time, binascii
try:
    import hashlib
except ImportError:
    import uhashlib as hashlib
from firefly_native import TTFFont, stats as native_stats
from firefly_ui import Box, Text, render_tree, theme, fonts

EXPECTED = {
  "weights": {
    "Regular": {
      "info": [
        1000,
        1160,
        -293,
        0,
        5032,
        1
      ],
      "rows": [
        [
          "A",
          65,
          16,
          18,
          0,
          -18,
          15,
          288,
          "b8a839979e5b7645ee551af1c38a5534074eccf333a68d42191f832269aa7a30"
        ],
        [
          "eacute",
          233,
          12,
          20,
          1,
          -19,
          14,
          240,
          "4107c294239537e37ad87209e41e96f4f51f6f4ce74a41df101fba81a3e70248"
        ],
        [
          "alpha",
          945,
          14,
          15,
          1,
          -14,
          15,
          210,
          "00729635be0a4d822c9bbd80994b519fd841ff508817a23eb2ebc41aca7d029b"
        ],
        [
          "sqrt",
          8730,
          24,
          25,
          0,
          -22,
          24,
          600,
          "d104bcc081e12ebfe883d98f48493e3c233144d2b32834f227ae4e691561ec1d"
        ],
        [
          "boxdraw",
          9472,
          24,
          2,
          0,
          -10,
          24,
          48,
          "3107588feb4be4d97b52ff7235305e464e127d1bd18cc693e22b260c9cb6ce26"
        ],
        [
          "zhong",
          20013,
          20,
          23,
          2,
          -21,
          24,
          460,
          "7d4665eb1d003ab591f8625b49335a096198c7fa85f4915b00f886e7791cd4cd"
        ],
        [
          "a_cjk",
          38463,
          22,
          22,
          2,
          -20,
          24,
          484,
          "4955329366e1d6b292668de01c9882c62219eb263693370359af4fbeac98c76e"
        ]
      ]
    },
    "Medium": {
      "info": [
        1000,
        1160,
        -293,
        0,
        5032,
        1
      ],
      "rows": [
        [
          "A",
          65,
          16,
          18,
          0,
          -18,
          16,
          288,
          "9f923978daab26caa8dbc5582c30991d6d028bd93efb9143f80107c4cccade52"
        ],
        [
          "eacute",
          233,
          12,
          20,
          1,
          -19,
          14,
          240,
          "498300f2a210bee5383c547a91e6708374e43fe81a80a872b0c5e70e36f1aabc"
        ],
        [
          "alpha",
          945,
          14,
          15,
          1,
          -14,
          15,
          210,
          "d2ff14f61a35c0d6e95f149a50f7cb458d644fd75d13dc701bbc16b2b16b68c2"
        ],
        [
          "sqrt",
          8730,
          24,
          25,
          0,
          -22,
          24,
          600,
          "4f8dff21c097a62d756a24965f08650c156694766d138a2adbb032ecbcb95365"
        ],
        [
          "boxdraw",
          9472,
          24,
          2,
          0,
          -10,
          24,
          48,
          "3107588feb4be4d97b52ff7235305e464e127d1bd18cc693e22b260c9cb6ce26"
        ],
        [
          "zhong",
          20013,
          20,
          23,
          2,
          -21,
          24,
          460,
          "7c32709597163e08987768d00004332f91358b85d95dea4f718876db700079bb"
        ],
        [
          "a_cjk",
          38463,
          23,
          22,
          1,
          -20,
          24,
          506,
          "89fce3d425a789e0a474cc290a76b56756dee02ce5daf59812b1fd7a253949c7"
        ]
      ]
    },
    "Bold": {
      "info": [
        1000,
        1160,
        -293,
        0,
        5032,
        1
      ],
      "rows": [
        [
          "A",
          65,
          17,
          18,
          0,
          -18,
          17,
          306,
          "5b062a29bec61f4526df9c61dd4d106d70406dbec4d951108af776efe67ba5b1"
        ],
        [
          "eacute",
          233,
          13,
          20,
          1,
          -19,
          14,
          260,
          "45bcf3d8b8707bf3f44d2927a649dd6cf9c7656c6adbc74f87d55bd9fc56f343"
        ],
        [
          "alpha",
          945,
          15,
          15,
          1,
          -14,
          16,
          225,
          "d9417d0e2094ba24ed768fb091dc7ba5ad02bd78e4e73b098f3c1945f67e4d85"
        ],
        [
          "sqrt",
          8730,
          24,
          25,
          0,
          -22,
          24,
          600,
          "751d462ad9515ca7f49dec4ef1e9ac1c35cc9c056c4898929280114c75616d60"
        ],
        [
          "boxdraw",
          9472,
          24,
          2,
          0,
          -10,
          24,
          48,
          "3107588feb4be4d97b52ff7235305e464e127d1bd18cc693e22b260c9cb6ce26"
        ],
        [
          "zhong",
          20013,
          20,
          24,
          2,
          -21,
          24,
          480,
          "531ea6378285c9a269c7715f8f9b15532e511aa6f88828fe51ecaff3a7a0e8b3"
        ],
        [
          "a_cjk",
          38463,
          23,
          23,
          1,
          -20,
          24,
          529,
          "997a8ba1c95592210d455ee36000df01b89356c72011c7df15ff14fbaf958380"
        ]
      ]
    }
  },
  "icons": {
    "info": [
      500,
      500,
      0,
      0,
      6,
      0
    ],
    "arrow_right": [
      61825,
      16,
      14,
      2,
      -17,
      20,
      224,
      "693e3f764cea8507da09e750743e3c0359f1e03f068af5f0502b784a627d50ce"
    ],
    "calculator": [
      61962,
      12,
      16,
      4,
      -18,
      20,
      192,
      "f69a045884d6c242d19d598143bc364e437138c32d87b78169aceb59ddfbcd3b"
    ],
    "apps": [
      61747,
      15,
      15,
      3,
      -18,
      20,
      225,
      "1a36919e31b6af44800b6200eac17d210fa4812ded854e0dba5e6eda51c5ceb4"
    ],
    "apps_list": [
      63691,
      16,
      16,
      2,
      -18,
      20,
      256,
      "b10820f34d31ec08258fc29036e6b8b4155bb5c10b82557003d9682b9fc4f156"
    ],
    "settings": [
      63145,
      18,
      18,
      1,
      -19,
      20,
      324,
      "f1d8fa0ed1af01729f1e21f00d4e5dbaff634e8eea4648720a4d508e8842e406"
    ]
  }
}

def mask_sha(mask):
    h = hashlib.sha256()
    h.update(mask)
    return binascii.hexlify(h.digest()).decode()

def check_glyph(font, label, expected, px):
    cp, w, h, xoff, yoff, advance, size, digest = expected
    glyph = font.glyph(cp, px)
    assert glyph is not None, label
    gw, gh, gx, gy, ga, mask = glyph
    assert (gw, gh, gx, gy, ga) == (w, h, xoff, yoff, advance), (label, glyph[:5])
    assert len(mask) == size and mask_sha(mask) == digest, label
    print("FLASH_TRIM_GLYPH", label, "cp=0x%X" % cp, "px=%d" % px,
          "dims=%d,%d,%d,%d" % (gw, gh, gx, gy), "advance=%d" % ga,
          "mask_bytes=%d" % size, "sha256=" + digest)

print("FLASH_TRIM_ONBOARD_START", "native", native_stats(), "free", gc.mem_free())
print("FLASH_VFS_STATVFS", tuple(__import__("os").statvfs("/")))
for weight in ("Regular", "Medium", "Bold"):
    exp = EXPECTED["weights"][weight]
    path = "/resources/fonts/EspCalcSans-%s.ttf" % weight
    f = open(path, "rb")
    size = __import__("os").stat(path)[6]
    font = TTFFont(f, size)
    assert tuple(font.info()) == tuple(exp["info"]), (weight, font.info())
    print("FLASH_TRIM_OPEN", weight, "bytes=%d" % size, "info=%s" % (tuple(font.info()),))
    for row in exp["rows"]:
        check_glyph(font, weight + ":" + row[0], row[1:], 24)
    assert font.glyph(0x1F600, 24) is None, "emoji outside trimmed coverage unexpectedly mapped"
    print("FLASH_TRIM_MISSING_OK", weight, "cp=0x1F600", "glyph=None")
    font.close(); f.close()
icon_exp = EXPECTED["icons"]
path = "/resources/icons/FluentSystemIcons-Regular.ttf"
f = open(path, "rb")
icon_font = TTFFont(f, __import__("os").stat(path)[6])
assert tuple(icon_font.info()) == tuple(icon_exp["info"]), icon_font.info()
print("FLASH_TRIM_OPEN icons bytes=%d" % __import__("os").stat(path)[6], "info=%s" % (tuple(icon_font.info()),))
for label in ("arrow_right", "calculator", "apps", "apps_list", "settings"):
    check_glyph(icon_font, "icons:" + label, icon_exp[label], 20)
assert icon_font.glyph(0x1F600, 20) is None
icon_font.close(); f.close()
print("FLASH_TRIM_STORED_FONTS_PASS weights=3 icons=5")

# Now exercise the deployed Python layer through the public native frame API.
fonts.install_ttf_fonts()
gc.collect()
rt = fonts.get_runtime()
assert rt.available and rt.base_dir == "/resources/fonts", rt.base_dir
face = rt.faces["regular"]
assert face.path.endswith("/resources/fonts/EspCalcSans-Regular.ttf"), face.path
assert face.glyph_count == 5032 and face.size == 1227840
print("FLASH_TRIM_RUNTIME", "path=" + face.path, "glyphs=%d" % face.glyph_count, "entries", rt.cache_entries)
root = Box(width=300, height=48, padding=8, background=theme.BACKGROUND, children=[Text("A\u03b1\u221a\u2500\u963f\u00e9", font="regular24", color=theme.ON_SURFACE)])
t0 = time.ticks_us()
cold = render_tree(root, 320, 240)
cold_us = time.ticks_diff(time.ticks_us(), t0)
cold_sha = binascii.hexlify(hashlib.sha256(bytes(cold.pixels)).digest()).decode()
print("FLASH_TRIM_RENDER_COLD us=%d sha256=%s runtime=%s c=%s io=%s" % (cold_us, cold_sha, (rt.hits, rt.misses, rt.missing, rt.io_errors), face.font.stats(), face.font.io_stats()))
assert cold_sha == "b2349836632fddeeafbeb4d84df9ba1993b58ffacd5b405088d567a901f73ea3" and rt.misses == 6 and rt.missing == 0 and rt.io_errors == 0
samples = []
before_c = face.font.stats(); before_io = face.font.io_stats()
for _ in range(7):
    t0 = time.ticks_us()
    warm = render_tree(root, 320, 240)
    samples.append(time.ticks_diff(time.ticks_us(), t0))
    assert bytes(warm.pixels) == bytes(cold.pixels)
assert face.font.stats() == before_c and face.font.io_stats() == before_io
ordered = sorted(samples)
print("FLASH_TRIM_RENDER_WARM us=" + ",".join(str(x) for x in samples), "median=%d" % ordered[3])
print("FLASH_TRIM_RUNTIME_AFTER", (rt.hits, rt.misses, rt.missing, rt.io_errors), "native", native_stats(), "free", gc.mem_free())

# The SD full face remains a usable boot fallback when the trimmed path is absent.
fonts.uninstall_ttf_fonts()
empty = fonts.install_ttf_fonts("/resources/no-such-font-dir")
assert not empty.available and len(empty.diagnostics) == 1
print("FLASH_TRIM_MISSING_PATH", empty.diagnostics)
full = fonts.install_ttf_fonts(fonts.SD_TTF_DIR)
assert full.available and len(full.faces) == 1
ff = full.faces["regular"]
assert ff.glyph_count == 34328 and ff.size == 10742764
print("FLASH_TRIM_SD_FALLBACK", "available", full.available, "path=" + ff.path, "glyphs=%d" % ff.glyph_count, "bytes=%d" % ff.size)
fonts.uninstall_ttf_fonts()
restored = fonts.install_ttf_fonts()
assert restored.available and restored.faces["regular"].glyph_count == 5032
print("FLASH_TRIM_ONBOARD_PASS restored=flash free=%d" % gc.mem_free())