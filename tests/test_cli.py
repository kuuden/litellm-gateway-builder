import yaml

from litellm_gateway_builder.cli import generate_config, validate

SAMPLE = {
    "gateway": {"port": 4000, "master_key_env": "LITELLM_MASTER_KEY"},
    "providers": {
        "a": {"protocol": "anthropic", "api_base": "https://a.example.com", "api_key_env": "A_KEY"},
        "b": {"protocol": "openai", "api_base": "https://b.example.com/v1", "api_key_env": "B_KEY"},
    },
    "models": [{
        "name": "example",
        "deployments": [
            {"provider": "a", "upstream_model": "model-a", "order": 1},
            {"provider": "b", "upstream_model": "model-b", "order": 2},
        ],
    }],
}

def test_valid_config():
    assert validate(SAMPLE) == []

def test_unknown_provider_rejected():
    broken = {**SAMPLE, "models": [{"name": "x", "deployments": [{"provider": "missing", "upstream_model": "x"}]}]}
    assert any("unknown provider" in e for e in validate(broken))

def test_multiple_deployments_generated():
    config = yaml.safe_load(generate_config(SAMPLE))
    assert len(config["model_list"]) == 2
    assert config["model_list"][0]["litellm_params"]["api_key"] == "os.environ/A_KEY"
