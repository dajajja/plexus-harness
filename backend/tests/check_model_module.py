# -*- coding: utf-8 -*-
"""check_model_module.py —— 模型模块（配置 / 环境切换 / 插件）回归。"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from plexus.kernel import Kernel
from plexus.model import ModelPlugin, ModelSettings, ModelSettingsError
from plexus.model.settings import normalize_openai_base, read_env_file


def main() -> None:
    original = {k: os.environ.get(k) for k in (
        "DEEPSEEK_API_KEY", "OPENAI_API_KEY", "OPENAI_BASE_URL",
        "OLLAMA_BASE_URL", "PLEXUS_MODEL",
    )}
    try:
        with tempfile.TemporaryDirectory() as tmp:
            env_path = Path(tmp) / ".env"
            cfg_path = Path(tmp) / "model_config.json"
            env_path.write_text(
                "DEEPSEEK_API_KEY=sk-old-key-123456\nOTHER=keep\n",
                encoding="utf-8",
            )

            assert normalize_openai_base("https://api.deepseek.com") == (
                "https://api.deepseek.com/v1"
            )
            assert normalize_openai_base("https://x.test/v2/") == "https://x.test/v2"
            assert normalize_openai_base("") == "https://api.deepseek.com/v1"
            assert read_env_file(env_path)["OTHER"] == "keep"

            settings = ModelSettings(config_path=cfg_path, env_path=env_path)
            cfg = settings.save(
                {
                    "provider": "openai",
                    "openai_base_url": "http://127.0.0.1:7863",
                    "openai_models": ["m1", "m2"],
                    "openai_api_key": "sk-should-not-persist",
                },
                api_key="sk-new-key-abcdef",
            )
            assert cfg["openai_base_url"] == "http://127.0.0.1:7863"
            assert cfg["openai_models"] == ["m1", "m2"]
            raw = json.loads(cfg_path.read_text(encoding="utf-8"))
            assert "openai_api_key" not in raw
            assert "sk-should-not-persist" not in cfg_path.read_text(encoding="utf-8")
            assert os.environ["OPENAI_BASE_URL"] == "http://127.0.0.1:7863/v1"
            assert os.environ["PLEXUS_MODEL"] == "m1"
            assert os.environ["DEEPSEEK_API_KEY"] == "sk-new-key-abcdef"

            public = settings.public_config()
            assert public["provider"] == "openai"
            assert public["openai_models"] == ["m1", "m2"]
            assert "***" in public["openai_api_key_masked"]
            assert "sk-new-key-abcdef" not in json.dumps(public)
            assert settings.list_models() == {
                "models": ["m1", "m2"], "default": "m1",
            }

            # 切到 Ollama：清 key、设置 OLLAMA_BASE_URL
            settings.save(
                {
                    "provider": "ollama",
                    "ollama_base_url": "http://localhost:11434",
                    "ollama_model": "qwen2.5:7b",
                    "openai_base_url": "http://127.0.0.1:7863",
                    "openai_models": ["m1"],
                }
            )
            assert settings.is_ollama_mode()
            assert "DEEPSEEK_API_KEY" not in os.environ
            assert os.environ["PLEXUS_MODEL"] == "qwen2.5:7b"
            assert settings.build_llm().__class__.__name__ == "ChatOllama"

            # 切回云端：key 从 .env 自动回读，不需要重新填
            settings.save(
                {
                    "provider": "openai",
                    "openai_base_url": "http://127.0.0.1:7863",
                    "openai_models": ["m1"],
                }
            )
            assert not settings.is_ollama_mode()
            assert os.environ["DEEPSEEK_API_KEY"] == "sk-new-key-abcdef"
            assert settings.build_llm("m1").__class__.__name__ == "ChatOpenAI"

            # .env 热加载：运行中改 key，不用重启
            env_path.write_text(
                "DEEPSEEK_API_KEY=sk-hot-reload-999\n", encoding="utf-8"
            )
            assert settings.reload_env_key_if_changed() is True
            assert os.environ["DEEPSEEK_API_KEY"] == "sk-hot-reload-999"
            assert settings.reload_env_key_if_changed() is False

            try:
                settings.probe_models("unknown")
            except ModelSettingsError as exc:
                assert "provider" in str(exc)
            else:
                raise AssertionError("未知 provider 应报错")

            # 插件生命周期：start 时应用内核配置
            async def plugin_check() -> None:
                plugin_settings = ModelSettings(
                    config_path=Path(tmp) / "plugin_config.json",
                    env_path=Path(tmp) / "plugin.env",
                )
                kernel = Kernel()
                kernel.register(
                    ModelPlugin(plugin_settings),
                    config={
                        "provider": "openai",
                        "openai_base_url": "http://127.0.0.1:7863/v1",
                        "openai_models": ["plugin-model"],
                    },
                )
                kernel.grant("model.access")
                await kernel.bootstrap()
                assert kernel.started == ["model"]
                assert os.environ["PLEXUS_MODEL"] == "plugin-model"
                snapshot = kernel.resolve("model").snapshot()
                assert snapshot["provider"] == "openai"
                assert snapshot["model"] == "plugin-model"
                await kernel.shutdown()

            asyncio.run(plugin_check())
    finally:
        for key, value in original.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    print("ALL PASS")


if __name__ == "__main__":
    main()
