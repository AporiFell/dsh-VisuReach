"""Chat Completions SSE. No retries, credential forwarding or raw request logging."""
import json
import os
from time import monotonic
import urllib.request


class Failure(Exception):
    """A short, non-sensitive reason for one failed question."""


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def chat(args, messages, tools, result, start):
    payload = dict(model=args.model, messages=messages, tools=tools,
                   max_tokens=args.max_tokens, stream=True, stream_options={'include_usage': True})
    request = urllib.request.Request(args.endpoint, json.dumps(payload).encode(), headers={
        'Authorization': 'Bearer ' + os.environ[args.key_env],
        'Content-Type': 'application/json', 'Accept': 'text/event-stream'})
    t = monotonic()
    turn = dict(ttft_s=None, finish=None, usage=None, model=None)
    result['turns'].append(turn)
    text, reasoning, calls = [], [], {}
    with urllib.request.build_opener(NoRedirect).open(request, timeout=args.timeout) as response:
        for line in response:
            if not line.startswith(b'data:'):
                continue
            data = line[5:].strip()
            if data == b'[DONE]':
                break
            event = json.loads(data)
            if 'error' in event:
                raise Failure('api_stream_error')
            turn['model'] = event.get('model') or turn['model']
            usage = event.get('usage')
            if usage:
                turn['usage'] = {k: usage.get(k) for k in
                                 ('prompt_tokens', 'completion_tokens', 'total_tokens',
                                  'prompt_cache_hit_tokens', 'prompt_cache_miss_tokens')}
            for choice in event.get('choices', []):
                delta = choice.get('delta') or {}
                turn['finish'] = choice.get('finish_reason') or turn['finish']
                if delta.get('content'):
                    text.append(delta['content'])
                if delta.get('reasoning_content'):
                    reasoning.append(delta['reasoning_content'])
                for part in delta.get('tool_calls') or []:
                    call = calls.setdefault(part['index'], dict(id='', type='function',
                                            function=dict(name='', arguments='')))
                    call['id'] += part.get('id') or ''
                    for k in ('name', 'arguments'):
                        call['function'][k] += (part.get('function') or {}).get(k) or ''
                if turn['ttft_s'] is None and (text or reasoning or calls):
                    now = monotonic()
                    turn['ttft_s'] = now - t
                    if result['first_response_s'] is None:
                        result.update(first_response_s=now-start, api_ttft_s=now-t)
        else:
            raise Failure('incomplete_stream')
    if turn['finish'] not in ('stop', 'tool_calls'):
        raise Failure('truncated_or_filtered')
    message = dict(role='assistant', content=''.join(text))
    if calls:
        message['tool_calls'] = [calls[i] for i in sorted(calls)]
        if reasoning:
            message['reasoning_content'] = ''.join(reasoning)
    elif turn['finish'] == 'tool_calls':
        raise Failure('missing_tool_call')
    return message
