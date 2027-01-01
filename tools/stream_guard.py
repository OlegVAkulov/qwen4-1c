"""Bounded single-choice OpenAI SSE monitor. Only counters leave the process."""
import json
import time

def repetition(text):
    # Check an exact suffix, including short cycles such as repeated punctuation.
    # Compare complete spans, never rely on a hash or a token-rate threshold.
    n = len(text)
    for period in range(1, min(4096, n // 8) + 1):
        if text[-1] != text[-1-period]:
            continue
        copies = max(8, (8192 + period - 1) // period)
        if n >= period * copies and text[-period*copies:] == text[-period:] * copies:
            return period, copies
    return None

class StreamGuard:
    def __init__(self, emit):
        self.emit = emit
        self.started = self.last = time.monotonic()
        self.pending = b''
        self.tail = ''
        self.next_check = 8192
        self.stats = dict(reasoning_chars=0, content_chars=0, tool_chars=0, chunks=0)
        self.loop = None
        self.ended = False

    def report(self, state):
        self.last = time.monotonic()
        self.emit(dict(self.stats, event=state, elapsed_s=round(self.last-self.started, 1),
                       period=self.loop[0] if self.loop else 0,
                       copies=self.loop[1] if self.loop else 0))

    def feed(self, data):
        lines = (self.pending + data).split(b'\n')
        self.pending = lines.pop()
        if len(self.pending) > 2**20:
            self.pending = b''
        for line in lines:
            if not line.startswith(b'data:'):
                continue
            raw = line[5:].strip()
            if raw == b'[DONE]':
                self.ended = True
                continue
            try:
                obj = json.loads(raw)
                choice = obj['choices'][0]
                delta = choice.get('delta') or {}
                reasoning = delta.get('reasoning_content') or delta.get('reasoning') or ''
                content = delta.get('content') or ''
                tools = delta.get('tool_calls') or []
                size = sum(len(t.get('function', {}).get('arguments') or '') for t in tools)
            except (ValueError, TypeError, KeyError, IndexError, AttributeError):
                continue
            if not isinstance(reasoning, str) or not isinstance(content, str):
                continue
            self.stats['chunks'] += 1
            self.stats['content_chars'] += len(content)
            self.stats['tool_chars'] += size
            self.stats['reasoning_chars'] += len(reasoning)
            if content or tools:
                self.tail = ''
                self.next_check = self.stats['reasoning_chars'] + 8192
            elif reasoning:
                self.tail = (self.tail + reasoning)[-32768:]
                if self.stats['reasoning_chars'] >= self.next_check:
                    self.next_check = self.stats['reasoning_chars'] + 256
                    self.loop = repetition(self.tail)
                    if self.loop:
                        self.report('loop')
                        return True
        if time.monotonic() - self.last >= 10:
            self.report('progress')
        return False

def relay(response, output, emit):
    guard = StreamGuard(emit)
    while data := response.read1(65536):
        if guard.feed(data):
            response.close()
            error = {'error': {'message': 'Exact reasoning loop detected. Generation stopped.',
                               'type': 'repetition_loop', 'code': 'repetition_loop'}}
            output.write(b'data: ' + json.dumps(error).encode() + b'\n\ndata: [DONE]\n\n')
            return
        output.write(data)
    guard.report('end' if guard.ended else 'interrupted')
