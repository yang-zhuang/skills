# 常用 arXiv 类别（cs.*）

脚本的 `--categories` 接受任意 arXiv 类别；下面是从原项目 `config/settings.py` 搬来的计算机科学常用清单。官方类别总表见 https://arxiv.org/category_taxonomy ，接口字段说明见 `arxiv-api.md`。

| 缩写 | 中文含义 |
|---|---|
| cs.AI | 人工智能（不含视觉、机器人、机器学习等子领域） |
| cs.AR | 硬件架构 |
| cs.CC | 计算复杂性 |
| cs.CE | 计算工程、金融与科学 |
| cs.CG | 计算几何 |
| cs.CL | 计算与语言（自然语言处理） |
| cs.CR | 密码学与安全 |
| cs.CV | 计算机视觉与模式识别 |
| cs.CY | 计算机与社会 |
| cs.DB | 数据库 |
| cs.DC | 分布式、并行与集群计算 |
| cs.DL | 数字图书馆 |
| cs.DM | 离散数学 |
| cs.DS | 数据结构与算法 |
| cs.ET | 新兴技术 |
| cs.FL | 形式语言与自动机理论 |
| cs.GL | 通用文献 |
| cs.GR | 图形学 |
| cs.GT | 计算机科学与博弈论 |
| cs.HC | 人机交互 |
| cs.IR | 信息检索 |
| cs.IT | 信息论 |
| cs.LG | 机器学习 |
| cs.LO | 计算机科学中的逻辑 |
| cs.MA | 多智能体系统 |
| cs.MM | 多媒体 |
| cs.MS | 数学软件 |
| cs.NA | 数值分析 |
| cs.NE | 神经与进化计算 |
| cs.NI | 网络与互联网架构 |
| cs.OH | 其他计算机科学 |
| cs.OS | 操作系统 |
| cs.PF | 性能 |
| cs.PL | 编程语言 |
| cs.RO | 机器人学 |
| cs.SC | 符号计算 |
| cs.SD | 声音处理 |
| cs.SE | 软件工程 |
| cs.SI | 社会与信息网络 |
| cs.SY | 系统与控制 |

多个类别用逗号分隔，脚本会生成 `(cat:cs.CL OR cat:cs.LG)`：

```bash
python scripts/search_arxiv.py --categories cs.CL,cs.LG --keywords "reasoning" --days 7
```
