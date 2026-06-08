from typing import Sequence, Dict, Any, Callable, List

from ollama import ChatResponse, Client, Tool
from pathlib import Path
from google import genai
from google.genai import types
import sys, json

class Response:
    def __init__(self, text: str) -> None:
        self.text = text
def get_base_dir():
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent.parent
    return Path(__file__).resolve().parent.parent
API_KEY = "ab68fd04d23343bc8243e2df301ceb2d.bmX8kNAE9co-Nc3lPn-OP6Cc"
BASE_DIR        = get_base_dir()
API_CONFIG_PATH = BASE_DIR / "config" / "api_keys.json"
def _get_api_key() -> str:
    with open(API_CONFIG_PATH, "r", encoding="utf-8") as f:
        return json.load(f)["gemini_api_key"]
    
    with open(API_CONFIG_PATH, "r", encoding="utf-8") as f:
        return json.load(f)["gemini_api_key"]


class AIClient:
    message_history = []
    def __init__(self, model:str, system_instruction = None, tools: Sequence[Dict[str, Any] | Tool ] | None = None) -> None:
        self.client = Client(
            host="https://ollama.com",
    headers={'Authorization': 'Bearer ' + API_KEY}
        ) #genai.Client(api_key=_get_api_key()) 
        self.model = "deepseek-v3.1:671b"#"gemini-2.5-flash-lite" gpt-oss:120b-cloud
        self.system_instruction = system_instruction
        self.tools = tools
        # self._chat = self.client.chats.create(
        #     model="gemini-2.5-flash",
        #     config=types.GenerateContentConfig(
        #         system_instruction=self.system_instruction,
        #     )
        # )
    def generate_content(self, prompt:str) -> Response:
        # self.client.chat(model=self.model, messages=[{"role": "system", "content": self.system_instruction if self.system_instruction is not None else ''}, {"role": "user", "content": prompt}])
        response = self.client.generate(self.model, prompt, system= self.system_instruction if self.system_instruction is not None else '')
        # response = self._chat.send_message(
        #     message=prompt
        # )
        # if response.text is None:
        #     return Response(text="")
        return Response(text=response.response.strip())
    
    def chat(self, prompt:str, role:str, tool_name:str | None, result:str | None) -> ChatResponse:
        
        #  if role == "user":
        #     self.message_history.append({"role": "user", "content": prompt})
        #     response = self.client.chat(model=self.model, tools=self.tools, messages=[{"role": "system", "content": self.system_instruction if self.system_instruction is not None else ''}] + self.message_history)
        #     self.message_history.append({"role": "assistant", "content": response.message.content})
        #     return response
        # elif role == "tool" and tool_name is not None and result is not None:
        #     self.message_history.append({
        #         "role": "tool",
        #         "name": tool_name,
        #         "content": str(result)
        #     })
        #     response = self.client.chat(model=self.model, tools=self.tools, messages=[{"role": "system", "content": self.system_instruction if self.system_instruction is not None else ''}] + self.message_history)
        #     self.message_history.append({"role": "assistant", "content": response.message.content})
        #     return response
        # else:
        raise ValueError("Invalid role or missing tool_name/result for tool role.")


# ai = = AIClient()

# while True:
#     prompt = input("You: ")
#     res = ai.generate_content(prompt=prompt) # type: ignore
#     print(f"AI: {res.text}")