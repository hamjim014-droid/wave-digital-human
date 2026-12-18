# 视频工具接入（Codex 出成片的那一步）

## 视频工具是什么

口播成片需要一个**图生视频 / 数字人口播模型**：吃一张首帧图 + 一段说话音频，
输出嘴型对齐音频、脸还是本人的视频。Codex 原生只有生图、没有这个模型，
所以 Skill 自带适配脚本 `scripts/video_gen.py`，把这一步接到外部工具上。
没有视频工具时只能交付首帧效果图 + 台词 + 分镜，**不要冒充成片**。

## 三条路线（选一条）

| 路线 | 适合谁 | 成本 |
|---|---|---|
| A. fal.ai 口播模型（脚本内置，推荐） | 想在 Codex 里直接出片 | 按输出秒数付费，自备账号充值 |
| B. 通用命令 `WAVE_VIDEO_CMD` | 已有本地/自建图生视频 CLI、其他云服务封装 | 取决于你的工具 |
| C. 带视频生成的宿主（如 Muse） | 不想接 API | 宿主额度内 |

## 路线 A：fal.ai（Kling Avatar 等）

1. 注册 https://fal.ai ，在 https://fal.ai/dashboard/keys 建 API key 并充值。
2. key 只放环境变量，**不要写进仓库、不要贴聊天**：
   ```bash
   export FAL_KEY="你的key"
   python3 scripts/video_gen.py check   # FAL_KEY_set: true 即通
   ```
3. 准备说话音频：自己录，或用免费 TTS 合成（见下）。
4. 生成（先 `--dry-run` 看计划，确认花费再 `--yes`）：
   ```bash
   python3 scripts/video_gen.py generate \
     --image koubo-runs/demo/master_frame.jpg \
     --audio koubo-runs/demo/speech.mp3 \
     --output koubo-runs/demo/shots/01/raw.mp4 --dry-run
   python3 scripts/video_gen.py generate \
     --image koubo-runs/demo/master_frame.jpg \
     --audio koubo-runs/demo/speech.mp3 \
     --output koubo-runs/demo/shots/01/raw.mp4 --yes
   ```
   脚本自动：上传图/音频到 fal storage → 提交队列 → 轮询 → 下载成片。
5. 生成后照常质检：`wave_tools.py inspect-clip` 查规格/尾部静默，
   抽帧比脸和对称，多段再 `check-seam` + `concat`。

可选模型（`--model` 别名，价格以 fal 模型页为准，生成前先看）：
- `kling-avatar`（默认）`fal-ai/kling-video/ai-avatar/v2/standard`：图+音频口播，中英日韩。
- `kling-avatar-pro`：同系列 pro，更高分辨率/帧率，更贵。
- `veed-fabric` `veed/fabric-1.0`：图+音频口播，480p/720p。
- `sync-lipsync` `fal-ai/sync-lipsync/v3/image-to-video`：图+音频对口型。
也可以直接传任意 fal 模型 id（输入须为 `image_url` + `audio_url` 形态）。

注意：图和音频会上传到 fal 服务器生成，敏感照片先想清楚；输出 URL 是临时的，
脚本已自动下载到本地。单段音频别太长，长台词按 SKILL.md 分镜切段逐段生成。

## 说话音频从哪来（TTS）

口播模型吃的是音频，台词要先变声音。任选：
- **自己录**：音色最真，录 mp3/wav 即可。
- **edge-tts（免费）**：`pip install edge-tts` 后脚本可一步合成+生成：
  ```bash
  python3 scripts/video_gen.py generate \
    --image master_frame.jpg --text "大家好，我是……" --tts edge \
    --voice zh-CN-XiaoxiaoNeural --output raw.mp4 --yes
  ```
  换音色改 `--voice`（`edge-tts --list-voices` 看全部）。
- 其他 TTS（宿主配音、云 TTS、声音克隆）生成音频文件后用 `--audio` 传入。

## 路线 B：通用命令

已有图生视频工具（本地模型、ComfyUI 封装、其他云 API 的 CLI）时：
```bash
export WAVE_VIDEO_CMD='my-video-cli --image {image} --audio {audio} --prompt {prompt} --out {output}'
python3 scripts/video_gen.py generate --provider command \
  --image master_frame.jpg --audio speech.mp3 --output raw.mp4
```
占位符：`{image} {audio} {prompt} {duration} {output}`，命令须把成片写到 `{output}`。

## 常见卡点

- `FAL_KEY not set`：没 export，或 Codex 会话没继承环境变量——在启动 Codex 的终端里先 export 再开会话。
- 没加 `--yes` 被拦：fal 按秒收费，这是防误烧钱的确认闸，先报预估秒数给用户。
- 脸不像/口型差：先回到首帧确认（多图锁脸、对称），再换 pro 模型或缩短单段音频。
- 生成超时：脚本报 request_id，去 fal dashboard 查该任务，别重复提交烧钱。
