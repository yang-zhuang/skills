#!/usr/bin/env bash
# CLI 用法备忘（future-me 只看这个文件就能跑起来）

# 1) 启动代理（转发模式：对话照常，请求落盘）
#    UPSTREAM = WorkBuddy 里原来填的真实端点（以 /v1 结尾）
python scripts/proxy_capture.py \
  --upstream https://u701950-ufib-527bd01f.westd.seetacloud.com/v1 \
  --model qwen3.8-flash-next-iq3_s \
  --api-key *** \
  --port 8787 --out captures/

# 2) 无真实上游（纯捕获，WorkBuddy 里对话会得到一句固定假话）
python scripts/proxy_capture.py --no-forward --out captures/

# 3) WorkBuddy 自定义模型里填：
#      接口地址 http://127.0.0.1:8787/v1
#      API Key  empty（任意）
#      模型名称 与 --model 一致（或不带 --model 原样透传）

# 4) WorkBuddy 发一条消息后分析（取 captures/ 最新一条）
python scripts/inspect_harness.py captures/ --out harness_report

# 5) 一轮场景菜单跑完，收进按日期的版本快照库（自动 diff 上一日期）
python scripts/harvest_assets.py captures/ --out assets
# 指定日期 / 指定多个文件：
# python scripts/harvest_assets.py captures/ --date 2026-12-20 --out assets
# python scripts/harvest_assets.py captures/req-0001.json captures/req-0003.json --out assets

# 6) 改完代理代码先自测
python scripts/_selftest.py http://127.0.0.1:8787

# 7) 真实操作前全流程彩排（合成数据，起真代理+两天快照+自动diff，看 demo_assets/）
python scripts/demo_round.py
