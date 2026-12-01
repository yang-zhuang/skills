# -*- coding: utf-8 -*-
"""把「包年包月已到期」的实例转为按量计费（可选开机）。通用脚本，实例 ID 走参数。

正确路径（2026-12-01 用户手把手给出 + C45 真机探查验证）：
  实例列表 → 点目标行「开机」 → 弹「您的包年包月实例已经到期」对话框 →
  点对话框正文里 span.span-button「转按量计费」 → 同标签页跳到
  /console/instance/change-payg/<实例ID> 确认页（退款金额/按量单价/取消确定） →
  点「确定」完成转换 → 回列表验证付费方式变成「按量计费」。

关键踩坑（已固化）：
  1. 入口不是「更多」菜单，是开机弹窗正文里的 span.span-button；
     点父级 span 容器没反应，必须点内层 span.span-button。
  2. 确认页是同标签页 URL 跳转，不是新标签页。
  3. 页面有 15+ 隐藏 .el-dialog，必须用 :visible 过滤，否则命中隐藏元素卡死。

安全约束：
  - 目标 ID 必须显式传入；校验列表里只有一个匹配行。
  - 校验目标必须是「包年包月 已到期」，否则拒绝操作。
  - 确认页必须校验实例 ID == 目标 ID，不匹配立即停止（防开错机器）。
  - 弹窗只点白名单按钮，绝不点「克隆实例」「无卡模式开机」。
  - 默认 --dry-run 之外还需显式 --commit 才点「确定」；默认只转计费不开机，
    开机要额外显式 --boot（开机即开始按量计费）。

用法:
    python convert_to_payg.py <实例ID> --dry-run              # 走到确认页即停，不点确定
    python convert_to_payg.py <实例ID> --commit               # 点确定完成转按量（不开机）
    python convert_to_payg.py <实例ID> --commit --boot        # 转按量后开机，确认运行中
"""
import sys
import re
import argparse
import datetime as _dt

sys.stdout.reconfigure(encoding="utf-8")

from playwright.sync_api import sync_playwright

import config
from instance_log import record_event
from profile_util import ensure_profile_copy
from rent_bot import STEALTH_SCRIPT, REAL_UA, goto_instance_list, parse_instance_rows

LOG = "convert_to_payg.log"

CHANGE_PAYG_RE = re.compile(r"/console/instance/change-payg/([a-z0-9]+-[a-f0-9]+)")


def log(msg):
    line = f"[{_dt.datetime.now():%Y-%m-%d %H:%M:%S}] {msg}"
    print(line)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(line + "\n")
        f.flush()


def shot(page, name):
    try:
        page.screenshot(path=f"screenshots/{name}.png", full_page=True)
    except Exception as e:
        log(f"  截图失败 {name}: {e}")


