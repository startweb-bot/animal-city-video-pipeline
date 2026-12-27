# 聊斋志异 · 国漫 2D 水墨皮影骨骼动画 & AI 图生视频双模式抖音流水线

一套**真正动起来、双模式切换、开箱即传**的《聊斋志异》9:16 竖屏短视频（1080×1920, 30fps）自动化流水线：

### 两大动画引擎模式（可一键切换）
1. **默认模式 · 国漫 2D 水墨皮影/剪影逐帧骨骼动画（`--mode puppet`，零额外 API 成本）**
   - 纯 HTML5 Canvas 2D 多关节骨骼角色动画 + 宣纸水墨纹理 + 3D 多层视差古建与山水：
     - **第一幕·寒夜奇遇**：书生王生提着物理摆动的红灯笼沿石板巷真实步进，白衣美人水袖黑发随风飘动，暗处闪现青面鬼影。
     - **第二幕·道士示警**：老道士大步跨出、剑指点眉、拂尘生光，幽蓝死气如蛇般缠绕书生周身，书生摇头摆手浑然不觉。
     - **第三幕·窗棂窥皮**：镜头穿过破窗棂 2.5D 推进，红烛跳动映出墙上呼吸扩张的巨大鬼影，青面厉鬼执笔**逐笔在人皮上实时画出双眉与红唇**，骤然抬头闪红眼惊吓！
     - **第四幕·拂尘斩妖**：三段连贯动作戏——拂尘金光波抵御黑雾鬼爪 → 木门爆裂木屑飞溅 → 老道士挥舞桃木剑劈出金红剑气，将厉鬼斩作漫天火星青烟。
     - **终幕·异史氏曰**：黎明月洞门孤亭、残烛青烟袅袅上升、朱砂印章落下盖印收尾。
   - 幕间采用**有机墨滴晕染转场**，并内置 **60fps 浏览器实时动画预演**！
2. **进阶模式 · AI 图生视频 I2V 流水线（`--mode i2v`）**
   - 原生对接 **硅基流动 Wan2.1-I2V (`siliconflow`)**、**火山方舟/即梦 Seedance (`volcengine`)**、**可灵 Kling (`kling`)**，只需配置 `VIDEO_API_KEY` 即可将分镜原画转为 AI 视频镜头，自动对轨配音时长、烧录安全区字幕并混音封装（未配置 Key 时自动回退 `puppet` 模式）。

---

## 一、最省事用法：本机一键启动工作室（含 60fps 实时预演）

```bash
git clone https://github.com/startweb-bot/liaozhai-video-pipeline.git
cd liaozhai-video-pipeline
```

* **macOS / Linux**：运行 `bash start_mac_linux.sh`
* **Windows**：双击 `start_windows.bat`

打开 `http://127.0.0.1:8787` 后：
1. 点击 **「⚡ 浏览器 60fps 实时动画预演」**，即可直接在浏览器观看《画皮》实时骨骼动画。
2. 点击右上角 **「🌐 1. 打开真实 Chrome 登录抖音」**，扫码登录创作者后台。
3. 在 **「🏮 成品视频库」** 直接预览内置的 `demos/huapi`（《画皮》2D 水墨骨骼动画完整成品），点 **「🚀 上传到抖音创作者后台」** 自动上传视频、封面、文案并勾选 AI 声明。

---

## 二、命令行一条龙用法

```bash
# 1. 默认：渲染国漫 2D 水墨皮影骨骼动画（零额外 API 成本）
python run_pipeline.py --episode huapi --mode puppet

# 2. 渲染《劳山道士》并直接接管本机真实 Chrome 上传到抖音草稿箱
python run_pipeline.py --episode laoshan_daoshi --mode puppet --upload-douyin --draft --cdp-url http://127.0.0.1:9222

# 3. 启用 AI 图生视频（以硅基流动 Wan2.1 为例，也可换 volcengine / kling）
export VIDEO_API_PROVIDER="siliconflow"
export VIDEO_API_KEY="你的硅基流动API_KEY"
export VIDEO_MODEL="Wan-AI/Wan2.1-I2V-14B-720P"
python run_pipeline.py --episode huapi --mode i2v

# 4. 接入 LLM（如 DeepSeek），输入任意聊斋篇目全自动编剧 + 出片
export LLM_API_KEY="你的LLM_API_KEY"
export LLM_BASE_URL="https://api.deepseek.com/v1"
export LLM_MODEL="deepseek-chat"
python run_pipeline.py --topic "画壁" --mode puppet
```

---

## 三、合规与安全说明

1. **AIGC 强制标识**：MP4 容器已自动写入 `AIGC` 元数据，上传助手会自动尝试勾选「内容由AI生成」；发布前请肉眼核验。
2. **本机日常网络上传**：请勿在海外云服务器运行抖音自动上传；务必在个人电脑 + 固定国内网络 + 真实 Chrome 有头模式下合规操作。
