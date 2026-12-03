from src.providers import loader


def test_import_mods():
    loader.import_mods("src.providers")
    assert len(loader.PROVIDERS) == 6


def test_get_provider():
    loader.import_mods("src.providers")

    # llm provider
    provider = loader.get_provider("litellm_llm")
    assert provider.__name__ == "LitellmLLMProvider"

    # embedder provider
    provider = loader.get_provider("litellm_embedder")
    assert provider.__name__ == "LitellmEmbedderProvider"

    # document store provider
    provider = loader.get_provider("qdrant")
    assert provider.__name__ == "QdrantProvider"

    # engine provider
    provider = loader.get_provider("ui_engine")
    assert provider.__name__ == "AnalitikUI"

    provider = loader.get_provider("ibis_engine")
    assert provider.__name__ == "IbisEngine"

    provider = loader.get_provider("sql_engine")
    assert provider.__name__ == "SqlEngine"
