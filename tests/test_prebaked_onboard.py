# Real-board verification for the onboard Flash regular16 prebake layer.
import gc, time, binascii
try:
    import hashlib
except ImportError:
    import uhashlib as hashlib
from firefly_ui import Box, Text, layout_tree, render_tree, theme, fonts
from firefly_ui.renderer import measure_text
from firefly_native import stats as native_stats, version as native_version

def digest(surface):
    h = hashlib.sha256()
    h.update(bytes(surface.pixels))
    return binascii.hexlify(h.digest()).decode()

PURE_SHA = '27149cc08278c2bede56e6c1609b7724940af5cd18b966bab695897760b2ca86'
MIXED_SHA = 'a1e0c7313802af694de2d5d37949e90d6591f4fff313aa91f9475f270f03d753'
pure_root = Box(width=300, height=40, padding=4, background=theme.BACKGROUND,
                children=[Text('汉语言地理', font='regular16', color=theme.ON_SURFACE)])
mixed_root = Box(width=300, height=160, padding=8, gap=2, direction='vertical',
                 background=theme.BACKGROUND, children=[
                     Text('汉语言地理', font='regular16', color=theme.ON_SURFACE),
                     Text('永字算法', font='regular24', color=theme.ON_SURFACE),
                     Text('完整字库ABC永', font='regular32', color=theme.PRIMARY)])

version = native_version()
print('PREBAKE_ONBOARD_VERSION', version)
assert version == '0.3.1-native-font', version
boot_rt = fonts.get_runtime()
pb = fonts.get_prebaked_font()
print('PREBAKE_ONBOARD_BOOT', 'runtime_misses', boot_rt.misses, 'runtime_hits', boot_rt.hits,
      'pb_hits', pb.hits, 'pb_misses', pb.misses, 'pb_cached', len(pb.cache),
      'ttf_stats', boot_rt.faces['regular'].font.stats(), 'native', native_stats(),
      'free', gc.mem_free())
assert pb.glyph_count == 3755 and pb.px == 16 and pb.data_bytes == 459751
assert len(pb.data) == 512353 and pb.size == 512353

# Deterministic cold start for both caches, with the same files installed by main.
fonts.install_ttf_fonts()
pb = fonts.install_prebaked_fonts()
gc.collect()
rt = fonts.get_runtime()
font = rt.faces['regular'].font
assert rt.available and rt.cache_entries == 0 and rt.hits == 0 and rt.misses == 0
assert pb.hits == 0 and pb.misses == 0 and len(pb.cache) == 0
base_c = font.stats()
base_io = font.io_stats()
print('PREBAKE_ONBOARD_FRESH', 'c', base_c, 'io', base_io, 'native', native_stats(), 'free', gc.mem_free())

t0 = time.ticks_us()
cold = render_tree(pure_root, 320, 240)
cold_us = time.ticks_diff(time.ticks_us(), t0)
cold_sha = digest(cold)
print('PREBAKE_ONBOARD_PURE_COLD us=%d sha256=%s bytes=%d hits=%d misses=%d cached=%d c=%s io=%s runtime=%s native=%s' % (
      cold_us, cold_sha, len(bytes(cold.pixels)), pb.hits, pb.misses, len(pb.cache), font.stats(), font.io_stats(),
      (rt.hits, rt.misses), native_stats()))
assert cold_sha == PURE_SHA and len(bytes(cold.pixels)) == 153600
assert (pb.hits, pb.misses, len(pb.cache)) == (0, 5, 5)
assert font.stats() == base_c and font.io_stats() == base_io
assert (rt.hits, rt.misses) == (0, 0)
assert measure_text('汉语言地理', 'regular16') == 80
assert (pb.hits, pb.misses) == (5, 5)

samples = []
for i in range(7):
    t0 = time.ticks_us()
    warm = render_tree(pure_root, 320, 240)
    samples.append(time.ticks_diff(time.ticks_us(), t0))
    assert digest(warm) == PURE_SHA
    assert font.stats() == base_c and font.io_stats() == base_io
print('PREBAKE_ONBOARD_PURE_WARM_US', ','.join(str(x) for x in samples))
print('PREBAKE_ONBOARD_PURE_AFTER', 'hits', pb.hits, 'misses', pb.misses, 'cached', len(pb.cache),
      'c', font.stats(), 'io', font.io_stats(), 'runtime', (rt.hits, rt.misses), 'native', native_stats(), 'free', gc.mem_free())
