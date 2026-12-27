# 🐾 动物城儿童安全与好习惯动画（类《疯狂动物城》风格）· 9:16 抖音自动生成 & 本机一键上传流水线

一套面向**原创动物城 IP 儿童科普/安全好习惯短视频**（1080×1920, 9:16, 30fps）的端到端自动化生产与本机抖音上传流水线：

### 核心特性
1. **原创角色一致性圣经（`characters/cast.json`）**
   - 规避版权风险，全系列固定 3 位可爱原创角色：
     - **🐰 米粒（小兔安全官）**：`zh-CN-XiaoyiNeural` 官方卡通女声，穿天蓝安全背心与金色小星徽章。
     - **🦊 阿橘（机灵小狐狸）**：`zh-CN-YunxiaNeural` 官方卡通男童声，穿薄荷绿卫衣背黄色小书包。
     - **🐻 咚咚大叔（暖心大熊司机）**：`zh-CN-YunjianNeural` 温暖男声，驾驶黄色双层动物城巴士。
   - 生成每集分镜时自动注入角色统一 3D 皮克斯设定，并自动导出即梦/可灵可直接复制的 `prompts_for_jimeng_kling.txt`。
2. **双轨动画生产引擎（3D AI 视频 + 零成本卡通动态预演）**
   - **3D 皮克斯 AI 视频模式（`--mode ai_video` 或 `auto`）**：对接 **火山方舟/即梦 Seedance (`volcengine`)**、**可灵 (`kling`)**、**硅基流动 Wan2.1 (`siliconflow`)**；也支持直接在即梦/可灵网页端生成 4 段视频后拖入 `assets/<slug>/clips/<scene_id>.mp4`，自动完成多角色对轨配音、彩色角色字幕、欢快马林巴 BGM 混音与抖音封面封装。
   - **零成本卡通动态预演模式（`--mode cartoon_preview`）**：未配置视频 API Key 时自动运行明亮 3D 光影卡通舞台（实时眨眼、按说话角色驱动口型同步、红绿灯切换、大熊巴士驶过、星星口诀卡），并支持浏览器 **60fps 实时预演**。
3. **开箱即传**：仓库 `demos/ep01_cross_road/` 已内置完整首集 Demo《红绿灯大冒险：一停二看三通过》（`video.mp4` + `cover.jpg` + `subtitles.srt` + `meta.json` + `prompts_for_jimeng_kling.txt`）。

---

## 一、本机一键启动可视化工作室（推荐）

```bash
git clone https://github.com/startweb-bot/animal-city-video-pipeline.git
cd animal-city-video-pipeline

# macOS / Linux（Windows 直接双击 start_windows.bat）
bash start_mac_linux.sh
```

打开 `http://127.0.0.1:8787` 后：
1. 点击 **「⚡ 浏览器 60fps 实时预演」** 直接在浏览器预览动物城动画；
2. 点击右上角 **「🌐 1. 打开真实 Chrome 登录抖音」** 扫码登录创作者后台；
3. 在「成品视频库」预览 `demos/ep01_cross_road`，修改标题/简介/话题后点击 **「🚀 上传到抖音创作者后台」**（自动上传封面并勾选「内容由AI生成」）。

---

## 二、升级为电影级 3D 皮克斯 AI 视频（即梦 / 可灵 / Wan2.1）

### 方式 A：全自动 API 出片（配置环境变量即可）
```bash
# 1. 3D 皮克斯生图 API（支持火山 Seedream / 硅基流动 FLUX / OpenAI）
export IMAGE_API_KEY="你的生图API_KEY"
export IMAGE_BASE_URL="https://api.siliconflow.cn/v1"
export IMAGE_MODEL="black-forest-labs/FLUX.1-schnell"

# 2. 图生视频 API（volcengine=火山即梦Seedance | kling=可灵 | siliconflow=Wan2.1）
export VIDEO_API_PROVIDER="volcengine"
export VIDEO_API_KEY="你的视频API_KEY"
export VIDEO_MODEL="doubao-seedance-1-0-pro-250528"

# 3. 可选：接入 LLM（如 DeepSeek）输入任意儿童习惯主题全自动编剧出片
export LLM_API_KEY="你的LLM_API_KEY"
export LLM_BASE_URL="https://api.deepseek.com/v1"
export LLM_MODEL="deepseek-chat"

python run_pipeline.py --episode ep01_cross_road --mode ai_video
# 或自定义新主题：
python run_pipeline.py --topic "不跟陌生人走" --mode ai_video
```

### 方式 B：网页端即梦/可灵零代码混剪（最省钱）
1. 打开 `demos/ep01_cross_road/prompts_for_jimeng_kling.txt`，复制每幕角色统一的 3D 提示词去即梦/可灵生成 4 段 9:16 MP4；
2. 将 4 段 MP4 按分镜名放入 `assets/ep01_cross_road/clips/`（如 `scene_01_temptation.mp4`）；
3. 运行 `python run_pipeline.py --episode ep01_cross_road`，脚本自动检测本地镜头并完成多角色配音、欢快配乐、安全区字幕与抖音发布包封装！
