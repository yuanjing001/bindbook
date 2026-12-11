# bindbook

把看到的文章链接**装订成一本书**——存进 iCloud，用微信读书读、用语音听。

## 工作流程

```
链接（命令行 / 剪贴板）
   ↓  抓取网页（HTTP）
   ↓  抓不到？→ 换真实浏览器渲染（Playwright + Chrome）
正文抽取（去广告、导航、推荐位、评论区、登录弹窗）
   ↓  生成
标题.md   ← 主产出：结构化 Markdown（front matter + 标题层级 + 本地图片）
标题.txt  ← 同一篇的纯文本版，给微信读书导入朗读
标题.epub ← 可选：排版最好，带目录和封面
   ↓  落盘
iCloud Drive / 微信读书/
   ↓  手动导入一次
微信读书 App → 导入书籍 → 书架 → 语音朗读
```

**为什么同时产出 `.md` 和 `.txt`**：微信读书支持的导入格式是
TXT / EPUB / PDF / DOC / DOCX / MOBI / AZW3，**不包含 Markdown**。
只存 `.md` 的话微信读书这一步就断了，所以额外导一份纯文本给它朗读；
`.md` 则是给你自己看、改、归档（Obsidian 直接就能用）的。

输出目录默认是 `~/Library/Mobile Documents/com~apple~CloudDocs/微信读书/`，
也就是 iCloud Drive 里的 `微信读书` 文件夹。

## 安装

```bash
./setup.sh          # 建虚拟环境 + 装依赖（trafilatura / requests / lxml / Pillow / markdownify / playwright）
```

浏览器兜底优先用你系统里已装的 Google Chrome，所以不用额外下载浏览器；
只有没装 Chrome 时才需要 `playwright install chromium` 兜底。

装好后直接用 `./bindbook`。

## 用法

```bash
./bindbook https://example.com/article      # 导入一篇文章
./bindbook URL1 URL2                        # 一次导入多篇
./bindbook --watch                          # 常驻：复制到链接就自动导入
./bindbook --list                           # 查看已导入的书
./bindbook --open                           # 在 Finder 里打开输出目录
```

常用选项：

| 选项 | 作用 |
| --- | --- |
| `--out DIR` | 换输出目录（例如先存到 `~/Desktop` 测试） |
| `--format md,txt` | 输出格式，默认 `md,txt`；可写 `md` / `txt` / `epub` / `all` |
| `--render` | 强制走浏览器渲染，跳过 HTTP 直接抓 |
| `--no-render` | 禁用浏览器兜底，只用 HTTP（更快，但抓不到 JS 渲染页） |
| `--title "书名"` | 覆盖自动抓到的标题 |
| `--no-images` | 不下载图片，EPUB 更小、导入更快 |
| `--image-width N` | 图片最大宽度，默认 1400 像素 |
| `--force` | 同一篇文章重新生成（默认跳过已导入的） |
| `--dry-run` | 只抓取解析，不写文件 |
| `--json` | 输出 JSON，方便脚本处理 |

重复导入同一个链接会被自动跳过（会去掉 `utm_*`、`spm`、`from` 等跟踪参数后比对），
同一篇文章只保留一份。

## 导入微信读书

文件已经在 iCloud Drive 里了，只需要**手动导入一次**：

**iPhone / iPad**

1. 确认 iCloud Drive 没开「仅保留此电脑」——开了 iPhone 上就看不到文件。
2. 微信读书 → 书架 → 右上角 **「+」** → **导入** → 在文件选择器里浏览
   *iCloud Drive → 微信读书*，选中刚生成的 `.txt`（或 `.epub`）。
3. 导入后长按这本书 → **移入书架**。

如果你的微信读书版本在文件选择器里找不到 iCloud Drive，改用：
**文件** App → iCloud Drive → 微信读书 → 长按文件 → **分享** → **微信读书**。

**用 `.txt` 还是 `.epub` 朗读？**
- `.txt`——纯文本，断句最稳，适合长时间听。标题层级会变成普通段落，没有目录。
- `.epub`——有目录和封面，翻页和定位章节更方便，排版也更好看。
  想要目录就加 `--format epub`（或 `--format all` 三种都出）。

导入后微信读书的「听书」按钮就能用了（自动朗读、语速调整等功能需要会员）。

## 合集模式：把一个目录页变成一本书

公众号的「译文汇总」这类文章本身就是一份目录，一篇里链接了几百篇子文章。
`--collection` 会把目录页里的每一篇都抓下来，合并成**一本** Markdown 和一本 EPUB。

```bash
rh --collection "https://mp.weixin.qq.com/s/xxxx"
```

产出：

```
“禅境习惯”译文汇总.md      ← 一本书：front matter + 目录 + 分期分篇正文
“禅境习惯”译文汇总.epub    ← 同一本书，带两级目录（期 → 篇）
images/                     ← 所有配图，Markdown 用相对路径引用
```

Markdown 里的层级是这样铺开的：

```markdown
# “禅境习惯”译文汇总
> 共 442 篇 · 31 期

## 目录
- **第 01 期**
  - 一丝不苟注意力的练习
  - ...

## 第 01 期

### 一丝不苟注意力的练习
正文……（图片写成 `![](images/xxx.jpg)`，跟着文件夹走）
```

EPUB 的目录是嵌套的：先列 31 期，点开期下面是该期的每一篇。

### 它是怎么绕过微信验证的

微信对**带参数的长链**（`/s?__biz=…&mid=…&sn=…`）在非微信客户端环境下会返回
验证页（`secitptpage/verify.html`），普通 HTTP、浏览器直连、甚至带上本机 Chrome 的
cookie 都会被拦。

