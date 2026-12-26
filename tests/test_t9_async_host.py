#!/usr/bin/env python3
"""Host tests for the threaded T9 lookup used by the MicroPython UI."""
import sys
import threading
import time
from pathlib import Path
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

from firefly.input_method import t9_input
from firefly.input_method.session import InputMethodSession
from firefly.input_method.t9_input import PinyinComposer
from firefly.input_method.t9_service import T9Service


def wait_for(predicate, timeout=2.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.001)
    return bool(predicate())


class GatedRanked:
    ranked = True

    def __init__(self):
        self.calls = []
        self.first_entered = threading.Event()
        self.release_first = threading.Event()

    def search(self, letters, limit=20, renderable=None, cancel=None):
        self.calls.append(letters)
        if letters == 'n':
            self.first_entered.set()
            if not self.release_first.wait(2.0):
                raise TimeoutError('test gate timed out')
            return (('嗯', 'n'),)
        if letters == 'ni':
            return (('你', 'ni'),)
        return ()


class CancellableRanked:
    ranked = True
    accepts_cancel = True

    def __init__(self):
        self.calls = []
        self.entered = threading.Event()
        self.cancelled = threading.Event()

    def search(self, letters, limit=20, renderable=None, cancel=None):
        self.calls.append(letters)
        if letters == 'n':
            self.entered.set()
            try:
                while True:
                    if cancel is None:
                        raise AssertionError('worker did not supply cancellation')
                    cancel()
                    time.sleep(0.0005)
            except Exception:
                self.cancelled.set()
                raise
        return (('你', 'ni'),)


class DefaultWorkerTests(unittest.TestCase):
    def test_default_provider_is_initialized_and_searched_only_on_worker(self):
        started = threading.Event()
        release = threading.Event()
        self.addCleanup(release.set)
        calls = []

        class SlowRanked:
            ranked = True

            def search(self, letters, limit=20, renderable=None, cancel=None):
                calls.append((letters, threading.get_ident()))
                started.set()
                if not release.wait(2.0):
                    raise TimeoutError('test gate timed out')
                return (('嗯', 'n'),)

        factory_calls = []
        instance = SlowRanked()

        def fake_default():
            factory_calls.append(threading.get_ident())
            return instance

        with mock.patch.object(t9_input, 'default_pinyin_search', fake_default):
            composer = PinyinComposer(background=True, renderable=lambda word: True)
            self.addCleanup(composer.close)
            main_ident = threading.get_ident()
            self.assertTrue(composer.append('n'))
            self.assertTrue(composer.pending)
            self.assertEqual(composer.entries, ())
            self.assertEqual(factory_calls, [])
            self.assertTrue(started.wait(2.0))
            self.assertIsNotNone(composer.worker_ident)
            self.assertNotEqual(composer.worker_ident, main_ident)
            self.assertEqual(factory_calls, [composer.worker_ident])
            self.assertEqual(calls, [('n', composer.worker_ident)])
            self.assertFalse(composer.poll())
            release.set()
            self.assertTrue(wait_for(composer.poll))
            self.assertEqual(composer.candidates, ('嗯',))
            self.assertEqual(composer.composition, 'n')
            self.assertIsNone(composer.error)
            self.assertFalse(composer.pending)

    def test_callable_provider_still_filters_exact_readings_on_worker(self):
        calls = []
        main_ident = threading.get_ident()

        def legacy(letters):
            calls.append((letters, threading.get_ident()))
            return (('你', 'ni'), ('嗯', 'n'))

        composer = PinyinComposer(search=legacy, renderable=lambda word: True,
                                  background=True)
        self.addCleanup(composer.close)
        composer.append('n')
        self.assertTrue(wait_for(composer.poll))
        self.assertEqual(composer.entries, (('嗯', 'n'),))
        self.assertEqual(calls, [('n', composer.worker_ident)])
        self.assertNotEqual(composer.worker_ident, main_ident)

    def test_start_failure_falls_back_to_synchronous_lookup(self):
        calls = []
        main_ident = threading.get_ident()

        class Ranked:
            ranked = True

            def search(self, letters, limit=20, renderable=None, cancel=None):
                calls.append((letters, threading.get_ident()))
                return (('你', 'ni'),)

        composer = PinyinComposer(search=Ranked(), renderable=lambda word: True,
                                  background=True)
        self.addCleanup(composer.close)
        with mock.patch.object(composer._thread_module, 'start_new_thread',
                               side_effect=RuntimeError('no task memory')):
            composer.append('n')
        self.assertEqual(str(composer.worker_error), 'no task memory')
        self.assertFalse(composer.pending)
        self.assertEqual(composer.candidates, ('你',))
        self.assertEqual(calls, [('n', main_ident)])

    def test_validation_and_non_background_mode_remain_synchronous(self):
        with self.assertRaises(TypeError):
            PinyinComposer(background='yes')
        self.assertFalse(PinyinComposer().background)
        composer = PinyinComposer(search=lambda letters: (('嗯', 'n'),),
                                  renderable=lambda word: True)
        self.assertFalse(composer.background)
        self.assertFalse(composer.poll())


