"""手机远程显示什么：任务怎么停下的、现在是不是在等人、画面有没有遮住 UID、网页文件齐不齐。全用替身。"""
import importlib.util
import re
import threading
import time
import unittest
from types import SimpleNamespace as NS
from unittest.mock import patch

from src.phone.runs import NOT_IN, Runs, ending
from src.phone.state import StateFeed

HAS_OK = importlib.util.find_spec('ok') is not None
HEADLINE = '希尔伯特旅馆 · 找门｜没看清：等不到画面｜建议：重新开始'


def job(name, cls='HotelTask', **more):
    return type(cls, (), {})(), {'name': name, 'start_time': 0, 'running': False, 'enabled': False, 'paused': False, 'info': {}, **more}


class EndingTests(unittest.TestCase):
    def test_the_own_words_of_the_task_come_first(self):
        self.assertEqual(ending(NS(info={'结果': HEADLINE}), 'Timeout'), HEADLINE)
        self.assertEqual(ending(NS(info={'结论': '一键日常 · 邮件｜失败：x', '结果': '抓到 3 个'})), '一键日常 · 邮件｜失败：x')

    def test_without_them_the_way_it_ended_is_said(self):
        self.assertEqual(ending(NS(info={'结果': '抓到 3 个'})), '抓到 3 个')
        self.assertEqual(ending(NS(info={'结果': '抓到 3 个'}), '等不到画面'), '等不到画面')
        self.assertEqual(ending(NS(info={'结果': '抓到 3 个'}), None), '停下了。抓到 3 个')
        self.assertEqual(ending(NS(info=None)), '做完了。')


@unittest.skipUnless(HAS_OK, '需要 OK')
class RunsTests(unittest.TestCase):
    def setUp(self):
        self.tasks = []
        for name, cls in (('希尔伯特旅馆', 'HotelTask'), ('启动白银之城', 'LauncherTask')):
            task, values = job(name, cls)
            vars(task).update(values)
            self.tasks.append(task)
        self.hotel, self.launcher = self.tasks
        self.executor = NS(onetime_tasks=self.tasks, current_task=None)
        self.enterContext(patch('ok.og.executor', self.executor, create=True))
        self.runs = Runs()

    def start(self, task, at):
        vars(task).update(start_time=at, running=True, enabled=True, info={})
        self.executor.current_task = task
        self.runs.tick()

    def stop(self, task):
        vars(task).update(running=False, enabled=False)
        self.executor.current_task = None

    def test_a_run_is_followed_to_its_end(self):
        self.runs.tick()
        self.assertIsNone(self.runs.last())
        self.start(self.hotel, 10)
        self.assertIs(self.runs.running(), self.hotel)
        self.assertIsNone(self.runs.last())
        self.stop(self.hotel)
        self.runs.told('等不到画面', '希尔伯特旅馆', True)
        self.runs.tick()
        self.assertEqual((self.runs.running(), self.runs.last()[0], self.runs.last()[2]), (None, self.hotel, '等不到画面'))
        self.start(self.hotel, 20)  # 上一次的出错原因不会算到这一次头上
        self.stop(self.hotel)
        self.runs.tick()
        self.assertEqual(self.runs.last()[2], '做完了。')

    def test_what_ended_before_it_was_switched_on_does_not_count(self):
        self.hotel.start_time = 5
        self.runs.tick()
        self.assertIsNone(self.runs.last())

    def test_a_task_that_only_just_starts_has_not_ended(self):
        self.runs.tick()
        vars(self.hotel).update(start_time=10, enabled=True)
        self.runs.tick()
        self.assertIsNone(self.runs.last())

    def test_entering_the_game_only_counts_when_it_fails(self):
        self.runs.tick()
        self.start(self.launcher, 10)
        self.stop(self.launcher)
        self.runs.tick()
        self.assertIsNone(self.runs.last())
        self.runs.told('Stopped', '启动白银之城')
        self.assertEqual((self.runs.last()[0], self.runs.last()[2]), (None, NOT_IN))


@unittest.skipUnless(HAS_OK, '需要 OK')
class NeedTests(unittest.TestCase):
    def setUp(self):
        from src.phone.service import PhoneService
        self.service = PhoneService.__new__(PhoneService)
        self.running = object()
        self.service.runs = NS(running=lambda: self.running)
        vars(self.service).update(launching=False, launch=None, launched_at=0, locked=False)

    def test_what_the_task_asks_for_is_passed_on(self):
        from src import log_overlay
        with patch.object(log_overlay, 'alerting', lambda: ((log_overlay.WARN, '请手动走进下一扇门'), (log_overlay.INFO, '进门后松手'))):
            self.assertEqual(self.service._need(), {'title': '请手动走进下一扇门', 'text': '进门后松手'})
            self.running = None
            self.assertIsNone(self.service._need())
        self.running = object()
        with patch.object(log_overlay, 'alerting', lambda: ((log_overlay.GOOD, '已进门'),)):
            self.assertIsNone(self.service._need())

    def test_a_locked_pc_only_matters_during_a_run(self):
        self.service.locked = True
        self.assertIn('锁屏', self.service._need()['title'])
        self.running = None
        self.assertIsNone(self.service._need())

    def test_a_slow_start_is_told_with_the_words_of_the_launcher(self):
        self.running = None
        vars(self.service).update(launching=True, launched_at=time.monotonic(), launch='等待登录')
        self.assertIsNone(self.service._need())
        self.service.launched_at -= 60
        self.assertEqual(self.service._need()['text'], '等待登录')


