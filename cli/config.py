from os import getenv

CLI_CONFIG = {
    # Announcements
    "announcements_url": "https://api.tauric.ai/v1/announcements",
    "announcements_timeout": 1.0,
    "announcements_fallback": "[cyan]For more information, please visit[/cyan] [link=https://github.com/TauricResearch]https://github.com/TauricResearch[/link]",
}


def dashboard_llm_config(host: str) -> dict:
    """Resolve the model settings selected by the dashboard's host switch."""
    from tradingagents.default_config import build_default_config

    config = build_default_config()
    if host == "colab":
        config.update(
            llm_host=host,
            llm_provider="colab",
            quick_think_llm=getenv("COLAB_QUICK_THINK_LLM") or "qwen3:8b",
            deep_think_llm=getenv("COLAB_DEEP_THINK_LLM") or "deepseek-r1:14b",
            backend_url=getenv("COLAB_LLM_URL") or getenv("TRADINGAGENTS_LLM_BACKEND_URL"),
        )
    elif host == "local":
        config.update(
            llm_host=host,
            llm_provider="ollama",
            quick_think_llm=getenv("LOCAL_QUICK_THINK_LLM")
            or getenv("TRADINGAGENTS_QUICK_THINK_LLM")
            or "qwen2.5-coder:1.5b",
            deep_think_llm=getenv("LOCAL_DEEP_THINK_LLM")
            or getenv("TRADINGAGENTS_DEEP_THINK_LLM")
            or "qwen2.5-coder:7b",
            backend_url=getenv("LOCAL_LLM_URL")
            or getenv("OLLAMA_BASE_URL")
            or "http://localhost:11434/v1",
        )
    return config
