"""正在跑的任务，和最近一次是怎么停下的。只留在内存里，说明用 ok-sp 自己写的那一句，不另作判断。"""
import time

LAUNCHER = 'LauncherTask'
NOT_IN = '没有进入游戏，任务没有开始。'


class Runs:
    def __init__(self):
        self._seen, self._ends, self._last = None, {}, None

    @staticmethod
    def _tasks():
        from ok import og
        return list(getattr(og.executor, 'onetime_tasks', None) or ())

    def running(self):
        from ok import og
        task = getattr(og.executor, 'current_task', None)
        return task if task is not None and task.running and task in self._tasks() else None

    def told(self, message, title=None, error=False, *_more):
        """OK 在任务出错或被停下时发的通知。登录没有成功时，OK 会把排着的任务都取消。"""
        if not error and message != 'Stopped':
            return
        task = next((one for one in self._tasks() if one.name == title), None)
        if task is None:
            return
        if type(task).__name__ == LAUNCHER:
            self.failed(str(message) if error else NOT_IN)
        else:
            self._ends[task] = task.start_time, str(message or '任务出错，停了下来。') if error else None

    def failed(self, reason):
        """游戏没有打开，任务根本没跑起来。"""
        from src.daily_flow.failure import redact
        self._last = None, 0, time.time(), redact(reason, 200)

    def tick(self):
        """约半秒一次。打开「手机远程」以前跑完的不算。"""
        tasks = self._tasks()
        if self._seen is None:
            self._seen = {task: task.start_time for task in tasks if not task.running}
        for task in sorted(tasks, key=lambda one: one.start_time or 0):
            # 刚开始的那一瞬间，开始时间已经写了，running 还没有。这时它仍是启用的。
            if task.start_time and not task.running and not task.enabled and self._seen.get(task) != task.start_time:
                self._seen[task] = task.start_time
                if type(task).__name__ != LAUNCHER:
                    self._last = task, task.start_time, time.time(), None

    def last(self):
        """(任务或 None, 停下的时刻, 说明)；还没有时为 None。"""
        if self._last is None:
            return None
        task, started, at, reason = self._last
        if task is None:
            return None, at, reason
        when, error = self._ends.get(task, (0, ''))
        return task, at, ending(task, '' if when != started else error)


def ending(task, error=''):
    """电脑上「结论」那一行。没写出来就出错停下的，用错误本身。error 为 None 表示被停下。"""
    from src.daily_flow.failure import redact
    from src.daily_flow.report import HEADLINE
    info = dict(getattr(task, 'info', None) or {})
    said = str(info.get(HEADLINE) or info.get('结果') or '')
    if '｜' in said:
        return said
    if error:
        return redact(error, 200)
    return '停下了。' + said if error is None else said or '做完了。'