class WorkerLifecycleTests(unittest.TestCase):
    def test_new_letters_cancel_inflight_scan_and_only_latest_result_is_published(self):
        ranked = CancellableRanked()
        composer = PinyinComposer(search=ranked, renderable=lambda word: True,
                                  background=True)
        self.addCleanup(composer.close)
        composer.append('n')
        self.assertTrue(ranked.entered.wait(2.0))
        self.assertTrue(composer.append('i'))
        self.assertTrue(ranked.cancelled.wait(2.0))
        self.assertEqual(composer.letters, 'ni')
        self.assertTrue(wait_for(composer.poll))
        self.assertEqual(composer.candidates, ('你',))
        self.assertIsNone(composer.error)
        self.assertEqual(ranked.calls, ['n', 'ni'])
        self.assertTrue(ranked.cancelled.is_set())
        self.assertFalse(composer.pending)

    def test_close_cancels_a_blocked_scan_and_late_poll_cannot_publish(self):
        ranked = CancellableRanked()
        composer = PinyinComposer(search=ranked, renderable=lambda word: True,
                                  background=True)
        composer.append('n')
        self.assertTrue(ranked.entered.wait(2.0))
        composer.close()
        self.assertTrue(ranked.cancelled.wait(2.0))
        self.assertFalse(composer.pending)
        self.assertEqual(composer.entries, ())
        time.sleep(0.03)
        self.assertFalse(composer.poll())
        self.assertEqual(ranked.calls, ['n'])

    def test_error_is_published_and_next_request_recovers(self):
        class FlakyRanked:
            ranked = True
            calls = 0

            def search(self, letters, limit=20, renderable=None, cancel=None):
                self.calls += 1
                if self.calls == 1:
                    raise LookupError('broken provider')
                return (('你', 'ni'),)

        provider = FlakyRanked()
        composer = PinyinComposer(search=provider, renderable=lambda word: True,
                                  background=True)
        self.addCleanup(composer.close)
        composer.append('n')
        self.assertTrue(wait_for(composer.poll))
        self.assertIsInstance(composer.error, LookupError)
        self.assertEqual(composer.entries, ())
        self.assertIsNone(composer.selected_index)
        self.assertFalse(composer.pending)
        composer.append('i')
        self.assertTrue(wait_for(composer.poll))
        self.assertEqual(composer.candidates, ('你',))
        self.assertIsNone(composer.error)
        self.assertEqual(provider.calls, 2)