但微信的验证页自带一段 JavaScript：它跑完之后会给当前会话发放一个 `poc_token`，
**之后同一会话再访问任意文章就直接放行**。所以工具用一个长驻浏览器会话：

1. 先访问任意一篇（会落到验证页，JS 自动跑完）
2. 会话建立信任后，逐篇直取
3. 每篇约 5～8 秒，442 篇大约 45 分钟

中间任何时候中断都不会丢进度——每抓完一篇就写进
`~/.cache/bindbook/collections/<hash>/`，重跑同一命令会跳过已抓的。
缓存故意放在 iCloud 之外：它体积不小、可以随时重新生成，放进去只会拖慢同步。

### 常用选项

| 选项 | 作用 |
| --- | --- |
| `--limit N` | 只抓前 N 篇（先小规模试跑） |
| `--format md,epub` | 合集模式默认产出 md + epub |
| `--no-images` | 不下图片，书会小很多、跑得更快 |
| `--out DIR` | 换输出目录（书比较大，建议先存本地再同步） |

合集模式实测：442 篇、31 期约 45 分钟（约 5 秒/篇），零失败。

### 合集模式的注意事项

- **书可能很大**：442 篇 + 全部配图，EPUB 体积取决于图片数量，`--no-images` 能显著瘦身。
- **导入微信读书**：EPUB 几百个章节时，首次导入会比普通文章慢一些，属正常。
- **索引页要能识别**：条目链接文字带「数字 + 空格 + 标题」的形式才会被当成目录项
  （这是公众号汇总文章的常见写法）。如果链接文字没有编号，会提示「没有找到文章链接」。
- **抓取过程需要浏览器**：合集模式用 Playwright 驱动 Chrome，比单篇慢，但只对
  目录页里的文章生效，普通文章仍然走 HTTP 快路径。
- **书里不留原文链接**：每篇末尾的「原文：…」、目录后的索引链接、以及正文里指向
  公众号的其他文章链接，全部降级为纯文字（文字保留，链接去掉），朗读时不会读出
  一串 URL。指向站外的普通链接（如维基百科）保持原样。

## 浏览器兜底

有些站点正文是 JavaScript 渲染的，HTTP 只能拿到一个空壳。
工具默认先走 HTTP，**抓不到正文就自动换真实浏览器重试**：

| 站点 | 纯 HTTP | 浏览器渲染 |
| --- | --- | --- |
| 今日头条文章 | 抽取 0 字 | 抽取 2855 字 ✅ |
| 微博主页 | 9.5 KB 空壳 | 160 KB 真实内容 ✅ |
| 微信公众号 / 少数派 / 阮一峰 | 直接可用 | 不触发兜底 |

渲染时会自动移除登录弹窗、遮罩层这类浮层——否则它们会抢走正文。

```bash
./bindbook --render URL     # 强制渲染
./bindbook --no-render URL  # 禁用渲染，只用 HTTP
```

## 剪贴板监听

```bash
./bindbook --watch
```

常驻前台，复制任何一个文章链接就会自动抓取并入库（`Ctrl+C` 退出）。
只处理剪贴板里出现的 `http(s)://` 链接，剪贴板里有别的文字也能正确识别。

## 配置

`~/.config/bindbook/config.json`（不存在就用默认值）：

```json
{
  "output_dir": "/Users/you/Library/Mobile Documents/com~apple~CloudDocs/微信读书",
  "formats": ["md", "txt"],
  "keep_images": true,
  "max_image_width": 1400,
  "max_image_bytes": 10485760,
  "request_timeout": 20.0,
  "image_timeout": 15.0,
  "render_fallback": true,
  "render_timeout": 30.0,
  "render_headless": true
}
```

环境变量 `READER_HELPER_OUT` 可以临时改输出目录。

## 已知限制

- **知乎在当前网络下完全不可用**。抓取和浏览器渲染都返回 `403 / code 40362`
  （"请求存在异常"），这是 IP 级风控，不是浏览器指纹问题，换渲染器救不了。
  同类还有大量需要登录态的站点。
- **微博、小红书的主页/信息流**能渲染出内容，但它们是列表页而不是文章，
  抽出来的正文很零碎——本工具针对的是**单篇文章**。
- 微信公众号文章一般可以直接抓；遇到反爬会报 `HTTP 403`，多试一次或换个 UA。
- 图片单张上限 10 MB、宽度压到 1400 px，体积大多能降到原来的 1/5 左右。
  图片统一放在输出目录的 `images/` 里，Markdown 用相对路径引用，
  换到 Obsidian 之类的地方也能正常显示。
- 微信读书一次导入一本，批量导入需要手动多点几次。

## 开发

```bash
.venv/bin/python -m pytest tests -q
```

代码结构：

```
src/bindbook/
  cli.py        命令行入口
  pipeline.py   导入主流程
  net.py        抓取与编码识别
  render.py     浏览器渲染兜底（Playwright）
  article.py    正文抽取
  layout.py     HTML 清洗、分章、标题下沉、转 XHTML
  md.py         HTML → Markdown / 纯文本
  assets.py     图片下载、降采样、格式归一化
  epub.py       EPUB 打包（支持两级目录）
  store.py      文件命名、去重、manifest
  watch.py      剪贴板监听

  collection.py 目录页解析（分组、去重）
  wechat.py     公众号文章浏览器会话
  book.py       多篇合并成书
  collect.py    合集抓取流程与缓存
```
