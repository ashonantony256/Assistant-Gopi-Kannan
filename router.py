TASK_MODEL_PREFERENCES = {
    "plan": ["qwen2.5-coder:7b", "deepseek-coder:6.7b", "qwen2.5-coder:3b", "qwen3-coder:480b-cloud", "gpt-oss:120b-cloud", "phi3:mini", "gemma2:2b"],
    "debug": ["deepseek-coder:6.7b", "qwen2.5-coder:7b", "qwen2.5-coder:3b", "deepseek-v3.1:671b-cloud", "gpt-oss:120b-cloud", "phi3:mini"],
    "code": ["qwen2.5-coder:7b", "deepseek-coder:6.7b", "qwen2.5-coder:3b", "qwen3-coder:480b-cloud", "gpt-oss:120b-cloud", "phi3:mini"],
    "chat": ["gemma2:2b", "phi3:mini", "qwen2.5-coder:3b", "gpt-oss:120b-cloud", "qwen2.5-coder:7b"],
}


def choose_model(task, available_models=None):
    preferred = TASK_MODEL_PREFERENCES.get(task, TASK_MODEL_PREFERENCES["chat"])
    if not available_models:
        return preferred[0]

    available_set = set(available_models)
    for model_name in preferred:
        if model_name in available_set:
            return model_name

    # As a last resort, pick any available model to avoid hard failure.
    if available_models:
        return available_models[0]

    return preferred[0]


def resolve_model(task, available_models=None, override_model=None):
    if override_model:
        if not available_models:
            return override_model
        if override_model in set(available_models):
            return override_model

    return choose_model(task, available_models=available_models)