import os

# Never load real models in the default test run; GPU tests opt in explicitly.
os.environ.setdefault("LOAD_MODELS", "false")
os.environ.pop("MODELS_API_KEY", None)