class EditorSessionAsyncTests(unittest.TestCase):
    def test_pending_editor_stays_responsive_then_tick_publishes_and_ok_commits(self):
        ranked = GatedRanked()
        self.addCleanup(ranked.release_first.set)
        composer = PinyinComposer(search=ranked, renderable=lambda word: True,
                                  background=True)
        self.addCleanup(composer.close)
        text = '\n'.join('line%d' % i for i in range(8))
        cursor = text.index('line3') + 2
        commits = []
        dialogs = []
        changes = []
        session = InputMethodSession(
            text=text, cursor=cursor, service=T9Service(pinyin=composer),
            on_commit=commits.append,
            dialog_handler=lambda view, kind: dialogs.append(kind))
        self.addCleanup(session.dispose)
        session.subscribe(lambda view: changes.append(view.revision))
        now = 100

        def key(name):
            nonlocal now
            now += 10
            return session.handle_key(name, now)

        self.assertTrue(key('alpha'))
        self.assertTrue(key('digit7'))
        self.assertEqual(session.t9.indicators, ('chinese', 'alpha'))
        self.assertTrue(key('digit6'))
        self.assertTrue(key('digit6'))
        self.assertEqual(composer.letters, 'n')
        self.assertTrue(ranked.first_entered.wait(2.0))
        self.assertTrue(session.t9.pending)
        self.assertEqual((session.composition, session.candidates,
                          session.selected_index), ('n', (), None))

        def visible():
            return (session.text, session.cursor, session.scroll_top,
                    session.composition, session.candidates,
                    session.selected_index)

        baseline = visible()
        for name in ('ok', 'enter', 'exe', 'newline', 'right', 'left',
                     'up', 'down', 'page_up', 'page_down'):
            with self.subTest(key=name):
                self.assertTrue(key(name))
                self.assertEqual(visible(), baseline)
                self.assertEqual(commits, [])
                self.assertEqual(dialogs, [])
                self.assertTrue(session.t9.pending)

        # More letters may be entered while the older lookup is still busy.
        for unused in range(3):
            self.assertTrue(key('digit4'))
        self.assertEqual(composer.letters, 'ni')
        self.assertTrue(session.t9.pending)
        self.assertEqual((session.composition, session.candidates,
                          session.selected_index), ('ni', (), None))
        self.assertEqual(ranked.calls, ['n'])

        ranked.release_first.set()
        deadline = time.monotonic() + 2.0
        while composer.pending and time.monotonic() < deadline:
            session.tick(now)
            now += 1
            time.sleep(0.001)
        self.assertFalse(composer.pending)
        self.assertEqual((session.composition, session.candidates,
                          session.selected_index), ('ni', ('你',), 0))
        self.assertEqual(ranked.calls, ['n', 'ni'])
        self.assertIsNone(session.t9.pinyin.error)

        self.assertTrue(key('ok'))
        self.assertEqual(session.text, text[:cursor] + '你' + text[cursor:])
        self.assertEqual(session.cursor, cursor + 1)
        self.assertEqual((session.composition, session.candidates,
                          session.selected_index), ('', (), None))
        self.assertEqual(commits, [])
        self.assertEqual(dialogs, [])
        self.assertTrue(session.dirty)

    def test_dispose_closes_the_composer_and_releases_the_worker(self):
        ranked = CancellableRanked()
        composer = PinyinComposer(search=ranked, renderable=lambda word: True,
                                  background=True)
        session = InputMethodSession(service=T9Service(pinyin=composer))
        session.handle_key('alpha', 0)
        session.handle_key('digit7', 0)
        # append the letter through the same session that owns disposal
        session.handle_key('digit6', 10)
        session.handle_key('digit6', 20)
        self.assertTrue(ranked.entered.wait(2.0))
        session.dispose()
        self.assertTrue(ranked.cancelled.wait(2.0))
        self.assertFalse(composer.pending)
        self.assertFalse(composer.poll())



