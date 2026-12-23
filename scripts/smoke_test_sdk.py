"""Week 1 smoke test: call ParetoLLM proxy with a 1-line base_url change and inspect traces.

Usage:
    python scripts/smoke_test_sdk.py --api-key pllm_live_... --model ollama/qwen2.5:1.5b
    python scripts/smoke_test_sdk.py --api-key pllm_live_... --model gemini-2.5-flash-lite
"""

import argparse
import json
import os
import time
import urllib.error
import urllib.request


def stream_via_openai_sdk(base_url: str, api_key: str, model: str, prompt: str) -> bool:
    try:
        from openai import OpenAI
    except ImportError:
        return False

    client = OpenAI(api_key=api_key, base_url=base_url)
    print(f"[OpenAI SDK] Streaming from {base_url} using model={model}...")
    stream = client.chat.completions.create(
        model=model,
        messages=[{"role": "user", "content": prompt}],
        temperature=0.0,
        stream=True,
    )
    for chunk in stream:
        if chunk.choices and chunk.choices[0].delta and chunk.choices[0].delta.content:
            print(chunk.choices[0].delta.content, end="", flush=True)
    print("\n")
    return True


def stream_via_urllib(base_url: str, api_key: str, model: str, prompt: str) -> None:
    print(f"[stdlib fallback] Streaming from {base_url} using model={model}...")
    url = f"{base_url.rstrip('/')}/chat/completions"
    body = json.dumps(
        {
            "model": model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.0,
            "stream": True,
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=120) as resp:
        print(
            f"Headers: X-Trace-Id={resp.headers.get('X-Trace-Id')} "
            f"X-Model-Used={resp.headers.get('X-Model-Used')} "
            f"X-Route-Reason={resp.headers.get('X-Route-Reason')}"
        )
        for raw_line in resp:
            line = raw_line.decode("utf-8", errors="replace").strip()
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                break
            try:
                parsed = json.loads(data)
            except json.JSONDecodeError:
                continue
            choices = parsed.get("choices") or []
            if choices:
                content = (choices[0].get("delta") or {}).get("content")
                if content:
                    print(content, end="", flush=True)
            elif "error" in parsed:
                print(f"\n[ERROR] {parsed['error']}", flush=True)
    print("\n")


def print_recent_traces(api_root: str) -> None:
    url = f"{api_root.rstrip('/')}/api/traces?limit=5"
    with urllib.request.urlopen(url, timeout=10) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    print(f"Recent traces (total={data.get('total', 0)}):")
    for item in data.get("items", []):
        print(
            f"  - id={item['id']} model={item['model_used']} status={item['status']} "
            f"tokens={item['input_tokens']}/{item['output_tokens']} "
            f"cost=${item['cost_usd']} ttft={item['ttft_ms']}ms "
            f"total={item['total_latency_ms']}ms overhead={item['proxy_overhead_ms']}ms"
        )


def main() -> None:
    parser = argparse.ArgumentParser(description="ParetoLLM Week 1 streaming smoke test")
    parser.add_argument(
        "--api-url",
        default=os.environ.get("PARETOLLM_API_URL", "http://localhost:8000"),
        help="ParetoLLM API root URL (default: http://localhost:8000)",
    )
    parser.add_argument(
        "--api-key",
        default=os.environ.get("PARETOLLM_API_KEY", ""),
        help="Virtual API key created by scripts/seed_dev.py",
    )
    parser.add_argument("--model", default="ollama/qwen2.5:1.5b")
    parser.add_argument(
        "--prompt",
        default="Reply in one short sentence: what is a Pareto frontier in model routing?",
    )
    args = parser.parse_args()

    if not args.api_key:
        raise SystemExit("Missing --api-key (or PARETOLLM_API_KEY env var). Run seed_dev.py first.")

    base_url = f"{args.api_url.rstrip('/')}/v1"
    try:
        used_sdk = stream_via_openai_sdk(base_url, args.api_key, args.model, args.prompt)
        if not used_sdk:
            stream_via_urllib(base_url, args.api_key, args.model, args.prompt)
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise SystemExit(f"HTTP {exc.code}: {detail}") from exc

    # Wait briefly for ARQ worker trace ingestion
    time.sleep(1.5)
    print_recent_traces(args.api_url)


if __name__ == "__main__":
    main()
