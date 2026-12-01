# LiteLLM Gateway Builder

Build and operate a LiteLLM gateway from one declarative YAML file.

The CLI generates LiteLLM `config.yaml`, `docker-compose.yml`, and `.env.example` from `gateway.yaml`. API key values stay in `.env`; YAML only contains environment variable names.

## Requirements

- Python 3.10+
- Docker Engine/Desktop with Docker Compose plugin

## Quick start

```bash
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\Activate.ps1
pip install -e .

litellm-gateway init -d my-gateway
cd my-gateway
# Edit gateway.yaml with your providers, URLs and model names
litellm-gateway validate -c gateway.yaml
litellm-gateway generate -c gateway.yaml
cp .env.example .env
# Edit .env and add real credentials
litellm-gateway up
```

## Input YAML example

```yaml
gateway:
  name: my-litellm-gateway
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
  provider_b:
    protocol: openai
    api_base: https://api.provider-b.example.com/v1
    api_key_env: PROVIDER_B_API_KEY

models:
  - name: glm-5.4
    deployments:
      - provider: provider_a
        upstream_model: glm-5.4
        order: 1
      - provider: provider_b
        upstream_model: vendor/glm-5.4
        order: 2
```

## Generated LiteLLM config excerpt

```yaml
model_list:
  - model_name: glm-5.4
    litellm_params:
      model: anthropic/glm-5.4
      api_base: https://api.provider-a.example.com
      api_key: os.environ/PROVIDER_A_API_KEY
      order: 1
  - model_name: glm-5.4
    litellm_params:
      model: openai/vendor/glm-5.4
      api_base: https://api.provider-b.example.com/v1
      api_key: os.environ/PROVIDER_B_API_KEY
      order: 2
```

## Commands

| Command | Purpose |
|---|---|
| `litellm-gateway init -d DIR` | Create starter YAML |
| `litellm-gateway validate -c FILE` | Validate input |
| `litellm-gateway generate -c FILE` | Generate LiteLLM and Compose files |
| `litellm-gateway up` | Start gateway |
| `litellm-gateway down` | Stop gateway |
| `litellm-gateway status` | Show service status |
| `litellm-gateway logs -f` | Follow logs |

The generated Compose file binds to localhost by default. Configure TLS, authentication and network controls before exposing a gateway beyond the local machine.

## Notes

- Provider protocol must match the upstream API. Supported values: `anthropic`, `openai`.
- `upstream_model` must be the exact model identifier expected by that provider.
- Routing, retries and cooldown behavior are implemented by LiteLLM; this tool generates the configuration.
- The tool does not validate provider credentials or guarantee endpoint compatibility.
- Never commit `.env` or paste production API keys into issues.

## Development

```bash
pip install -e ".[dev]"
pytest
```

MIT License.
