# system prompt analysis — 2026-12-11-02

sha = first 16 hex of sha1(block text) — identical sha across snapshots means the block is untouched.

## system prompt #1  (2081 chars, 1 occurrence(s))

| block | chars | sha |
|---|---|---|
| response_language | 82 | `93aaef91d7f79a54` |

## system prompt #2  (48246 chars, 1 occurrence(s))

| block | chars | sha |
|---|---|---|
| content_policy | 1036 | `1d3fae07e0a31a44` |
| personal_files_safety | 2269 | `81de19d5d3941a83` |
| regional_conventions | 537 | `4f139ae11f7d7ece` |
| working_modes | 406 | `56b6bdf4a58efe57` |
| agent_loop | 1157 | `2cdeafbe27a3c4cb` |
| result_presentation | 982 | `9302104a203a9d99` |
| final_answer_instructions | 1424 | `217e0d2b229162bc` |
| automations | 3170 | `d099b8505228597f` |
| tool_use | 1396 | `e58fae37ac77f846` |
| search_routing | 1091 | `87aa9f6527b52dfb` |
| agent_mail | 233 | `02bcbcafa101f568` |
| instructions_for_visualizer | 3036 | `a8de42c293be887c` |
| visualizer_theme_contract | 866 | `21d0cae47bb40d89` |
| visualizer_examples | 1071 | `89ca20aecb48e662` |
| task_management | 847 | `161ea60dcc5ea6ce` |
| asking_questions | 538 | `c1c5fd054e2088e0` |
| tool_usage_policy | 1636 | `af3cc4ff94a43b6f` |
| agent_skills | 1619 | `9dee0f37316d6042` |
| library_routing | 621 | `06acadc2dfb14838` |
| app_development_routing | 1361 | `dacef482625f8205` |
| office_skill_routing | 1545 | `89d6f5c1cacaaffe` |
| browser_and_computer_use | 906 | `3cb05e43f128b8aa` |
| plugin_management | 4668 | `fc3cd0d7a30ac099` |
| expert_management | 284 | `738d41a4dc6ed991` |
| mcp_configuration | 1148 | `7369d6539c5204d9` |
| html_validation | 271 | `8c90ed3eaedba474` |
| response_language | 190 | `0a2be88ff27b41f7` |
| memory_system | 3884 | `08b4f04c97788b6b` |
| user_memory | 4232 | `dc37102eee8dbd0c` |
| memory | 3932 | `af7179d1e309ee50` |
| # Explicit triggers | 277 | `c0d990bad4d537e1` |
| # Proactive triggers (no explicit ask needed) | 754 | `7dbf20a76818f4c5` |
| # Specification triggers (no verb needed) | 676 | `9d92275075f6036d` |
| # Multi-visualization responses | 529 | `22f6173e017c6bdb` |
| # Design guidance | 17922 | `c7ec338c3612729d` |
| # Layer 1 — Cloud Memory | 1159 | `b7c973e8288c30d0` |
| # Layer 2 — User-level Local Memory (read/write) | 539 | `9bd5ffc54c236912` |
| # Layer 3 — Workspace Memory (read/write) | 2357 | `bc7ab7e8be562986` |
| # 用户级记忆（跨项目） | 14 | `63e6368da8b3504d` |
| ## 资产位置 | 708 | `035a0343ad7678da` |
| ## 环境坑 | 8 | `49ec775933e4eabb` |
| ### git push 到 GitHub（Windows / Git Bash） | 634 | `0b0d9d1b02f50f49` |
| ### 换行符：系统级 `core.autocrlf=true` | 317 | `3f4e785f68aaa1ba` |
| ### cmd 里 `python` 静默无输出（WindowsApps 占位 stub 劫持） | 723 | `65cac3339bdc48e0` |
| ### pip 清华镜像（2026-11-29 反转：pip 请求 403，改用阿里云） | 894 | `cef44d5d597f1345` |
| ### Python 依赖：本机已有 vs 装包会卡（2026-10-19 实测） | 552 | `b97888466fe48959` |
| ### 本机 GPU：GTX 1050 Ti 4GB（2026-10-17 实测） | 4126 | `7799c682542076cf` |

