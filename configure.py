"""Interactive configuration runs in a local terminal only."""

from getpass import getpass

from mtm.settings import RUNTIME, Provider, check, save

if __name__ == "__main__":
    protocol = input("接口协议 (chat / responses / ollama / llama) [chat] ").strip() or "chat"
    url = input("API Base URL（例如 https://your-service/v1） ").strip()
    name = input("模型名称 ").strip()
    cfg = check(Provider(protocol=protocol, baseUrl=url, model=name, enabled=True))
    secret = getpass("API Key（本地免密服务可留空，重新配置将替换旧密钥） ").strip()
    save(RUNTIME / "credential.json", {"baseUrl": cfg.baseUrl, "key": secret})
    save(RUNTIME / "provider.json", cfg.model_copy(update={"enabled": False}).model_dump())
    print("已保存到本地 .runtime。请重启后在设置中启用 AI 解析。请勿分享 .runtime 目录。")
