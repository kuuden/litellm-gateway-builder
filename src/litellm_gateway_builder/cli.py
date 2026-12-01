from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
from pathlib import Path

import yaml

STARTER = """gateway:
  name: litellm-gateway
  port: 4000
  master_key_env: LITELLM_MASTER_KEY
  routing_strategy: simple-shuffle
  num_retries: 3
  cooldown_time: 300

providers:
  provider_a:
    protocol: anthropic
    api_base: https://api.provider-a.example.com
    api_key_env: PROVIDER_A_API_KEY

models:
  - name: example-model
    deployments:
      - provider: provider_a
        upstream_model: vendor/example-model
        order: 1
"""

def load(path):
    try:
        data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise ValueError(str(exc)) from exc
    if not isinstance(data, dict):
        raise ValueError("YAML root must be a mapping")
    return data

def validate(data):
    errors = []
    gateway = data.get("gateway", {})
    providers = data.get("providers", {})
    models = data.get("models", [])
    if not isinstance(gateway, dict):
        errors.append("'gateway' must be a mapping")
        gateway = {}
    if not isinstance(providers, dict) or not providers:
        errors.append("'providers' must be a non-empty mapping")
        providers = {}
    if not isinstance(models, list) or not models:
        errors.append("'models' must be a non-empty list")
        models = []
    port = gateway.get("port", 4000)
    if not isinstance(port, int) or not 1 <= port <= 65535:
        errors.append("'gateway.port' must be between 1 and 65535")
    for name, provider in providers.items():
        if not isinstance(provider, dict):
            errors.append(f"Provider {name!r} must be a mapping")
            continue
        if provider.get("protocol") not in ("anthropic", "openai"):
            errors.append(f"Provider {name!r}: protocol must be anthropic or openai")
        if not isinstance(provider.get("api_base"), str) or not provider["api_base"].strip():
            errors.append(f"Provider {name!r}: api_base is required")
        key_env = provider.get("api_key_env", "")
        if not isinstance(key_env, str) or not re.fullmatch(r"[A-Z_][A-Z0-9_]*", key_env):
            errors.append(f"Provider {name!r}: api_key_env must be an environment variable name")
    ids = set()
    for model in models:
        if not isinstance(model, dict) or not isinstance(model.get("name"), str):
            errors.append("Each model requires a name")
            continue
        deployments = model.get("deployments")
        if not isinstance(deployments, list) or not deployments:
            errors.append(f"Model {model['name']!r} requires deployments")
            continue
        for i, dep in enumerate(deployments, 1):
            if not isinstance(dep, dict):
                errors.append(f"Model {model['name']!r}: deployment #{i} must be a mapping")
                continue
            if dep.get("provider") not in providers:
                errors.append(f"Model {model['name']!r}: unknown provider {dep.get('provider')!r}")
            if not isinstance(dep.get("upstream_model"), str) or not dep["upstream_model"].strip():
                errors.append(f"Model {model['name']!r}: upstream_model is required")
            order = dep.get("order", i)
            if not isinstance(order, int) or order < 1:
                errors.append(f"Model {model['name']!r}: order must be a positive integer")
            did = dep.get("id") or f"{model['name']}-{dep.get('provider')}-{i}"
            if did in ids:
                errors.append(f"Duplicate deployment id: {did}")
            ids.add(did)
    return errors

def generate_config(data):
    models = []
    for model in data["models"]:
        for i, dep in enumerate(model["deployments"], 1):
            provider = data["providers"][dep["provider"]]
            did = dep.get("id") or f"{model['name']}-{dep['provider']}-{i}"
            models.append({
                "model_name": model["name"],
                "litellm_params": {
                    "model": f"{provider['protocol']}/{dep['upstream_model']}",
                    "api_base": provider["api_base"],
                    "api_key": f"os.environ/{provider['api_key_env']}",
                    "order": dep.get("order", i),
                },
                "model_info": {"id": did},
            })
    gateway = data.get("gateway", {})
    return yaml.safe_dump({
        "model_list": models,
        "router_settings": {
            "routing_strategy": gateway.get("routing_strategy", "simple-shuffle"),
            "num_retries": gateway.get("num_retries", 3),
            "cooldown_time": gateway.get("cooldown_time", 300),
        },
        "general_settings": {
            "master_key": f"os.environ/{gateway.get('master_key_env', 'LITELLM_MASTER_KEY')}"
        },
        "litellm_settings": {"drop_params": gateway.get("drop_params", True)},
    }, sort_keys=False)