@unittest.skipUnless(HAS_OK, '需要 OK')
class SwitchTests(unittest.TestCase):
    def test_switching_on_while_it_still_closes_is_not_lost(self):
        from src.phone import service
        opened, closing = [], threading.Event()

        class Server:
            def __init__(self, *_more):
                opened.append(self)

            def close(self):
                closing.set()
                time.sleep(.2)

        def wait(what):
            end = time.monotonic() + 5
            while not what() and time.monotonic() < end:
                time.sleep(.01)
            self.assertTrue(what())

        self.enterContext(patch.object(service, 'PhoneServer', Server))
        self.enterContext(patch.object(service.PhoneService, '_tick', lambda _self: None))
        phone = service.PhoneService(threading.Event(), {service.ON: False}, lambda: [])
        phone.apply()
        self.assertIsNone(phone._thread)
        phone.set_on(True)
        wait(lambda: len(opened) == 1)
        phone.set_on(False)
        self.assertTrue(closing.wait(5))
        phone.set_on(True)
        wait(lambda: len(opened) == 2)
        phone.set_on(False)
        wait(lambda: phone._thread is None)
        self.assertIsNone(phone.server)


class FeedTests(unittest.TestCase):
    def test_waiting_ends_with_the_next_change(self):
        state = {'n': 1}
        feed = StateFeed(lambda: dict(state), again=.05)
        rev, first = feed.wait('', 1, bool)
        self.assertEqual(first, {'n': 1})
        self.assertIsNone(feed.wait(rev, .15, bool)[1])
        threading.Timer(.1, lambda: (state.update(n=2), feed.wake())).start()
        began = time.monotonic()
        after, second = feed.wait(rev, 5, bool)
        self.assertEqual((second, after != rev), ({'n': 2}, True))
        self.assertIsNone(feed.wait(after, 5, lambda: True)[1])  # 设备被移除、服务要关
        self.assertLess(time.monotonic() - began, 1)


@unittest.skipUnless(all(importlib.util.find_spec(name) for name in ('ok', 'cv2', 'numpy')), '需要 OK 和 OpenCV')
class PictureTests(unittest.TestCase):
    def setUp(self):
        import numpy as np
        self.frame = np.zeros((1080, 1920, 3), np.uint8)
        self.frame[1050:1076, 40:235] = 255  # 左下角的 UID

    def test_the_account_number_is_never_on_a_picture(self):
        import cv2
        import numpy as np
        from src.config import build_config
        from src.phone import picture
        self.enterContext(patch('ok.og.config', build_config('SilverPalaceClient-Win64-Shipping.exe', 'UnrealWindow'), create=True))
        seen = cv2.imdecode(np.frombuffer(picture.jpeg(self.frame), np.uint8), cv2.IMREAD_COLOR)
        self.assertLess(int(seen[-40:, :220].max()), 60)
        self.assertTrue(self.frame[1060, 100].all())  # 不改原来那张，任务还在用

    def test_without_the_cover_there_is_no_picture(self):
        from src.phone import picture

        def broken(_width, _height):
            raise RuntimeError
        for area in (None, broken, lambda _width, _height: []):
            with patch('ok.og.config', {'blur_area': area}, create=True), self.assertRaises(picture.NoPicture):
                picture.jpeg(self.frame)


class PageTests(unittest.TestCase):
    def test_every_part_of_the_page_is_there_and_none_comes_from_outside(self):
        from src.phone import files
        served = files.load(files.FOLDER)
        self.assertIn('/', served)
        for path in files.FOLDER.rglob('*.js'):
            for name in re.findall(r"""(?:from|import) '([^']+)'""", path.read_text(encoding='utf-8')):
                found = (path.parent / name).resolve()
                self.assertTrue(name.startswith('.') and found.is_file(), (path.name, name))
        for path, (_, content, _) in served.items():
            outside = re.findall(r'https?://(?!www\.w3\.org/)\S+', content.decode())
            self.assertFalse(outside, path)
        page = served['/index.html'][1].decode()
        for name in re.findall(r'(?:src|href)="([^"]+)"', page):
            self.assertIn('/' + name, served)


if __name__ == '__main__':
    unittest.main()