class PrewarmHandoffTests(unittest.TestCase):
    def test_host_runtime_does_not_start_a_background_prewarm(self):
        saved = (t9_input._PREWARMED_COMPOSER, t9_input._DEFAULT_SEARCH)
        try:
            t9_input._PREWARMED_COMPOSER = None
            t9_input._DEFAULT_SEARCH = None
            self.assertFalse(t9_input.start_default_pinyin_prewarm())
            self.assertIsNone(t9_input._PREWARMED_COMPOSER)
        finally:
            t9_input._PREWARMED_COMPOSER, t9_input._DEFAULT_SEARCH = saved

    def test_boot_prewarm_is_claimed_by_the_first_default_t9_service(self):
        saved = (t9_input._PREWARMED_COMPOSER, t9_input._DEFAULT_SEARCH,
                 t9_input._DEFAULT_LEXICON)
        entered = threading.Event()
        release = threading.Event()
        calls = []

        class Ranked:
            ranked = True

            def search(self, letters, limit=20, renderable=None, cancel=None):
                calls.append(('search', letters, threading.get_ident()))
                return (('你', 'ni'),) if letters == 'ni' else ()

        provider = Ranked()

        def fake_default(yield_callback=None):
            calls.append(('init', threading.get_ident()))
            entered.set()
            if not release.wait(2.0):
                raise TimeoutError('prewarm gate timed out')
            return provider

        composer = service = None
        try:
            t9_input._PREWARMED_COMPOSER = None
            t9_input._DEFAULT_SEARCH = None
            t9_input._DEFAULT_LEXICON = None
            with mock.patch.object(t9_input, '_is_micropython_runtime',
                                   return_value=True), \
                 mock.patch.object(t9_input._threads_module(), 'stack_size'), \
                 mock.patch.object(t9_input, 'default_pinyin_search',
                                   side_effect=fake_default):
                self.assertTrue(t9_input.start_default_pinyin_prewarm())
                composer = t9_input._PREWARMED_COMPOSER
                self.assertIsNotNone(composer)
                self.assertTrue(entered.wait(2.0))
                # A second boot request cannot spawn another loader.
                self.assertFalse(t9_input.start_default_pinyin_prewarm())
                self.assertIs(t9_input._PREWARMED_COMPOSER, composer)
                # The injected provider path never steals the warm worker.
                injected = T9Service(search=lambda letters: ())
                self.assertIsNot(t9_input._PREWARMED_COMPOSER, None)
                injected.dispose()
                service = T9Service()
                self.assertIs(service.pinyin, composer)
                self.assertIsNone(t9_input._PREWARMED_COMPOSER)
                self.assertTrue(service.append('n'))
                self.assertTrue(service.append('i'))
                self.assertTrue(service.pending)
                self.assertEqual(calls, [('init', composer.worker_ident)])
                release.set()
                self.assertTrue(wait_for(service.poll))
                self.assertEqual(service.candidates, ('你',))
                self.assertEqual(calls[-1], ('search', 'ni', composer.worker_ident))
                self.assertFalse(service.pending)
        finally:
            release.set()
            if service is not None:
                service.dispose()
            if composer is not None:
                composer.close()
            t9_input.stop_default_pinyin_prewarm()
            (t9_input._PREWARMED_COMPOSER, t9_input._DEFAULT_SEARCH,
             t9_input._DEFAULT_LEXICON) = saved

    def test_stop_discards_an_unclaimed_warm_composer(self):
        saved = (t9_input._PREWARMED_COMPOSER, t9_input._DEFAULT_SEARCH)
        spare = None
        try:
            t9_input._PREWARMED_COMPOSER = None
            t9_input._DEFAULT_SEARCH = None
            with mock.patch.object(t9_input, '_is_micropython_runtime',
                                   return_value=True), \
                 mock.patch.object(t9_input._threads_module(), 'stack_size'), \
                 mock.patch.object(t9_input, 'default_pinyin_search',
                                   return_value=object()):
                self.assertTrue(t9_input.start_default_pinyin_prewarm())
                spare = t9_input._PREWARMED_COMPOSER
                self.assertTrue(t9_input.stop_default_pinyin_prewarm())
                self.assertIsNone(t9_input._PREWARMED_COMPOSER)
                self.assertTrue(spare._closed)
                self.assertFalse(t9_input.stop_default_pinyin_prewarm())
        finally:
            if spare is not None:
                spare.close()
            t9_input._PREWARMED_COMPOSER, t9_input._DEFAULT_SEARCH = saved


class DevicePacerTests(unittest.TestCase):
    def test_worker_yields_without_an_extra_timer_delay_after_its_slice(self):
        clock = [100]
        sleeps = []

        class Clock:
            @staticmethod
            def ticks_ms():
                return clock[0]

            @staticmethod
            def ticks_diff(now, before):
                return now - before

            @staticmethod
            def sleep_ms(ms):
                sleeps.append(ms)
                clock[0] += ms

        with mock.patch.object(t9_input, 'time', Clock):
            pace = t9_input._worker_pacer()
            pace()
            clock[0] += 1
            pace()
            self.assertEqual(sleeps, [])
            clock[0] += 1
            pace()
            self.assertEqual(sleeps, [0])
            # The budget restarts on a slow wake, so it cannot sleep twice.
            clock[0] += 7
            pace()
            self.assertEqual(sleeps, [0, 0])
            pace()
            self.assertEqual(sleeps, [0, 0])


if __name__ == '__main__':
    unittest.main(verbosity=2)
