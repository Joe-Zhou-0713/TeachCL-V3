# TeachCL 内部测试版

由 TeachCL 本地开发版同步的独立 Streamlit 应用，使用新版 adaptive feedback 设计。普通教学回复和反馈使用 GPT-6.2 Sol、Low reasoning 和 Medium verbosity，片段编码使用严格 JSON Schema。互动模式 P0–P7 由程序按精确阈值判定。被试结束后获得一次反馈，采用完整类别名称的六色环形图在有效片段达到六个时显示。

## Streamlit Community Cloud

1. 将本文件夹的内容上传到你的独立测试 GitHub 仓库根目录，包括 `prompts/`、`visualization/`（含 `chart_callouts.js`）、`ui.css`、`chat_input_shortcuts.html`、`requirements.txt` 和其他 Python 文件。
2. 在 Streamlit Community Cloud 创建新 app，选择测试仓库或分支，Main file path 填写 `app.py`。
3. 建议在 Advanced settings 中选择 Python 3.12。应用的 Secrets 中配置以下内容（实际密钥仅填入 Secrets）。

```toml
OPENAI_API_KEY = "你的课题组API密钥"
TEACHCL_MAX_TURNS = "50"
TEACHCL_PILOT_ACCESS_CODE = "课题组自定的访问码"
```

访问码为可选，组内测试可设置一个共享访问码。使用共享访问码时，将测试链接和访问码提供给指定测试者。完成新 app 部署后，使用它分配的 Streamlit URL。API key 须拥有 GPT-6.2 Sol 的调用权限。模型和推理参数集中维护在 `llm_client.py`，无需在 Secrets 里额外指定模型。

## 被试如何交互及交回数据

1. 打开 app，输入 Participant code，点击 Start conversation 开始对话。聊天框支持 Alt+Enter 换行，气泡保留被试录入的换行格式。
2. 完成 lesson plan 后点击 **Finish and view feedback**。
3. 看到反馈后，点击 **Download complete session (ZIP)**，将 ZIP 发给课题组。有效片段数不超过五个时只显示固定参与反馈，所以没有环形图。

ZIP 内含同名 XLSX、JSON、TXT，记录被试编号、会话编号、逐条对话及时间、每个贡献片段及其最终编码、研究日志、互动模式、反馈、图表统计和基础模型配置与提示词指纹。完成页面展示环形图和 Looking back / Looking ahead 双栏反馈，并提供 ZIP 下载。刷新页面会产生新的会话。浏览器中尚未下载的记录可能丢失，因此请在结束页面下载文件，再新建会话或关闭网页。每个浏览器会话的记录相互独立。

本版没有 SoSci 或 LMU PostgreSQL 的连接依赖。聊天、编码和反馈使用 OpenAI API，互动模式和图表比例由 Python 计算。测试数据通过下载 ZIP 交回研究团队。密钥和被试数据应保存在受控位置。

## 本地验证

```powershell
python -m pip install -r requirements.txt
python -m streamlit run app.py
python -m unittest discover -s tests -v
```

环境变量或 `.streamlit/secrets.toml` 中需配置 API 密钥。参考 `.streamlit/secrets.toml.example`。
