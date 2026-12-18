# B 站接口坑清单（实测，按接口分）

每一条都是对照两个以上视频/接口实测出来的，不是文档推测。排查"接口返回和预期不符"
时先查这张表，八成是已知的坑。

## 搜索 `/x/web-interface/wbi/search/type`

- **必须先有 buvid3/buvid4**（工具自动从 `/x/frontend/finger/spi` 取），否则直接 HTTP 412。
- **WBI 签名的 key 来自 `/x/web-interface/nav`，未登录时该接口返回 code=-101 但
  `data.wbi_img` 照样有值**。公共请求层若统一校验 code!=0 就永远拿不到 key，
  搜索会一直报 -101。必须用不校验 code 的 `get_raw`。
- 被风控时 `code=0` 但 `data` 只有 `v_voucher`（见 risk-control.md）。
- **英文单词召回差**：搜 "harness" 会混进机械线束/马具；要中英混合（`harness 智能体`）。

## 视频详情 `/x/web-interface/view`

- 充电/付费标记在**顶层三个字段**，合集列表完全没有这些字段（见合集节）：

  | 字段 | 充电专属实测 |
  |---|---|
  | `is_upower_exclusive` | true |
  | `is_upower_play` | false（未解锁） |
  | `is_upower_preview` | true（只能预览） |

- **`rights.ugc_pay` 是无效字段**：对付费视频也返回 0，跟普通视频一样，不能用。
  正确判据是 `is_upower_exclusive && !is_upower_play`（充了电解锁后 is_upower_play
  变 true，不会被误拦）。
- `desc` 是**完整简介**，保留 `\n` 换行不截断。

## 合集与投稿：权限完全不同

| 接口 | 用途 | 免登录 | 单页上限 |
|---|---|---|---|
| `polymer/web-space/seasons_archives_list` | 合集内全部视频 | ✅ | 30 |
| `space/wbi/arc/search` | 投稿列表 | ❌ -403 | 50 |

- **`seasons_series_list` 每个合集只内嵌 6 个 archives**，但 `meta.total` 是全量
  （实测 20/16/32 但内嵌只有 6）。拿全量必须单独翻页调 `seasons_archives_list`，
  否则少拿 2/3。
- 合集列表（`seasons_archives_list`）对充电专属和免费视频的 `ugc_pay` 都是 0，
  `meta` 里也没有任何 pay 字段——**列表层面判断不了付费**，只能逐个调 view。

## 播放地址 `/x/player/wbi/playurl`

- **不能加 `platform=html5`**：那个平台返回 durl 单文件且砍清晰度；默认平台才给
  dash 多码率。
- **`accept_description` 会骗人**：未登录时它列 5 档 `[112,80,64,32,16]`
  （1080P+ ~ 360P），但 `dash.video` 实际只有 `id=32`(852x480) 和 `id=16`(640x360)
  两条流。**选流只认 dash.video 里真实存在的 id**，不能照 accept_description 建选项。
- 同画质多编码：7=AVC / 12=HEVC / 13=AV1。默认取 AVC——Windows 自带播放器
  不装解码器就能放，HEVC 不行。

## 付费视频的静默残片（最恶劣的坑）

充电专属视频 `playurl` 返回 **`code=0`**，但 `dash` 为空、只给一个 `durl` 单文件，
实际是 20 秒试看片段（原片 273 秒）。不校验的话会静默存下残片，全程无报错。

工具的两层防御：
1. 前置：`is_upower_exclusive && !is_upower_play` 直接拦，不浪费流量
2. 兜底：落盘后用 `tools/ffmpeg.exe -i` 解析 `Duration`，与接口 duration 比对
   （阈值 `max(expected*0.9, expected-15)`），不符即删文件报错

## 下载 CDN

- **必须带 `Referer: https://www.bilibili.com/`**，否则 CDN 直接 403。
- 分片 Range 并发打的是 CDN 不是 API 网关，浏览器播放器也这么干，**不算风控风险**。
  会被记账的只有 API 请求（playurl / arc/search / search/type）。

## 通用请求规则

- 所有 API 请求必须带浏览器 UA + `Referer: https://www.bilibili.com/`。
- Cookie 与指纹必须同源：SESSDATA 和 buvid3/buvid4 若来自不同 profile，
  比完全不带 cookie 更容易触发风控。所以登录态导出是整套导出
  （SESSDATA + bili_jct + DedeUserID + buvid3 + buvid4，存 `data/cookie.json`）。