def generate_compose(data):
    gateway = data.get("gateway", {})
    port = gateway.get("port", 4000)
    compose = {"services": {"litellm": {
        "image": gateway.get("image", "ghcr.io/berriai/litellm:main-stable"),
        "container_name": gateway.get("name", "litellm-gateway"),
        "restart": "unless-stopped",
        "ports": [f"127.0.0.1:{port}:{port}"],
        "env_file": [".env"],
        "volumes": ["./config.yaml:/app/config.yaml:ro"],
        "command": ["--config", "/app/config.yaml", "--host", "0.0.0.0", "--port", str(port)],
    }}}
    return yaml.safe_dump(compose, sort_keys=False)

def write(path, content, force):
    path = Path(path)
    if path.exists() and not force:
        raise ValueError(f"Refusing to overwrite {path}; use --force")
    path.write_text(content, encoding="utf-8")

def main():
    parser = argparse.ArgumentParser(prog="litellm-gateway")
    sub = parser.add_subparsers(dest="cmd", required=True)
    init = sub.add_parser("init")
    init.add_argument("-d", "--directory", default=".")
    init.add_argument("--force", action="store_true")
    val = sub.add_parser("validate")
    val.add_argument("-c", "--config", default="gateway.yaml")
    gen = sub.add_parser("generate")
    gen.add_argument("-c", "--config", default="gateway.yaml")
    gen.add_argument("-o", "--output-dir", default=".")
    gen.add_argument("--force", action="store_true")
    for cmd in ("up", "down", "status", "logs"):
        p = sub.add_parser(cmd)
        p.add_argument("-d", "--directory", default=".")
        if cmd == "logs":
            p.add_argument("-f", "--follow", action="store_true")
            p.add_argument("--tail", type=int, default=100)
    args = parser.parse_args()
    try:
        if args.cmd == "init":
            target = Path(args.directory)
            target.mkdir(parents=True, exist_ok=True)
            write(target / "gateway.yaml", STARTER, args.force)
            print(f"Created {target / 'gateway.yaml'}")
            return
        if args.cmd == "validate":
            data = load(args.config)
            errors = validate(data)
            if errors:
                raise ValueError("\n".join(errors))
            print("Configuration is valid.")
            return
        if args.cmd == "generate":
            data = load(args.config)
            errors = validate(data)
            if errors:
                raise ValueError("\n".join(errors))
            out = Path(args.output_dir)
            out.mkdir(parents=True, exist_ok=True)
            env = ["LITELLM_MASTER_KEY=replace-with-a-long-random-secret", ""]
            for name, provider in data["providers"].items():
                env += [f"# {name}", f"{provider['api_key_env']}=replace-with-your-api-key", ""]
            write(out / "config.yaml", generate_config(data), args.force)
            write(out / "docker-compose.yml", generate_compose(data), args.force)
            write(out / ".env.example", "\n".join(env), args.force)
            print(f"Generated LiteLLM config, Compose file and env example in {out}")
            return
        if not shutil.which("docker"):
            raise ValueError("Docker CLI was not found in PATH")
        commands = {
            "up": ["up", "-d"],
            "down": ["down"],
            "status": ["ps"],
            "logs": ["logs", "--tail", str(args.tail)] + (["-f"] if args.follow else []) + ["litellm"],
        }
        if args.cmd == "up":
            for required in ("config.yaml", "docker-compose.yml", ".env"):
                if not (Path(args.directory) / required).exists():
                    raise ValueError(f"Missing {required}; generate config and create .env first")
        raise SystemExit(subprocess.run(["docker", "compose", *commands[args.cmd]], cwd=args.directory).returncode)
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)

if __name__ == "__main__":
    main()
