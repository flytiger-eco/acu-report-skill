# acu-report-skill 快速开始

## 1. 获取 skill 

### Qwen

```bash
cd <project-dir>
git clone https://github.com/flytiger-eco/acu-report-skill.git .qwen/skills/acu-report-skill
```

### Qoder

Qoder 支持三种模式，安装方式各有不同：

#### 编辑器模式

1. 下载 skill 代码：
   ```bash
   git clone https://github.com/flytiger-eco/acu-report-skill.git
   ```
2. 将代码目录压缩为 zip 包（只打包仓库中的文件，不包含 `.git` 目录）：
   ```bash
   cd acu-report-skill && git archive --format=zip -o ../acu-report-skill.zip HEAD && cd ..
   ```
3. 在 Qoder 编辑器中，打开 **设置 → 技能、智能体、指令**，点击「技能」旁的 **导入** 按钮，选择生成的 zip 包完成导入。

#### Quest 模式

1. 下载 skill 代码并压缩为 zip 包（同上步骤 1-2）。
2. 在 Quest 对话窗口中，点击左下角的 **设置按钮**，进入设置界面。
3. 在左侧栏选择 **技能、指令**，点击「技能」旁的 **导入** 按钮，选择 zip 包完成导入。

> **注意：** 导入时需要选择 zip 文件，但界面上的确认按钮显示为"选择文件夹"，容易造成误解。请务必选中 `.zip` 文件本身，而非文件夹。

#### CLI 模式

Qoder CLI 无需 zip 包，直接将 skill 代码放入 skills 目录即可：

```bash
# 用户级（适用于所有项目）
git clone https://github.com/flytiger-eco/acu-report-skill.git ~/.qoder/skills/acu-report-skill

# 或项目级（仅当前项目）
mkdir -p ~/my_project/.qoder/skills
cd ~/my_project
git clone https://github.com/flytiger-eco/acu-report-skill.git .qoder/skills/acu-report-skill
```

安装后执行 `/skills reload` 或开启新会话即可生效。可通过 `/skills` 命令确认加载状态。

---

> **更新技能：** 编辑器模式和 Quest 模式需先删除已导入的技能再重新导入 zip 包；CLI 模式进入 skill 目录执行 `git pull` 更新后执行 `/skills reload` 即可。


## 2. 环境前置条件

无论使用哪个 Agent，都需要确保运行环境中具备 acu_report 库。以下两种方式任选其一：

### 方式 A：从 extras/python 目录直接引用

适用于已安装 SAIL SDK 或独立 Asight Compute 的环境：

```bash
# 确认环境变量已设置
echo $PPU_SDK       # SAIL SDK 环境
# 或者
echo $ASIGHT_HOME   # 独立 Asight Compute 环境

# 检查 acu_report 模块是否存在
ls $PPU_SDK/asight/extras/python/
# 或
ls $ASIGHT_HOME/extras/python/

# 若目录存在，将其加入 PYTHONPATH 即可
export PYTHONPATH=$PYTHONPATH:$PPU_SDK/asight/extras/python/
# 或
export PYTHONPATH=$PYTHONPATH:$ASIGHT_HOME/extras/python/
```

### 方式 B：通过安装脚本下载 whl 包

适用于没有 SDK extras 目录的环境，安装脚本从官方发布站点下载并安装与当前平台匹配的 whl 包（需要网络）。

```bash
# <skill 目录> 是第 1 步安装 skill 的位置，例如 ~/.qoder/skills/acu-report-skill、
# .qoder/skills/acu-report-skill、.qwen/skills/acu-report-skill；导入 zip 包的填解压后的目录
python3 <skill 目录>/helpers/install_acu_report.py

# 验证安装
python3 -c "import acu_report; print('OK')"
```

**手动安装（不跑脚本）**：访问官方下载中心 <https://developer.t-head.cn/download/index.html?type=TOOLs>，在页面中选择 `acu_report`，下载与当前平台匹配的 whl 文件，然后执行：

```bash
pip install acu_report-<版本>-<平台标签>.whl   # 替换为实际下载的文件名
```

---

## 3. 使用提示语

### 3.1. 分析已有报告（最常用场景）

直接提供 `.acurep` 文件路径：

```text
使用 /acu-report-skill 分析这份 acu 性能报告：/path/to/report.acurep 中索引 25 的 kernel 为什么慢？
```

```text
使用 /acu-report-skill 分析 /tmp/flash_attn.acurep
```

---

## 4. LLM 分析输出

### 4.1. 输出流程

LLM 收到请求后会自动执行以下步骤：

```text
Step 0: 创建 profile/<run_name>/ 目录结构
Step 4: 用 acu_report Python 模块解析 .acurep 报告
Step 5: 执行六维分析（占有率、尾效应、停顿、Tensor Core、时间线、访存）
Step 6: 匹配诊断 Pattern（A-N）
Step 7: 按 07-report-template.md 模板生成完整中文分析报告
```

### 4.2. 输出格式

最终输出为一份结构化报告（中英文混排，metric 名保持英文），主要章节：

```text
# <kernel_name> Profiling Report
## 0. Profiling setup        ← 数据来源、Artifacts 目录
## 1. Headline numbers       ← 关键 metric 表 + One-line read
## 2. Per-dimension analysis ← 六维分析（occupancy/tail/stall/TFU/timeline/memory）
## 3. Summary diagnosis      ← 汇总表 + 综合诊断
## 4. Optimization directions ← 按 impact 排序的优化建议
## 5. Confidence & caveats   ← 结论置信度
## 6. Reproduction           ← 复现命令
```

### 4.3. 注意事项

- 报告内容可能不会完整输出到屏幕，注意阅读报告文件
- 报告文件生成到 `profile/<run_name>/REPORT.md` 文件
