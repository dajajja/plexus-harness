# -*- coding: utf-8 -*-
"""模型接入配置与运行时构建。

这里收拢了原先散落在 api/app.py 里的模型相关逻辑：
  - 读取 / 保存 model_config.json（不落 API key）
  - 把 API key 写进 backend/.env，并支持运行中热加载
  - 根据 provider 切换 Ollama / OpenAI 兼容环境变量
  - 构建 LangChain BaseChatModel、探测远端模型列表

api/app.py 只保留 HTTP 适配，不再自己实现模型配置。
"""
from __future__ import annotations

import json
import os
import re
import threading
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional


DEFAULT_OLLAMA_BASE = "http://localhost:11434"
DEFAULT_OPENAI_BASE = "https://api.deepseek.com/v1"
DEFAULT_OPENAI_MODEL = "deepseek-chat"
DEFAULT_ANTHROPIC_BASE = "https://api.anthropic.com"
DEFAULT_ANTHROPIC_MODEL = "claude-sonnet-4-5"

_KEY_VARS = ("DEEPSEEK_API_KEY", "OPENAI_API_KEY", "ANTHROPIC_API_KEY")
_CONFIG_KEYS = (
    "provider",
    "ollama_base_url",
    "ollama_model",
    "openai_base_url",
    "openai_models",
    "anthropic_base_url",
    "anthropic_models",
)


class ModelSettingsError(RuntimeError):
    """模型配置 / 探测失败。server 层会转成 HTTP 502。"""


def read_env_file(path: str | Path) -> Dict[str, str]:
    """读取 .env 键值对；文件不存在时返回空字典。"""
    env_path = Path(path)
    if not env_path.exists():
        return {}
    values: Dict[str, str] = {}
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def normalize_openai_base(url: str) -> str:
    """规范化 OpenAI 兼容 Base URL：去尾斜杠，缺少版本号时补 /v1。"""
    url = (url or "").strip().rstrip("/")
    if not url:
        return DEFAULT_OPENAI_BASE
    if re.search(r"/v\d+$", url):
        return url
    return url + "/v1"


def normalize_anthropic_models_url(url: str) -> str:
    """规范化 Anthropic 模型列表 URL：官方是 {base}/v1/models。"""
    url = (url or "").strip().rstrip("/")
    if not url:
        return DEFAULT_ANTHROPIC_BASE + "/v1/models"
    if re.search(r"/v\d+$", url):
        return url + "/models"
    return url + "/v1/models"


def mask_api_key(key: str) -> str:
    if not key:
        return ""
    return key[:6] + "***" + key[-4:] if len(key) > 12 else "***"


