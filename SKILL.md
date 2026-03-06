---
name: zotero-jianguoyun
description: Use when importing papers into Zotero, especially when PDFs should be downloaded into Zotero and synced through Jianguoyun WebDAV instead of Zotero cloud storage or plain links.
---

# Zotero 坚果云同步 Skill

## 概述

这是一个基于 Zotero 的文献管理 skill，重点增强了 **PDF 下载进 Zotero** 和 **坚果云 WebDAV 同步** 两个环节。

与只创建 metadata 或 `linked_url` 的方案不同，这个 skill 默认会：

- 创建或复用 Zotero 父条目
- 下载论文 PDF
- 创建 `imported_file` 附件
- 把实体 PDF 写入坚果云 WebDAV 的 Zotero 同步目录

## 什么时候用

- 你要把论文导入 Zotero
- 你不希望 PDF 只挂一个链接
- 你在用坚果云同步 Zotero 附件
- 你希望 Codex/Agent 直接完成 `论文 -> PDF -> Zotero -> 同步`

## 主要能力

- DOI 批量导入
- BibTeX/RIS 导入
- collection 搜索与管理
- arXiv metadata 抓取
- PDF 附件自动入库
- 坚果云 WebDAV 同步适配

## 默认策略

当用户说“下载 PDF 到 Zotero”时，默认按下面的链路执行：

1. 识别或创建 Zotero 父条目
2. 下载 PDF
3. 创建 `imported_file` 子附件
4. 写入坚果云 WebDAV
5. 保持 Zotero 可同步状态

默认不做：

- 只创建 `linked_url`
- 默认走 Zotero 云存储

## 环境变量

需要：

- `ZOTERO_API_KEY`
- `ZOTERO_USER_ID`
- `JIANGUOYUN_WEBDAV_URL`
- `JIANGUOYUN_WEBDAV_USER`
- `JIANGUOYUN_WEBDAV_PASSWORD`

推荐把坚果云相关变量放在 `~/.zotero_env`。

## 关键脚本

- `scripts/zotero_import.sh`
- `scripts/zotero_attach_pdf.py`
- `scripts/zotero_attach_pdf.sh`

## 来源说明

本 skill 基于上游仓库 fork 并扩展：

- 上游：`shoei05/claude-code-zotero-skill`
- 当前增强点：Codex 工作流、坚果云 WebDAV、PDF 同步链路
