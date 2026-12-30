"""运行真实的 Miyu 核心，用本地模型端点检查工具声明、调用及回放。"""

import json
from http.server import BaseHTTPRequestHandler

from model import stream

DRIVERS = {
    "openai-chat": "chat/completions",
    "openai-responses": "responses",
    "anthropic": "messages",
}
DONE = "stats-core-check-complete"


class Endpoint(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        if not self.path.endswith("/" + DRIVERS[self.server.driver]):
            self.send_error(404)
            return
        length = int(self.headers["Content-Length"])
        data = json.loads(self.rfile.read(length))
        calls = self.server.calls
        if data.get("tools"):
            index = len(self.server.records)
            self.server.records.append((data, length))
        else:
            index = len(calls)
        lines = []
        for event in stream(self.server.driver, index, calls, DONE):
            if "type" in event:
                lines.append("event: " + event["type"])
            lines.extend(["data: " + json.dumps(event), ""])
        if self.server.driver == "openai-chat":
            lines.extend(["data: [DONE]", ""])
        body = ("\n".join(lines) + "\n").encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