assert (pb.hits, pb.misses) == (5 + 7 * 5, 5)
assert font.stats() == base_c and font.io_stats() == base_io and (rt.hits, rt.misses) == (0, 0)

# Mixed frame: regular16 common Han comes from Flash prebake; larger sizes use the trimmed Flash TTF.
before_pb = (pb.hits, pb.misses)
before_native = native_stats()
t0 = time.ticks_us()
mixed = render_tree(mixed_root, 320, 240)
mixed_cold_us = time.ticks_diff(time.ticks_us(), t0)
mixed_sha = digest(mixed)
after_c = font.stats()
after_io = font.io_stats()
print('PREBAKE_ONBOARD_MIXED_COLD us=%d sha256=%s bytes=%d c=%s io=%s runtime=%s pb=%s/%s native=%s free=%s' % (
      mixed_cold_us, mixed_sha, len(bytes(mixed.pixels)), after_c, after_io, (rt.hits, rt.misses, rt.missing, rt.io_errors),
      pb.hits, pb.misses, native_stats(), gc.mem_free()))
assert mixed_sha == MIXED_SHA and len(bytes(mixed.pixels)) == 153600
assert after_c[:7] == (11, 0, 0, 11, 11, 0, 11), after_c
assert (rt.hits, rt.misses, rt.missing, rt.io_errors) == (0, 11, 0, 0)
assert pb.hits - before_pb[0] >= 5 and pb.misses == before_pb[1], 'regular16 line stays on Flash; larger sizes use TTF'
assert after_io[0] > 0 and after_io[1] > 0
assert native_stats()[0] == before_native[0] + 1 and native_stats()[1] == before_native[1]

t0 = time.ticks_us()
mixed_warm = render_tree(mixed_root, 320, 240)
mixed_warm_us = time.ticks_diff(time.ticks_us(), t0)
print('PREBAKE_ONBOARD_MIXED_WARM_US', str(mixed_warm_us))
assert digest(mixed_warm) == MIXED_SHA
assert font.stats() == after_c and font.io_stats() == after_io
assert rt.misses == 11 and rt.hits > 0 and rt.io_errors == 0
assert pb.misses == before_pb[1] and pb.hits > before_pb[0]
print('PREBAKE_ONBOARD_MIXED_AFTER runtime=%s pb=%s/%s native=%s free=%s' % (
      (rt.hits, rt.misses, rt.missing, rt.io_errors), pb.hits, pb.misses, native_stats(), gc.mem_free()))
nodes = layout_tree(mixed_root, 300, 160)
positions = [(n.x, n.y, n.width, n.height) for n in nodes.children]
print('PREBAKE_ONBOARD_LAYOUT', positions, 'measure24', measure_text('永', 'regular24'), 'measure16', measure_text('永', 'regular16'))
assert positions == [(8, 8, 80, 23), (8, 33, 96, 33), (8, 68, 221, 42)]
assert measure_text('永', 'regular16') == 16
assert font.stats() == after_c and font.io_stats() == after_io

# With the TTF path unavailable, common Han at 16px still renders from onboard Flash; truly uncovered text fails clearly.
missing_runtime = fonts.install_ttf_fonts('/sd/no-such-firefly-font-dir')
print('PREBAKE_ONBOARD_NO_SD', missing_runtime.diagnostics, 'available', missing_runtime.available)
assert not missing_runtime.available and len(missing_runtime.diagnostics) == 1
assert 'TTF_FONT_UNAVAILABLE' in missing_runtime.diagnostics[0]
flash_only = render_tree(pure_root, 320, 240)
assert digest(flash_only) == PURE_SHA
assert measure_text('中', 'regular24') > 0
try:
    render_tree(Box(width=80, height=30, children=[Text('渲', font='regular16', color=theme.ON_SURFACE)]), 80, 30)
    raise AssertionError('regular16 level-2 Han unexpectedly rendered without TTF')
except ValueError as exc:
    assert 'baked subset only' in str(exc), str(exc)
print('PREBAKE_ONBOARD_FALLBACK_PASS flash_common_han_ok_uncovered_errors_clearly')
fonts.uninstall_prebaked_fonts()
restored = fonts.install_prebaked_fonts()
gc.collect()
print('PREBAKE_ONBOARD_DONE', 'glyphs', restored.glyph_count, 'px', restored.px, 'bytes', restored.size, 'free', gc.mem_free())