class ModelSettings:
    """模型接入配置的唯一读写入口。"""

    def __init__(
        self,
        config_path: str | Path | None = None,
        env_path: str | Path | None = None,
    ) -> None:
        backend_dir = Path(__file__).resolve().parent.parent.parent
        self.config_path = Path(
            config_path
            or os.getenv("PLEXUS_MODEL_CONFIG")
            or backend_dir / "model_config.json"
        )
        self.env_path = Path(
            env_path or os.getenv("PLEXUS_ENV_FILE") or backend_dir / ".env"
        )
        self._env_mtime: Optional[int] = None
        self._lock = threading.RLock()

    # ------------------------------------------------------------------ #
    # 配置读写
    # ------------------------------------------------------------------ #
    def load(self) -> Dict[str, Any]:
        """读取 model_config.json；坏文件按空配置处理。"""
        with self._lock:
            if not self.config_path.exists():
                return {}
            try:
                data = json.loads(self.config_path.read_text(encoding="utf-8"))
            except Exception:  # noqa: BLE001
                return {}
            return data if isinstance(data, dict) else {}

    def _clean_config(self, cfg: Dict[str, Any]) -> Dict[str, Any]:
        """只保留非敏感、已知字段，并做基本归一化。"""
        provider = str(cfg.get("provider") or "openai").lower()
        if provider not in ("ollama", "openai", "anthropic"):
            provider = "openai"
        openai_models = [
            str(m).strip()
            for m in (cfg.get("openai_models") or [])
            if str(m).strip()
        ]
        if not openai_models and str(cfg.get("openai_model") or "").strip():
            openai_models = [str(cfg["openai_model"]).strip()]
        anthropic_models = [
            str(m).strip()
            for m in (cfg.get("anthropic_models") or [])
            if str(m).strip()
        ]
        if not anthropic_models and str(cfg.get("anthropic_model") or "").strip():
            anthropic_models = [str(cfg["anthropic_model"]).strip()]
        return {
            "provider": provider,
            "ollama_base_url": str(
                cfg.get("ollama_base_url") or DEFAULT_OLLAMA_BASE
            ).strip(),
            "ollama_model": (str(cfg.get("ollama_model")).strip()
                             if cfg.get("ollama_model") else None),
            "openai_base_url": str(
                cfg.get("openai_base_url") or DEFAULT_OPENAI_BASE
            ).strip(),
            "openai_models": openai_models,
            "anthropic_base_url": str(
                cfg.get("anthropic_base_url") or DEFAULT_ANTHROPIC_BASE
            ).strip(),
            "anthropic_models": anthropic_models,
        }

    def save(self, cfg: Dict[str, Any], api_key: str = "") -> Dict[str, Any]:
        """保存非敏感配置；api_key 非空时单独写 .env。返回清洗后的配置。"""
        clean = self._clean_config(cfg)
        key = (api_key or "").strip()
        if key and "***" not in key:
            self.save_env_key(key, provider=clean["provider"])
        with self._lock:
            self.config_path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.config_path.with_suffix(self.config_path.suffix + ".tmp")
            tmp.write_text(
                json.dumps(clean, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            os.replace(tmp, self.config_path)
        self.apply(clean)
        return clean

    def save_env_key(self, key_value: str, provider: Optional[str] = None) -> None:
        """把 API key 写进 .env（已在 .gitignore），不落到 model_config.json。

        按 provider 选择环境变量：openai 兼容沿用 DEEPSEEK_API_KEY（历史约定），
        anthropic 用 ANTHROPIC_API_KEY。只替换对应变量的行，另一家的 key 不动。
        """
        key_value = key_value.strip()
        if not key_value:
            return
        if not provider:
            # 未显式给 provider 时（旧调用方），按当前已保存的配置判断
            provider = str(self.load().get("provider") or "openai").lower()
        if provider == "anthropic":
            env_var = "ANTHROPIC_API_KEY"
        else:
            # OpenAI 兼容历史上一直写 DEEPSEEK_API_KEY，保持兼容
            env_var = "DEEPSEEK_API_KEY"
        with self._lock:
            lines: List[str] = []
            if self.env_path.exists():
                lines = self.env_path.read_text(encoding="utf-8").splitlines()
            lines = [
                line for line in lines
                if not line.strip().startswith(f"{env_var}=")
            ]
            lines.append(f"{env_var}={key_value}")
            self.env_path.parent.mkdir(parents=True, exist_ok=True)
            self.env_path.write_text(
                "\n".join(lines) + "\n", encoding="utf-8"
            )
            os.environ[env_var] = key_value

    # ------------------------------------------------------------------ #
    # 运行时环境
    # ------------------------------------------------------------------ #
    def apply(self, cfg: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """把配置写进 os.environ，让模型工厂按 provider 自动切换。

        cfg 为空时什么都不做：全新安装没有 model_config.json 时，
        不能强行把环境切成 Ollama，否则 .env 里的云端配置会被覆盖。
        """
        cfg = self.load() if cfg is None else cfg
        if not cfg:
            return {}
        clean = self._clean_config(cfg)
        provider = clean["provider"]
        if provider == "ollama":
            os.environ["OLLAMA_BASE_URL"] = clean["ollama_base_url"]
            # 切到本地：清掉云端 key，否则 is_ollama_mode() 会误判
            for key in _KEY_VARS:
                os.environ.pop(key, None)
            if clean.get("ollama_model"):
                os.environ["PLEXUS_MODEL"] = clean["ollama_model"]
            return clean

        if provider == "anthropic":
            os.environ["ANTHROPIC_BASE_URL"] = clean["anthropic_base_url"]
            # key 不存 model_config.json：优先进程环境，缺失时回读 .env。
            if not os.getenv("ANTHROPIC_API_KEY"):
                key = read_env_file(self.env_path).get("ANTHROPIC_API_KEY")
                if key:
                    os.environ["ANTHROPIC_API_KEY"] = key
            models = clean.get("anthropic_models") or []
            os.environ["PLEXUS_MODEL"] = (
                models[0] if models else DEFAULT_ANTHROPIC_MODEL
            )
            os.environ.pop("OLLAMA_BASE_URL", None)
            return clean

        os.environ["OPENAI_BASE_URL"] = normalize_openai_base(
            clean["openai_base_url"]
        )
        # key 不存 model_config.json：优先进程环境，缺失时回读 .env。
        # 从 Ollama 切回云端时进程环境里的 key 已被清掉，这里必须补回来。
        if not (os.getenv("DEEPSEEK_API_KEY") or os.getenv("OPENAI_API_KEY")):
            key = (
                read_env_file(self.env_path).get("DEEPSEEK_API_KEY")
                or read_env_file(self.env_path).get("OPENAI_API_KEY")
            )
            if key:
                os.environ["DEEPSEEK_API_KEY"] = key
        models = clean.get("openai_models") or []
        os.environ["PLEXUS_MODEL"] = models[0] if models else DEFAULT_OPENAI_MODEL
        os.environ.pop("OLLAMA_BASE_URL", None)
        return clean

    def reload_env_key_if_changed(self) -> bool:
        """检测 .env mtime，变了就把新 key 读进进程环境。

        - 只同步 key，不同步 base_url / model：设置页保存的配置优先；
        - Ollama 模式下不把 key 塞回去，否则会被误判成云端。
        返回是否真的更新了 key。
        """
        try:
            mtime = self.env_path.stat().st_mtime_ns
        except OSError:
            return False
        if self._env_mtime == mtime:
            return False
        self._env_mtime = mtime
        if (self.load().get("provider") or "").lower() == "ollama":
            return False
        values = read_env_file(self.env_path)
        if (self.load().get("provider") or "").lower() == "anthropic":
            key = values.get("ANTHROPIC_API_KEY")
            if not key:
                return False
            os.environ["ANTHROPIC_API_KEY"] = key
            return True
        key = values.get("DEEPSEEK_API_KEY") or values.get("OPENAI_API_KEY")
        if not key:
            return False
        os.environ["DEEPSEEK_API_KEY"] = key
        return True

    def is_ollama_mode(self) -> bool:
        """有 OLLAMA_BASE_URL 且没配云端 API key 时走本地 Ollama。"""
        return bool(os.getenv("OLLAMA_BASE_URL")) and not (
            os.getenv("DEEPSEEK_API_KEY") or os.getenv("OPENAI_API_KEY")
        )

    def has_api_key(self) -> bool:
        if self.is_ollama_mode():
            return True
        return bool(os.getenv("DEEPSEEK_API_KEY") or os.getenv("OPENAI_API_KEY"))

    def active_model(self) -> str:
        return os.getenv("PLEXUS_MODEL", DEFAULT_OPENAI_MODEL)

    # ------------------------------------------------------------------ #
    # 对外快照 / 模型工厂 / 探测
    # ------------------------------------------------------------------ #
    def public_config(self) -> Dict[str, Any]:
        """返回设置页需要的配置，api_key 只回掩码。"""
        cfg = self.load()
        provider = cfg.get("provider") or (
            "ollama" if self.is_ollama_mode() else "openai"
        )
        if provider == "anthropic":
            key = (
                cfg.get("anthropic_api_key")
                or os.getenv("ANTHROPIC_API_KEY")
                or ""
            )
            models = list(cfg.get("anthropic_models") or [])
            if not models:
                legacy = cfg.get("anthropic_model") or self.active_model()
                models = [legacy] if legacy else []
        else:
            key = (
                cfg.get("openai_api_key")
                or os.getenv("DEEPSEEK_API_KEY")
                or os.getenv("OPENAI_API_KEY")
                or ""
            )
            models = list(cfg.get("openai_models") or [])
            if not models:
                legacy = cfg.get("openai_model") or self.active_model()
                models = [legacy] if legacy else []
        return {
            "provider": provider,
            "ollama_base_url": cfg.get("ollama_base_url")
            or os.getenv("OLLAMA_BASE_URL", DEFAULT_OLLAMA_BASE),
            "ollama_model": cfg.get("ollama_model") or self.active_model(),
            "openai_base_url": cfg.get("openai_base_url")
            or os.getenv("OPENAI_BASE_URL", DEFAULT_OPENAI_BASE),
            "openai_api_key_masked": mask_api_key(key),
            "openai_models": models,
            "anthropic_base_url": cfg.get("anthropic_base_url")
            or os.getenv("ANTHROPIC_BASE_URL", DEFAULT_ANTHROPIC_BASE),
            "anthropic_api_key_masked": mask_api_key(
                os.getenv("ANTHROPIC_API_KEY") or ""
            ),
            "anthropic_models": list(cfg.get("anthropic_models") or []),
        }

    def status(self) -> Dict[str, Any]:
        """模型模块的运行状态（/api/kernel/status 用）。"""
        cfg = self.load()
        provider = cfg.get("provider") or (
            "ollama" if self.is_ollama_mode() else "openai"
        )
        if provider == "anthropic":
            models = list(cfg.get("anthropic_models") or [])
        else:
            models = list(cfg.get("openai_models") or [])
        if not models:
            models = [self.active_model()]
        return {
            "provider": provider,
            "mode": "ollama" if self.is_ollama_mode() else provider,
            "model": self.active_model(),
            "models": models,
            "has_api_key": self.has_api_key(),
            "config_file": str(self.config_path),
        }

    def build_llm(self, model_override: str | None = None):
        """根据当前 provider 构建 BaseChatModel。"""
        model = (model_override or "").strip() or self.active_model()
        if self.is_ollama_mode():
            from .adapters import ollama

            return ollama(
                model=model,
                base_url=os.getenv("OLLAMA_BASE_URL", DEFAULT_OLLAMA_BASE),
            )

        if (self.load().get("provider") or "").lower() == "anthropic":
            from .adapters import anthropic_compatible

            return anthropic_compatible(
                model=model,
                api_key=os.getenv("ANTHROPIC_API_KEY"),
                base_url=(
                    self.load().get("anthropic_base_url")
                    or os.getenv("ANTHROPIC_BASE_URL")
                    or DEFAULT_ANTHROPIC_BASE
                ),
            )

        from .adapters import openai_compatible

        base_url = os.getenv("OPENAI_BASE_URL") or DEFAULT_OPENAI_BASE
        api_key = os.getenv("DEEPSEEK_API_KEY") or os.getenv("OPENAI_API_KEY")
        return openai_compatible(
            model=model, api_key=api_key, base_url=base_url
        )

    def list_models(self) -> Dict[str, Any]:
        """列出前端可选模型（Ollama 只保留带 tools 能力的）。"""
        if self.is_ollama_mode():
            base = (
                os.getenv("OLLAMA_BASE_URL") or DEFAULT_OLLAMA_BASE
            ).rstrip("/")
            try:
                with urllib.request.urlopen(f"{base}/api/tags", timeout=5) as resp:
                    tags = json.load(resp)
            except Exception as exc:  # noqa: BLE001
                raise ModelSettingsError(
                    f"无法连接 Ollama（{base}）：{exc}"
                ) from exc
            models = [
                m["name"] for m in tags.get("models", [])
                if "tools" in (m.get("capabilities") or [])
            ]
            return {"models": models, "default": self.active_model()}

        configured = self.active_model()
        if (self.load().get("provider") or "").lower() == "anthropic":
            models = list(self.load().get("anthropic_models") or [])
        else:
            models = list(self.load().get("openai_models") or [])
        if not models:
            models = [configured]
        return {"models": models, "default": configured}

    def probe_models(
        self,
        provider: str,
        *,
        ollama_base_url: Optional[str] = None,
        openai_base_url: Optional[str] = None,
        openai_api_key: Optional[str] = None,
        anthropic_base_url: Optional[str] = None,
        anthropic_api_key: Optional[str] = None,
    ) -> Dict[str, Any]:
        """用表单里可能还没保存的凭据探测远端模型列表。"""
        provider = (provider or "ollama").lower()
        if provider not in ("ollama", "openai", "anthropic"):
            raise ModelSettingsError(f"不支持的 provider：{provider}")
        try:
            if provider == "ollama":
                base = (
                    ollama_base_url
                    or os.getenv("OLLAMA_BASE_URL")
                    or DEFAULT_OLLAMA_BASE
                ).rstrip("/")
                with urllib.request.urlopen(f"{base}/api/tags", timeout=5) as resp:
                    tags = json.load(resp)
                models = [
                    m.get("name") for m in tags.get("models", [])
                    if m.get("name")
                ]
                return {"models": models, "source": base}

            if provider == "anthropic":
                base = (
                    anthropic_base_url
                    or self.load().get("anthropic_base_url")
                    or os.getenv("ANTHROPIC_BASE_URL")
                    or DEFAULT_ANTHROPIC_BASE
                )
                api_key = (anthropic_api_key or "").strip()
                if not api_key or "***" in api_key:
                    api_key = os.getenv("ANTHROPIC_API_KEY") or ""
                url = normalize_anthropic_models_url(base)
                headers = {"anthropic-version": "2023-06-01"}
                if api_key:
                    headers["x-api-key"] = api_key
                req = urllib.request.Request(url, headers=headers)
                with urllib.request.urlopen(req, timeout=8) as resp:
                    data = json.load(resp)
                models = [
                    m.get("id") for m in data.get("data", []) if m.get("id")
                ]
                return {"models": models, "source": base}

            raw_base = (
                openai_base_url
                or os.getenv("OPENAI_BASE_URL")
                or DEFAULT_OPENAI_BASE
            )
            base = normalize_openai_base(raw_base)
            api_key = (openai_api_key or "").strip()
            if not api_key or "***" in api_key:
                api_key = (
                    os.getenv("DEEPSEEK_API_KEY")
                    or os.getenv("OPENAI_API_KEY")
                    or ""
                )
            req = urllib.request.Request(
                f"{base}/models",
                headers={"Authorization": f"Bearer {api_key}"} if api_key else {},
            )
            with urllib.request.urlopen(req, timeout=8) as resp:
                data = json.load(resp)
            models = [
                m.get("id") for m in data.get("data", []) if m.get("id")
            ]
            return {"models": models, "source": base}

        except ModelSettingsError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise ModelSettingsError(f"探测模型列表失败：{exc}") from exc


__all__ = [
    "ModelSettings",
    "ModelSettingsError",
    "DEFAULT_OLLAMA_BASE",
    "DEFAULT_OPENAI_BASE",
    "DEFAULT_OPENAI_MODEL",
    "DEFAULT_ANTHROPIC_BASE",
    "DEFAULT_ANTHROPIC_MODEL",
    "read_env_file",
    "normalize_openai_base",
    "normalize_anthropic_models_url",
    "mask_api_key",
]
