"""手机远程的运行和停止：用 OK 真的启动控制器，任务和游戏窗口是替身。停下以后不能等游戏打开又自己跑起来。"""
import importlib.util
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch

HAS_OK = importlib.util.find_spec('ok') is not None


class Job:
    """只有启动控制器和手机远程用到的那几样。"""
    first_run_alert, visible, enable_after_start, paused, running, start_time = None, True, False, False, False, 0

    def __init__(self, name, executor):
        self.name, self.executor, self._enabled, self.config, self.info = name, executor, False, {}, {}

    enabled = property(lambda self: self._enabled)

    def info_clear(self):
        self.info.clear()

    def disable(self):
        self._enabled = False
        self.executor.onetime_task_queue = [one for one in self.executor.onetime_task_queue if one is not self]

    def pause(self):
        self.paused = True

    def unpause(self):
        self.paused = False


class HotelTask(Job):
    pass


class LauncherTask(Job):
    enable_after_start, visible = True, False


class Executor:
    current_task = exclusive_owner = None

    def __init__(self):
        self.onetime_task_queue, self.put, self.reached, self.gate, self.paused = [], 0, threading.Event(), None, True
        self.hotel, self.launcher = HotelTask('希尔伯特旅馆（实验）', self), LauncherTask('启动白银之城', self)
        self.onetime_tasks = [self.launcher, self.hotel]

    def get_all_tasks(self):
        return self.onetime_tasks

    def enqueue_onetime_task(self, task):
        self.pass_gate('enqueue')
        self.put += 1
        self.onetime_task_queue.append(task)

    def pass_gate(self, name):
        """测试让它停在这一步，看这时点停止会怎样。"""
        if self.gate == name:
            self.reached.set()
            time.sleep(.3)

    def start(self):
        self.paused = False


