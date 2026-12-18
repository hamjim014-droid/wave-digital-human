# wave-digital-human

Wave 数字分身口播 Skill：多张真人照片锁脸，先出工作室首帧效果图确认像不像，
再按台词分段生成单人口播视频，带逐字校验、抽帧/对称质检、接缝检查与合成脚本。

## 用法
给照片（越多越像）+ 台词，说“用 wave-digital-human 做口播”：
1. 先看首帧效果图，确认脸像、左右对称；
2. 确认后生成样片，逐段试听；
3. 多段时查接缝再合成 `final.mp4`。

## 安装
把本目录放到技能目录（如 `~/.codex/skills/wave-digital-human` 或
`~/workspace/custom-skills/wave-digital-human`），脚本零第三方依赖，
只需 `python3` + `ffmpeg/ffprobe`：
```bash
python3 scripts/wave_tools.py --help
```

## 目录
- `SKILL.md` 流程与铁律
- `references/` 提示词模板、声音锁定与语速
- `scripts/wave_tools.py` 分镜校验 / 单段质检 / 接缝检查 / 合成

流程思路参考开源数字人口播实践，结合 Wave 实测的锁脸、对称与先看效果图经验改写。
