# -*- coding: utf-8 -*-
"""
example_pool.py — 多实例并发 + 单入口 演示

证明两件事：
  1) 两个 session 各自独立：互不覆盖输入框内容、互不导航
  2) 并发执行：两个 session 同时跑，耗时接近单个 (而不是相加)

运行：python example_pool.py
"""
import time
import threading

from camoufox_client import CamoufoxRemote


def task(name, keyword, barrier):
    api = CamoufoxRemote()
    print(f"[{name}] open:", api.open("https://www.baidu.com")["worker"])
    barrier.wait()                       # 两个 session 都就绪后同时往下走
    t0 = time.time()
    api.fill("#kw", keyword)
    val = api.eval("document.querySelector('#kw').value")
    print(f"[{name}] session={api.session} worker={api.session and ''} 输入值={val} 用时={time.time()-t0:.2f}s")
    print(f"[{name}] 截图:", api.screenshot(path=f"pool_{name}.png"))
    api.close()
    return val


def main():
    api = CamoufoxRemote()
    print("池状态:", api.health())

    barrier = threading.Barrier(2)
    results = {}

    def run(name, kw):
        results[name] = task(name, kw, barrier)

    t0 = time.time()
    threads = [threading.Thread(target=run, args=("A", "session-A-111")),
               threading.Thread(target=run, args=("B", "session-B-222"))]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    print(f"并发总耗时={time.time()-t0:.2f}s")
    print("隔离结果:", results, "(A/B 值不同即证明互不干扰)")


if __name__ == "__main__":
    main()