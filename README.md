# wave-digital-human

Wave 数字分身口播 Skill：多张真人照片锁脸，先出工作室首帧效果图确认像不像，
再按台词分段生成单人口播视频，带逐字校验、抽帧/对称质检、接缝检查与合成脚本。

## 先说清：能不能直接跑通

这个 Skill 是**流程 + 质检脚本**，本身不带生图/生视频模型。能不能出成片，
取决于你跑它的宿主有没有对应工具：

| 宿主能力 | 能做到哪一步 |
|---|---|
| 只有 Codex（原生） | ✅ 装 Skill、读流程、跑质检脚本；有生图工具时可出首帧效果图。❌ Codex 原生没有图生视频/口播视频生成，出不了口播成片 |
| Codex + 外部图生视频服务/API | ✅ 首帧在 Codex 出，视频段用外部服务（需自备账号/API key，支持首尾帧锚定 + 人声口型）生成，再回本脚本质检合成 |
| Muse 等带视频生成的宿主 | ✅ 全流程：首帧确认 → 分段口播 → 质检 → 合成 |

所以：**别人 clone 到 Codex 能直接跑通的是安装、首帧和质检脚本；
口播成片那一步必须另有视频生成工具**，Skill 里没有内置、也不会替你开通。

## 安装（Codex）

前置：`python3`（3.9+）+ `ffmpeg/ffprobe` 在 PATH 里
（macOS `brew install ffmpeg`；Ubuntu/Debian `sudo apt install ffmpeg`；
Windows 装 ffmpeg 后把 `bin` 加进 PATH）。

```bash
git clone https://github.com/hamjim014-droid/wave-digital-human.git \
  ~/.codex/skills/wave-digital-human
python3 ~/.codex/skills/wave-digital-human/scripts/wave_tools.py --help
```

装完**开一个新的 Codex 会话**（旧会话不会重新扫技能目录），然后：

```text
$wave-digital-human 用我发的这几张照片做数字人口播，
台词是「大家好，我是……」。先出工作室首帧效果图给我确认像不像，
确认后再出样片。
```

仓库根目录就是技能根目录（`SKILL.md` 在根上），clone 到
`~/.codex/skills/wave-digital-human` 即可，不要再套一层目录。
`skill.yaml` 是 Muse 用的元数据，Codex 忽略它，不影响使用。

自检脚本（不需要任何模型，先验证工具链）：

```bash
cd ~/.codex/skills/wave-digital-human
python3 scripts/wave_tools.py validate-storyboard \
  examples/storyboard.json --script-file examples/script.txt
```

输出 `"ok": true` 说明脚本链路通了。

## 用法

给照片（越多越像，正脸清晰、不同角度）+ 台词，说“用 wave-digital-human 做口播”：

1. 先看首帧效果图，确认脸像、左右对称；
2. 确认后生成样片，逐段试听（视频生成工具见上表）；
3. 多段时查接缝再合成 `final.mp4`。

项目文件放当前工作目录的 `koubo-runs/<日期-短名>/`，照片、台词、首帧、成片分开放。

## 目录

- `SKILL.md` 流程与铁律（Codex/Muse 都读这个）
- `references/` 提示词模板、声音锁定与语速
- `scripts/wave_tools.py` 分镜校验 / 单段质检 / 接缝检查 / 合成（零第三方依赖）
- `examples/` 可直接跑通校验的台词 + 分镜示例

## 常见卡点

- **Codex 里喊不出技能**：多半是旧会话或目录套了一层；新开会话，
  确认 `~/.codex/skills/wave-digital-human/SKILL.md` 存在。
- **生图工具报错/缺组件**：先修宿主组件（如 Codex 的 code-mode-host），
  别把工具故障当成 Skill 不能用。
- **脸不像**：加照片、把本人标志特征（痣、刘海、脸型）写进提示词，
  禁美化词；还不行就直接用原照片作首尾帧动画。
- **合成报无音轨**：新版脚本会自动补静音轨；先 `inspect-clip` 看 `has_audio`。

流程思路参考开源数字人口播实践，结合 Wave 实测的锁脸、对称与先看效果图经验改写。
