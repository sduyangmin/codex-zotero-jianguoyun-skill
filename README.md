# codex-zotero-jianguoyun-skill

**一个面向 Codex 工作流的 Zotero Skill**，重点解决论文 PDF 下载后如何稳定进入 Zotero，并通过**坚果云 WebDAV**完成同步的问题。

> Forked from [shoei05/claude-code-zotero-skill](https://github.com/shoei05/claude-code-zotero-skill)。  

---

## 这个仓库解决什么问题

很多 Zotero 自动化方案只能做到：
- 创建条目
- 挂一个 PDF 链接
- 或者直接吃 Zotero 云存储配额

但实际科研工作流里，真正麻烦的是：
- PDF 要进 Zotero
- 附件不能只是 `linked_url`
- 还要能走你现有的**坚果云 WebDAV**同步链路
- 多端要能继续下载和打开 PDF

这个 skill 的默认策略就是：

1. 创建或复用 Zotero 父条目  
2. 下载 arXiv PDF  
3. 以 `imported_file` 形式创建 Zotero 子附件  
4. 把 PDF 实体写入坚果云 WebDAV 的 Zotero 同步目录  
5. 不再默认走 Zotero 云存储，也不再默认只挂 arXiv 链接

---

## 核心能力

### 1. Zotero 基础操作

- DOI 批量导入
- BibTeX/RIS 导入
- collection 列表和检索
- 条目搜索
- REST API 创建、更新、删除 metadata

### 2. PDF 自动入库

- 根据 arXiv ID 自动抓取 metadata
- 自动创建 `preprint` 父条目
- 自动附加 PDF

### 3. 坚果云 WebDAV 同步适配

这是这个 fork 的重点增强：

- 默认将 PDF 写入**坚果云 WebDAV**
- 默认生成 Zotero 可识别的 `imported_file`
- 默认服务于“Zotero + 坚果云”用户，而不是只做一个下载脚本

---

## 为什么要特意强调坚果云

因为很多用户不是缺“下载 PDF”这个动作，而是缺：

- **下载后怎么进 Zotero**
- **进了 Zotero 后怎么同步**
- **手机/平板为什么还是看不到 PDF**

这个仓库专门补的是这段断链：

`arXiv / 论文链接 -> PDF -> Zotero imported_file -> 坚果云 WebDAV -> Zotero 同步`

---

## 安装

### 方式 1：仓库安装

发布到 GitHub 后，可以直接克隆到 skill 目录：

```bash
git clone https://github.com/sduyangmin/codex-zotero-jianguoyun-skill.git ~/.codex/skills/zotero-jianguoyun
```

### 方式 2：skills.sh / skills CLI

如果 `skills.sh` 已收录该公开仓库，可以直接用：

```bash
npx skills add sduyangmin/codex-zotero-jianguoyun-skill
```
## 使用实例

```bash
  - 把这篇 arXiv 论文下载到 Zotero 的 Agentic skill collection 里
  - 把上面那几篇论文的 PDF 下载到 Zotero，并走坚果云同步
  - 搜索 2025 年以来和 SkillRL 类似的论文，然后把 PDF 放进我的 Zotero
  - 把这篇论文加入 Zotero，如果没有条目就自动创建
  - 把这几个 DOI 导入 Zotero，并放到 RLHF 这个 collection
  - 帮我把这篇 arXiv 论文下载到 Zotero，不要只挂链接，要能同步 PDF
  - 把这篇论文的 PDF 下载到 Zotero，手机端也要能看到
  - 把这个 BibTeX 导入 Zotero，并归档到 Agentic memory
  - 帮我检查这篇论文是否已经在 Zotero 里，没有的话就下载 PDF
  - 把这组论文批量加入 Zotero，并自动同步到坚果云
```
---

## 环境变量

### Zotero API

```bash
export ZOTERO_API_KEY="your_zotero_api_key"
export ZOTERO_USER_ID="your_zotero_user_id"
```

### 坚果云 WebDAV

推荐放到 `~/.zotero_env`：

```bash
export JIANGUOYUN_WEBDAV_URL="https://dav.jianguoyun.com/dav/"
export JIANGUOYUN_WEBDAV_USER="your_webdav_user"
export JIANGUOYUN_WEBDAV_PASSWORD="your_webdav_password"
```

然后在 shell 中加载：

```bash
source ~/.zotero_env
```

---

## 主要脚本

### 1. DOI / BibTeX 导入

```bash
bash scripts/zotero_import.sh --dois "10.1038/xxx,10.2196/yyy"
```

### 2. arXiv PDF 附加到 Zotero

默认模式就是**坚果云 WebDAV + imported_file**：

```bash
python3 scripts/zotero_attach_pdf.py \
  --arxiv "2512.17102" \
  --collection "Agentic skill"
```

如果父条目已经存在：

```bash
python3 scripts/zotero_attach_pdf.py \
  --arxiv "2512.17102" \
  --parent-item "ITEM_KEY"
```

只有在你明确需要时，才退回 `linked_url`：

```bash
python3 scripts/zotero_attach_pdf.py \
  --arxiv "2512.17102" \
  --parent-item "ITEM_KEY" \
  --target linked_url
```

---

## 默认行为

当用户表达“下载 PDF 到 Zotero”时，这个仓库约定的默认行为是：

- 创建或复用 Zotero 父条目
- 下载 PDF 实体文件
- 写入坚果云 WebDAV 的 Zotero 同步目录
- 在 Zotero 中保留 `imported_file` 附件

不会默认：

- 只创建 arXiv 链接附件
- 直接走 Zotero 云存储

---

## 适用人群

- 使用 Zotero 管理论文的研究者
- 已经在用坚果云同步 Zotero 附件的用户
- 希望在 Codex / Agent 工作流中自动处理论文入库的人

---

## 致谢与来源

- 上游仓库：[shoei05/claude-code-zotero-skill](https://github.com/shoei05/claude-code-zotero-skill)
- 当前仓库在其基础上增加：
  - 面向 Codex 的使用说明
  - arXiv PDF 自动附加脚本
  - 坚果云 WebDAV 默认同步策略
  - `imported_file` 附件路径而不是 `linked_url` 默认路径
