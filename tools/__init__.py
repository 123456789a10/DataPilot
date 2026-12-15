"""DataPilot statistical tools and the course skeleton's tool registry."""

import json


class ToolRegistry:
    """Register callable tools with named OpenAI-compatible schemas."""

    def __init__(self):
        self._tools = {}

    def register(self, function, name, description):
        self._tools[name] = (function, description)

    def all(self):
        return [
            {
                "tool_name": name,
                "description": description,
                "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
            }
            for name, (_, description) in self._tools.items()
        ]

    def call(self, name, args):
        if name not in self._tools or args != {}:
            return json.dumps({"error": "工具或参数无效"}, ensure_ascii=False)
        function, _ = self._tools[name]
        return json.dumps(function(), ensure_ascii=False, allow_nan=False)
