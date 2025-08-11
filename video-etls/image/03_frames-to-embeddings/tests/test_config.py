from config.config import ServiceConfig

def test_config_defaults(monkeypatch):
    # Ensure consistent port independent of external env
    monkeypatch.setenv("HEALTH_CHECK_PORT", "8081")
    cfg = ServiceConfig.from_env()
    assert cfg.embedding_dimension == 512
    assert cfg.health_check_port == 8081
