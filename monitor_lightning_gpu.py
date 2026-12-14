#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Lightning AI GPU 算力实时监控与极速降配看门狗。"""

import os
import sys
import time
from datetime import datetime
from lightning_sdk import Studio, Machine, Status
import lightning_media_service

def log(msg):
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    print(f"[{now}] {msg}", flush=True)

def monitor_loop():
    log("👀 [GPU 算力看门狗] 启动实时监控与成本安全守护...")
    studio = lightning_media_service.get_studio()
    if not studio:
        log("❌ 无法获取 Studio 实例")
        return

    last_machine = None
    last_status = None
    gpu_active_start = None

    while True:
        try:
            status = studio.status
            machine = studio.machine

            if machine != last_machine or status != last_status:
                log(f"⚡ Studio 状态变迁 -> 运行状态: {status}, 算力机型: {machine}")
                last_machine = machine
                last_status = status

                if machine != Machine.CPU and status == Status.Running:
                    gpu_active_start = time.time()
                    log(f"🔥 GPU 已挂载并开始计费 (当前机型: {machine.name if hasattr(machine, 'name') else machine})")
                elif machine == Machine.CPU or status == Status.Stopped:
                    if gpu_active_start:
                        duration = time.time() - gpu_active_start
                        log(f"✅ GPU 任务已结束并成功降配回免费 CPU / 停机！本次 GPU 工作时长: {duration:.1f} 秒 ({duration/60:.2f} 分钟)")
                        gpu_active_start = None

            # 超时安全兜底：如果 GPU 连续运行超过 25 分钟（防止意外死锁卡住），强制切回 CPU
            if gpu_active_start and (time.time() - gpu_active_start > 1500):
                log("⚠️ [安全熔断] GPU 运行超过 25 分钟，触发防烧卡紧急降配...")
                lightning_media_service.ensure_cpu_mode()
                gpu_active_start = None

        except Exception as e:
            log(f"⚠️ 状态查询重试中: {e}")

        time.sleep(5)

if __name__ == "__main__":
    monitor_loop()