## system prompt #3  (48050 chars, 35 occurrence(s))

| block | chars | sha |
|---|---|---|
| content_policy | 1036 | `1d3fae07e0a31a44` |
| personal_files_safety | 2269 | `81de19d5d3941a83` |
| regional_conventions | 537 | `4f139ae11f7d7ece` |
| working_modes | 406 | `56b6bdf4a58efe57` |
| agent_loop | 1157 | `2cdeafbe27a3c4cb` |
| result_presentation | 982 | `9302104a203a9d99` |
| final_answer_instructions | 1424 | `217e0d2b229162bc` |
| automations | 3170 | `d099b8505228597f` |
| tool_use | 1396 | `e58fae37ac77f846` |
| search_routing | 1091 | `87aa9f6527b52dfb` |
| agent_mail | 233 | `02bcbcafa101f568` |
| instructions_for_visualizer | 3036 | `a8de42c293be887c` |
| visualizer_theme_contract | 866 | `21d0cae47bb40d89` |
| visualizer_examples | 1071 | `89ca20aecb48e662` |
| task_management | 847 | `161ea60dcc5ea6ce` |
| asking_questions | 538 | `c1c5fd054e2088e0` |
| tool_usage_policy | 1636 | `af3cc4ff94a43b6f` |
| agent_skills | 1619 | `9dee0f37316d6042` |
| library_routing | 621 | `06acadc2dfb14838` |
| app_development_routing | 1361 | `dacef482625f8205` |
| office_skill_routing | 1545 | `89d6f5c1cacaaffe` |
| browser_and_computer_use | 906 | `3cb05e43f128b8aa` |
| plugin_management | 4668 | `fc3cd0d7a30ac099` |
| expert_management | 284 | `738d41a4dc6ed991` |
| mcp_configuration | 1148 | `7369d6539c5204d9` |
| html_validation | 271 | `8c90ed3eaedba474` |
| response_language | 190 | `0a2be88ff27b41f7` |
| memory_system | 3688 | `4a2b6c7c16c95b10` |
| user_memory | 4232 | `dc37102eee8dbd0c` |
| memory | 3932 | `af7179d1e309ee50` |
| # Explicit triggers | 277 | `c0d990bad4d537e1` |
| # Proactive triggers (no explicit ask needed) | 754 | `7dbf20a76818f4c5` |
| # Specification triggers (no verb needed) | 676 | `9d92275075f6036d` |
| # Multi-visualization responses | 529 | `22f6173e017c6bdb` |
| # Design guidance | 17922 | `c7ec338c3612729d` |
| # Layer 1 — Cloud Memory | 1159 | `b7c973e8288c30d0` |
| # Layer 2 — User-level Local Memory (read/write) | 539 | `9bd5ffc54c236912` |
| # Layer 3 — Workspace Memory (read/write) | 2161 | `c61910bcc9faf620` |
| # 用户级记忆（跨项目） | 14 | `63e6368da8b3504d` |
| ## 资产位置 | 708 | `035a0343ad7678da` |
| ## 环境坑 | 8 | `49ec775933e4eabb` |
| ### git push 到 GitHub（Windows / Git Bash） | 634 | `0b0d9d1b02f50f49` |
| ### 换行符：系统级 `core.autocrlf=true` | 317 | `3f4e785f68aaa1ba` |
| ### cmd 里 `python` 静默无输出（WindowsApps 占位 stub 劫持） | 723 | `65cac3339bdc48e0` |
| ### pip 清华镜像（2026-11-29 反转：pip 请求 403，改用阿里云） | 894 | `cef44d5d597f1345` |
| ### Python 依赖：本机已有 vs 装包会卡（2026-10-19 实测） | 552 | `b97888466fe48959` |
| ### 本机 GPU：GTX 1050 Ti 4GB（2026-10-17 实测） | 4126 | `7799c682542076cf` |

## system prompt #4  (254 chars, 1 occurrence(s))

| block | chars | sha |
|---|---|---|
| # Response Language | 181 | `9a4507c4bd4c8cd7` |

