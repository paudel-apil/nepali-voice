import os

# Never load real models in the default test run; GPU tests opt in explicitly.
os.environ.setdefault("LOAD_MODELS", "false")
os.environ.pop("MODELS_API_KEY", None)
# Never read the developer's real application.yml (secrets, local overrides) in tests.
os.environ["APP_CONFIG"] = os.path.join(os.path.dirname(__file__), "no-such-application.yml")
