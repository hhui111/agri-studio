# 贡献指南 (Contributing)

感谢你对 **Agri Studio** 的关注与支持！欢迎通过 Issue 或 Pull Request 参与改进。

## 开发流程

1. Fork 本仓库并从 `main` 分支创建特性分支（如 `feat/xxx` 或 `fix/xxx`）。
2. 在本地虚拟环境中安装依赖并完成修改：
   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   ```
3. 为新增功能或缺陷修复补充对应的 `pytest` 测试用例。
4. 运行相关测试确保全部通过：
   ```bash
   pytest tests/<your_test>.py -v
   ```

## 提交前检查清单

- [ ] 代码中**不包含**任何真实 API Key、Token、手机号、邮箱、飞书群 ID、内网 IP 或个人本机路径。
- [ ] 未提交 `.env`、数据库文件（`.db`/`.sqlite`）、日志文件或大体积音视频测试产物。
- [ ] 新增环境变量已同步补充到 `.env.example` 与 `docs/USAGE_GUIDE.md`。
- [ ] Commit 信息遵循清晰的前缀约定（如 `feat:`、`fix:`、`docs:`、`refactor:`、`test:`）。