def convert(target_id, commit, boot):
    with sync_playwright() as p:
        profile = ensure_profile_copy()
        ctx = p.chromium.launch_persistent_context(
            user_data_dir=profile, channel="chrome", headless=False, slow_mo=150,
            timeout=20000, viewport={"width": 1920, "height": 1080}, locale="zh-CN",
            user_agent=REAL_UA,
            args=["--window-size=1920,1080", "--disable-blink-features=AutomationControlled",
                  "--disable-infobars", "--no-sandbox"],
            ignore_default_args=["--enable-automation"],
        )
        ctx.add_init_script(STEALTH_SCRIPT)
        page = ctx.new_page()
        goto_instance_list(page)

        rows = parse_instance_rows(page)
        log("实例列表: " + ", ".join(f"{r['id']}={r['status']}" for r in rows))
        matches = [r for r in rows if r["id"] == target_id]
        if len(matches) != 1:
            log(f"!! 目标 {target_id} 匹配 {len(matches)} 行（应为1），停止")
            ctx.close()
            return False
        target = matches[0]
        if "包年包月" not in target["text"] or "已到期" not in target["text"]:
            log(f"!! 目标不是「包年包月已到期」（当前: {target['text'][:150]}），停止")
            ctx.close()
            return False
        log(f"启动校验通过: {target_id} 包年包月已到期 | {target['region']}")

        # 1) 点开机 → 触发到期弹窗
        row = target["row"]
        btn = row.locator("button:has-text('开机')").first
        if not (btn.count() > 0 and btn.is_visible()):
            log("!! 找不到开机按钮")
            ctx.close()
            return False
        btn.click(timeout=5000)
        page.wait_for_timeout(1200)

        box = page.locator(".el-message-box:visible, .el-dialog:visible").first
        if not (box.count() > 0 and box.is_visible()):
            log("!! 点开机后无到期弹窗")
            ctx.close()
            return False
        dlg_txt = box.inner_text(timeout=1500).strip().replace("\n", " ")
        log(f"到期弹窗: {dlg_txt}")
        if "包年包月实例已经到期" not in dlg_txt:
            log("!! 弹窗不是「已到期」内容，停止")
            ctx.close()
            return False
        shot(page, f"convert_{target_id}_1_到期弹窗")

        # 2) 点弹窗正文里的 span.span-button「转按量计费」（不是父级 span！）
        link = box.locator("span.span-button").filter(has_text="转按量计费").first
        if not (link.count() > 0 and link.is_visible()):
            log("!! 找不到 span.span-button「转按量计费」，停止")
            ctx.close()
            return False
        link.click(timeout=5000)
        log("已点弹窗内「转按量计费」文字链接")
        page.wait_for_timeout(2500)

        # 3) 确认页（同标签页 URL 跳转）
        m = CHANGE_PAYG_RE.search(page.url)
        if not m:
            log(f"!! 未跳到 change-payg 确认页，当前 URL={page.url}，停止")
            ctx.close()
            return False
        page_id = m.group(1)
        log(f"确认页 URL={page.url}")
        if page_id != target_id:
            log(f"!! 确认页实例ID={page_id} 与目标={target_id} 不符，拒绝继续（防开错机器）")
            ctx.close()
            return False

        body = page.locator("body").inner_text(timeout=2000)
        # 打印关键金额/单价信息留证
        for line in body.split("\n"):
            s = line.strip()
            if any(k in s for k in ["当前计费方式", "退款金额", "退回余额", "按量计费价格",
                                    "配置费用", "实例ID", "GPU：", "数据盘："]):
                log(f"  确认页: {s[:200]}")
        log("确认页已校验实例ID一致")
        shot(page, f"convert_{target_id}_2_确认页")

        if not commit:
            log("DRY-RUN：走到确认页即停，未点「确定」，未做任何计费变更")
            ctx.close()
            return True

        # 4) 点确认页「确定」（visible 过滤，页面有大量隐藏按钮）
        ok_btn = page.locator("button:has-text('确定'):visible").first
        if not (ok_btn.count() > 0 and ok_btn.is_visible()):
            log("!! 确认页找不到可见「确定」按钮，停止")
            ctx.close()
            return False
        log(f"点击确认页「确定」，提交转按量计费（实例 {target_id}）")
        ok_btn.click(timeout=5000)
        page.wait_for_timeout(3000)

        # 5) 回列表验证计费方式
        goto_instance_list(page)
        cur = next((r for r in parse_instance_rows(page) if r["id"] == target_id), None)
        if not cur:
            log("!! 刷新后目标不在列表，需人工确认")
            ctx.close()
            return False
        log(f"转换后列表: {cur['text'][:200]}")
        if "按量计费" not in cur["text"] or "包年包月" in cur["text"]:
            log("!! 计费方式未变成按量，需人工确认")
            record_event("convert_to_payg_unconfirmed", {"id": target_id})
            ctx.close()
            return False
        log(f"✓ {target_id} 已转成按量计费")
        record_event("convert_to_payg", {"id": target_id, "region": target["region"], "by": "bot"})
        shot(page, f"convert_{target_id}_3_转按量完成")

        # 6) 可选开机（开机=开始按量计费，需显式 --boot）
        if boot:
            log("--boot 已指定：开机并确认运行中")
            b = cur["row"].locator("button:has-text('开机')").first
            if b.count() > 0 and b.is_visible():
                b.click(timeout=5000)
                page.wait_for_timeout(1500)
                # 开机弹窗：计费确认点确定；GPU不足只点我知道了
                dlg = page.locator(".el-message-box:visible, .el-dialog:visible").first
                if dlg.count() > 0 and dlg.is_visible():
                    t = dlg.inner_text(timeout=1500).replace("\n", " ")
                    log(f"  开机弹窗: {t[:150]}")
                    no_gpu = "GPU不足" in t or "空闲GPU" in t
                    labels = ("我知道了", "我已知晓了") if no_gpu else ("确定", "确认", "立即开机")
                    for lb in labels:
                        bb = dlg.locator(f"button:has-text('{lb}')").first
                        if bb.count() > 0 and bb.is_visible():
                            bb.click(timeout=3000)
                            log(f"  已点「{lb}」")
                            break
                    if no_gpu:
                        log("  !! 主机GPU不足，开机失败")
                        ctx.close()
                        return False
            for i in range(15):
                page.wait_for_timeout(2000)
                goto_instance_list(page)
                c = next((r for r in parse_instance_rows(page) if r["id"] == target_id), None)
                if c and c["status"] == "运行中":
                    log(f"✓ {target_id} 已确认运行中")
                    record_event("power_on", {"id": target_id, "status": "运行中", "by": "bot"})
                    shot(page, f"convert_{target_id}_4_运行中")
                    ctx.close()
                    return True
                log(f"  开机确认第{i+1}次: {c['status'] if c else '不在列表'}")
            log("!! 未能确认运行中")
            ctx.close()
            return False

        ctx.close()
        return True


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="包年包月已到期实例 → 转按量计费（可选开机）")
    ap.add_argument("instance_id", help="目标实例 ID")
    ap.add_argument("--dry-run", action="store_true", help="走到确认页即停，不点确定（默认）")
    ap.add_argument("--commit", action="store_true", help="点确定，真正完成转按量")
    ap.add_argument("--boot", action="store_true", help="转按量后开机（开机即开始计费，谨慎）")
    args = ap.parse_args()
    if args.dry_run and args.commit:
        print("!! --dry-run 与 --commit 互斥")
        raise SystemExit(2)
    ok = convert(args.instance_id, commit=args.commit, boot=args.boot)
    log("脚本结束: " + ("成功" if ok else "失败"))
    raise SystemExit(0 if ok else 1)
