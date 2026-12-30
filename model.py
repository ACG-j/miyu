"""模拟三个模型接口返回的流式工具调用。"""

import json


def stream(driver, index, calls, text):
    calling = index < len(calls)
    if calling:
        name, params = calls[index]
        args = json.dumps(params)
        cid = f"call_{index}"
    if driver == "openai-chat":
        delta = {"content": text}
        if calling:
            delta = {
                "tool_calls": [
                    {
                        "index": 0,
                        "id": cid,
                        "type": "function",
                        "function": {"name": name, "arguments": args},
                    }
                ]
            }
        for part, finish in [(delta, None), ({}, "tool_calls" if calling else "stop")]:
            yield {"choices": [{"index": 0, "delta": part, "finish_reason": finish}]}
    elif driver == "openai-responses":
        if calling:
            yield {
                "type": "response.output_item.added",
                "output_index": 0,
                "item": {
                    "type": "function_call",
                    "id": "fc_" + cid,
                    "call_id": cid,
                    "name": name,
                    "arguments": "",
                },
            }
            yield {
                "type": "response.function_call_arguments.delta",
                "output_index": 0,
                "delta": args,
            }
        else:
            yield {
                "type": "response.output_item.added",
                "output_index": 0,
                "item": {
                    "type": "message",
                    "id": "msg_1",
                    "role": "assistant",
                    "content": [],
                },
            }
            yield {
                "type": "response.content_part.added",
                "output_index": 0,
                "content_index": 0,
                "part": {"type": "output_text", "text": ""},
            }
            yield {
                "type": "response.output_text.delta",
                "output_index": 0,
                "content_index": 0,
                "delta": text,
            }
        yield {
            "type": "response.completed",
            "response": {
                "status": "completed",
                "usage": {"input_tokens": 30, "output_tokens": 10},
            },
        }
    else:
        yield {
            "type": "message_start",
            "message": {
                "type": "message",
                "id": "msg_1",
                "role": "assistant",
                "content": [],
                "usage": {"input_tokens": 30, "output_tokens": 1},
            },
        }
        block = (
            {"type": "tool_use", "name": name, "id": cid, "input": {}}
            if calling
            else {"type": "text", "text": ""}
        )
        delta = (
            {"type": "input_json_delta", "partial_json": args}
            if calling
            else {"type": "text_delta", "text": text}
        )
        yield {"type": "content_block_start", "index": 0, "content_block": block}
        yield {"type": "content_block_delta", "index": 0, "delta": delta}
        yield {"type": "content_block_stop", "index": 0}
        yield {
            "type": "message_delta",
            "delta": {"stop_reason": "tool_use" if calling else "end_turn"},
            "usage": {"output_tokens": 9},
        }
        yield {"type": "message_stop"}


