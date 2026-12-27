# 聊斋志异 · 新中式暗黑志怪水墨动画（9:16 抖音自动生成 & 本机一键上传流水线）

一套**开箱即用、端到端打通**的《聊斋志异》竖屏 AI 绘本短视频（1080×1920, 9:16, 30fps）自动化流水线：

- **新中式暗黑志怪水墨画风**：宣纸墨韵 + 幽蓝冷月 + 朱砂灯笼/红烛点缀；内置《画皮》定制水墨插画，并支持接入任意 OpenAI 兼容绘图 API（如硅基流动 FLUX / Kolors、OpenAI、火山方舟等）为新篇目自动生成分镜插画（无 Key 时自动回退内置水墨程序化绘景）。
- **电影级绘本动效**：平滑 Ken Burns 推拉摇移运镜 + 飘浮水墨薄雾 + 烛火摇曳 / 幽蓝鬼火 / 金红火星粒子 + 0.45s 电影感淡入淡出转场 + 古风卷轴警句卡 / 蒲松龄「异史氏曰」朱砂印章收尾卡 + 抖音安全区宋体动态字幕。
- **说书人配音 + 无版权志怪古风配乐**：微软免费神经网络深沉说书人音色（`zh-CN-YunjianNeural`）+ 纯 NumPy 合成五声音阶古筝、幽箫低频、古刹钟声与高潮鼓点（零版权风险）。
- **开箱即传**：仓库 `demos/huapi/` 已自带完整可上传的《画皮》成品包（`video.mp4` + `cover.jpg` + `subtitles.srt` + `meta.json`），克隆到你电脑即可一键预览并上传至抖音创作者后台。

---

## 一、最省事用法：本机一键启动「聊斋水墨动画工作室」（推荐）

在你自己的电脑（macOS / Windows，常用国内网络）克隆仓库后：

```bash
git clone https://github.com/startweb-bot/liaozhai-video-pipeline.git
cd liaozhai-video-pipeline
```

* **macOS / Linux**：运行 `bash start_mac_linux.sh`
* **Windows**：双击 `start_windows.bat`

浏览器会自动打开本机控制台（`http://127.0.0.1:8787`）：
1. 点击右上角 **「🌐 1. 打开真实 Chrome 登录抖音」**，在独立真实 Chrome 中用抖音 App 扫码登录（自动启用 CDP 9222 端口，规避二维码异常风控）。
2. 在 **「🏮 成品视频库」** 直接预览内置成品 `demos/huapi`（《画皮》），可随时修改标题、简介、话题或设置定时发布。
3. 点击 **「🚀 上传到抖音创作者后台」**，自动上传 MP4、填入标题话题、上传 9:16 自定义封面 `cover.jpg`、勾选「内容由AI生成」，停留在发布页由你最后核验后点击发布或存草稿。

---

## 二、命令行一条龙用法（生成新聊斋故事 + 自动上传）

```bash
# 1. 重新渲染内置《画皮》成品（使用仓库自带水墨原画 + Edge-TTS + 古风配乐）
python run_pipeline.py --episode huapi

# 2. 生成并直接衔接本机真实 Chrome 上传到抖音草稿箱
python run_pipeline.py --episode huapi --upload-douyin --draft --cdp-url http://127.0.0.1:9222

# 3. 接入 LLM（如 DeepSeek）+ AI 绘图 API（如硅基流动 FLUX），一句话全自动生成任意聊斋新篇目！
export LLM_API_KEY="你的LLM_API_KEY"
export LLM_BASE_URL="https://api.deepseek.com/v1"
export LLM_MODEL="deepseek-chat"

export IMAGE_API_KEY="你的绘图API_KEY"
export IMAGE_BASE_URL="https://api.siliconflow.cn/v1"
export IMAGE_MODEL="black-forest-labs/FLUX.1-schnell"

python run_pipeline.py --topic "画壁" --upload-douyin --draft --cdp-url http://127.0.0.1:9222
```

---

## 三、目录结构

```text
liaozhai-video-pipeline/
├── assets/huapi/              # 《画皮》新中式暗黑志怪水墨原画（9:16）
├── demos/huapi/               # 开箱即传的完整《画皮》抖音成品包（video.mp4 + cover.jpg + meta.json）
├── episodes/                  # 内置聊斋分镜剧本（huapi.json / laoshan_daoshi.json）
├── pipeline/
│   ├── schema.py              # 聊斋绘本分镜数据结构
│   ├── script_generator.py    # LLM 聊斋编导分镜生成器
│   ├── image_generator.py     # AI 绘图接口（支持本地原画 / OpenAI 兼容生图 API / 离线水墨绘景）
│   ├── tts_engine.py          # Edge-TTS 说书人配音（默认 zh-CN-YunjianNeural）与字幕切片
│   ├── bgm_synth.py           # 纯代码合成无版权古风五声音阶志怪配乐
│   ├── renderer.py            # 9:16 30fps Ken Burns 运镜 + 粒子氛围 + 古风卡 + 封面渲染器
│   └── packager.py            # FFmpeg 混音封装 + AIGC 合规元数据写入
├── uploader/
│   └── douyin_uploader.py     # 抖音创作者后台本机上传助手（真实 Chrome CDP / 持久化会话）
├── local_studio.py            # 本地可视化工作室 Web UI
└── run_pipeline.py            # 端到端命令行入口
```

---

## 四、合规与安全说明

1. **AIGC 强制标识**：本流水线生成的视频包含 AI 绘本插画与神经网络配音，已自动在 MP4 容器写入 `AIGC` 元数据，并在上传助手中自动尝试勾选「内容由AI生成」声明；发布前请务必肉眼核验。
2. **本机日常网络上传**：请勿在海外云服务器运行抖音自动上传；务必在个人电脑 + 固定国内网络 + 真实 Chrome 有头模式下低频合规发布。