@unittest.skipUnless(HAS_OK, '需要 OK')
class RunAndStopTests(unittest.TestCase):
    def setUp(self):
        from ok.core.start_controller import StartController
        from ok.util.handler import ExitEvent
        from src.phone.runs import Runs
        from src.phone.service import PhoneService
        from src.start_queue import install_full_start
        self.executor, over = Executor(), ExitEvent()
        self.addCleanup(over.set)
        self.hotel, self.launcher = self.executor.hotel, self.executor.launcher
        self.controller = StartController({'windows': {'start_exe': False}}, over)
        for step in ('resize_to_requested_size', 'check_auto_hdr', '_start_gpu_driver_post_processing_check'):
            setattr(self.controller, step, lambda: None)
        install_full_start(self.controller)  # ok-sp 平时也这样接
        for name, value in (('executor', self.executor), ('app', NS(start_controller=self.controller, tr=str)),
                            ('device_manager', NS(do_refresh=lambda _all: self.executor.pass_gate('refresh')))):
            self.enterContext(patch(f'ok.og.{name}', value, create=True))
        self.service = PhoneService.__new__(PhoneService)
        vars(self.service).update(runs=Runs.__new__(Runs), feed=NS(wake=lambda: None), _acting=threading.Lock())
        self.enterContext(patch.object(PhoneService, '_locked', staticmethod(lambda: self.locked)))
        self.locked = False

    def run_hotel(self):
        self.service.act({'cmd': 'run', 'id': 'HotelTask'})

    def settled(self):
        """启动控制器把手上的事都做完。"""
        end = time.monotonic() + 5
        while (self.controller.starting or self.controller.is_task_pending(self.hotel)) and time.monotonic() < end:
            time.sleep(.01)
        done = threading.Event()
        self.controller.handler.post(done.set)
        self.assertTrue(done.wait(5))

    def test_a_task_goes_behind_the_opening_of_the_game_and_only_once(self):
        self.run_hotel()
        self.assertTrue(self.service.runs.launching())
        self.run_hotel()
        self.settled()
        self.run_hotel()
        self.settled()
        self.assertEqual(self.executor.onetime_task_queue, [self.launcher, self.hotel])

    def test_stopping_while_the_game_opens_drops_what_waits(self):
        self.run_hotel()
        self.settled()
        self.launcher.running = True
        self.service.act({'cmd': 'stop'})
        self.assertEqual((self.executor.onetime_task_queue, self.hotel.enabled, self.launcher.enabled), ([], False, False))
        self.assertTrue(self.controller._cancel_requested.is_set())  # 等游戏窗口的那一步也听得到
        self.assertFalse(self.service.runs.launching())

    def test_stopping_in_the_middle_of_a_start_leaves_nothing_behind(self):
        for gate in ('refresh', 'enqueue'):  # 还没入队，和正在入队的那一刻
            with self.subTest(gate):
                self.executor.gate = gate
                self.executor.reached.clear()
                self.run_hotel()
                self.assertTrue(self.executor.reached.wait(5))
                self.service.act({'cmd': 'stop'})
                self.settled()
                self.assertEqual((self.executor.onetime_task_queue, self.hotel.enabled, self.launcher.enabled), ([], False, False))

    def test_what_waits_goes_before_what_runs(self):
        self.run_hotel()
        self.settled()
        self.launcher.running, still = True, []  # 它排在列表最前面

        def disable(task):
            still.append((task, self.hotel.enabled))
            Job.disable(task)
        with patch.object(LauncherTask, 'disable', disable):
            self.service.act({'cmd': 'stop'})
        self.assertEqual(still, [(self.launcher, False)])  # 停下正在跑的那一刻，后面已经没有能接着跑的

    def test_a_start_after_a_stop_works_again(self):
        self.service.act({'cmd': 'stop'})
        self.run_hotel()
        self.settled()
        self.assertIn(self.hotel, self.executor.onetime_task_queue)

    def test_one_task_is_taken_out_and_the_rest_goes_on(self):
        self.run_hotel()
        self.settled()
        self.service.act({'cmd': 'cancel', 'id': 'HotelTask'})
        self.assertEqual(self.executor.onetime_task_queue, [self.launcher])

    def test_a_first_run_has_to_be_confirmed_on_the_pc(self):
        self.hotel.first_run_alert = '先看说明'
        with self.assertRaisesRegex(ValueError, '请先在电脑上确认一次'):
            self.run_hotel()
        self.settled()
        self.assertFalse(self.executor.onetime_task_queue)
        self.assertNotIn('_first_run_alert', self.hotel.config)  # 不替用户确认
        self.hotel.config['_first_run_alert'] = '先看说明'  # 电脑上点过「确认」以后
        self.run_hotel()
        self.settled()
        self.assertIn(self.hotel, self.executor.onetime_task_queue)

    def test_nothing_starts_on_a_locked_pc_but_it_can_be_stopped(self):
        self.locked = True
        with self.assertRaisesRegex(ValueError, '锁屏'):
            self.run_hotel()
        self.service.act({'cmd': 'stop'})
        self.assertFalse(self.executor.put)

    def test_pausing_and_going_on(self):
        for name in ('pause', 'resume'):
            with self.assertRaises(ValueError):
                self.service.act({'cmd': name})
        vars(self.hotel).update(_enabled=True, running=True)
        self.executor.current_task = self.hotel
        self.service.act({'cmd': 'pause'})
        self.assertTrue(self.hotel.paused)
        self.service.act({'cmd': 'resume'})
        self.assertFalse(self.hotel.paused)
        self.service.act({'cmd': 'pause'})
        self.run_hotel()  # 对暂停着的任务点开始，就是继续
        self.assertFalse(self.hotel.paused)
        self.assertFalse(self.executor.put)

    def test_only_known_things_are_done(self):
        for wrong in ({}, {'cmd': 'work'}, {'cmd': '__init__'}, {'cmd': ['run']}, {'cmd': 'run'}, {'cmd': 'run', 'id': 'LauncherTask'}, {'cmd': 'cancel', 'id': {}}):
            with self.assertRaises(ValueError, msg=wrong):
                self.service.act(wrong)
        self.assertFalse(self.executor.put)


class NoInputTests(unittest.TestCase):
    def test_nothing_here_touches_keyboard_or_mouse(self):
        for path in (Path(__file__).parents[1] / 'src/phone').glob('*.py'):
            code = path.read_text(encoding='utf-8')
            for word in ('pynput', 'pyautogui', 'key_runtime', 'estate_input', 'estate_live', 'interaction', 'send_key', '.click('):
                self.assertNotIn(word, code, path.name)


if __name__ == '__main__':
    unittest.main()
