import ollama
import time


def get_available_models():
    try:
        payload = ollama.list()
        models = payload.get("models", [])
        result = []
        for item in models:
            name = item.get("model") or item.get("name")
            if name:
                result.append(name)
        return result
    except Exception:
        return []


def _build_messages(prompt, system_prompt=None, history=None):
    messages = []
    if system_prompt:
        messages.append({"role": "system", "content": system_prompt})
    if history:
        messages.extend(history)
    messages.append({"role": "user", "content": prompt})
    return messages


def _extract_chunk_text(chunk):
    if isinstance(chunk, dict):
        if "message" in chunk and isinstance(chunk["message"], dict):
            return chunk["message"].get("content", "") or ""
        if "response" in chunk:
            return chunk.get("response", "") or ""

    message = getattr(chunk, "message", None)
    if message is not None:
        if isinstance(message, dict):
            return message.get("content", "") or ""
        return getattr(message, "content", "") or ""

    return getattr(chunk, "response", "") or ""


def _extract_final_content(response):
    if isinstance(response, dict):
        message = response.get("message")
        if isinstance(message, dict):
            return message.get("content", "") or ""
        if "response" in response:
            return response.get("response", "") or ""

    message = getattr(response, "message", None)
    if message is not None:
        if isinstance(message, dict):
            return message.get("content", "") or ""
        return getattr(message, "content", "") or ""

    return getattr(response, "response", "") or ""


def _run_chat_request(model, prompt, system_prompt=None, history=None, stream=False):
    return ollama.chat(
        model=model,
        messages=_build_messages(prompt, system_prompt=system_prompt, history=history),
        stream=stream,
    )


def _run_with_stream_fallback(
    model,
    prompt,
    system_prompt=None,
    history=None,
    stream=False,
    chunk_callback=None,
):
    response = _run_chat_request(
        model,
        prompt,
        system_prompt=system_prompt,
        history=history,
        stream=stream,
    )

    if not stream:
        return _extract_final_content(response)

    content_parts = []
    for chunk in response:
        chunk_text = _extract_chunk_text(chunk)
        if chunk_text:
            if chunk_callback:
                chunk_callback(chunk_text)
            else:
                print(chunk_text, end="", flush=True)
            content_parts.append(chunk_text)

    streamed_text = "".join(content_parts)
    if streamed_text.strip():
        return streamed_text

    fallback = _run_chat_request(
        model,
        prompt,
        system_prompt=system_prompt,
        history=history,
        stream=False,
    )
    fallback_text = _extract_final_content(fallback)
    if fallback_text:
        if chunk_callback:
            chunk_callback(fallback_text)
        else:
            print(fallback_text, end="", flush=True)
    return fallback_text


def run_model(
    model,
    prompt,
    system_prompt=None,
    history=None,
    stream=False,
    verbose=True,
    chunk_callback=None,
):

    if verbose:
        print("\n==============================")
        print(f"MODEL STARTED: {model}")
        print("==============================")

    start = time.time()

    response_text = _run_with_stream_fallback(
        model,
        prompt,
        system_prompt=system_prompt,
        history=history,
        stream=stream,
        chunk_callback=chunk_callback,
    )

    if stream:
        if verbose:
            print()
        end = time.time()
        if verbose:
            print(f"MODEL FINISHED: {model}")
            print(f"TIME TAKEN: {round(end - start,2)} seconds")
            print("==============================\n")
        return response_text

    end = time.time()

    if verbose:
        print(f"MODEL FINISHED: {model}")
        print(f"TIME TAKEN: {round(end - start,2)} seconds")
        print("==============================\n")

    return response_text


def run_chat_model(
    model,
    prompt,
    system_prompt=None,
    history=None,
    stream=True,
    verbose=True,
    chunk_callback=None,
):
    """Run a chat model for conversational interaction"""
    if verbose:
        print("\n==============================")
        print(f"CHAT MODEL STARTED: {model}")
        print("==============================")

    start = time.time()

    response_text = _run_with_stream_fallback(
        model,
        prompt,
        system_prompt=system_prompt,
        history=history,
        stream=stream,
        chunk_callback=chunk_callback,
    )

    if stream:
        if verbose:
            print()
        end = time.time()
        if verbose:
            print(f"CHAT MODEL FINISHED: {model}")
            print(f"TIME TAKEN: {round(end - start,2)} seconds")
            print("==============================\n")
        return response_text

    end = time.time()

    if verbose:
        print(f"CHAT MODEL FINISHED: {model}")
        print(f"TIME TAKEN: {round(end - start,2)} seconds")
        print("==============================\n")

    return response_text
